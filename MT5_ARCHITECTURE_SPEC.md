# MT5 Integration Architecture Spec — MSNR Trading Bot

**Scope:** MetaTrader 5 data feed + order execution only. No AI, no agents, no indicators.

**Repo root:** `C:\Users\Enthalpy\Documents\codes\work\agentic-trader`

---

## 1. Does the app need the MT5 terminal path?

Yes. The bot talks to a running MetaTrader 5 terminal via the official `MetaTrader5` Python package. The terminal path is configured in:

**`config/settings.py`**
```python
MT5_PATH = r"C:\Program Files\MetaTrader 5\terminal64.exe"
MT5_TIMEOUT = 10_000   # ms
```

If `MT5_PATH` is set, it's passed to `mt5.initialize(path=MT5_PATH)`. The MT5 terminal must be installed, running, and logged into a trading account. Candle requests use broker data only; without a running terminal they fail and the chart does not load candles. Candle responses never fall back to synthetic values.

### Live startup and runtime

`start_live.bat` starts the live app with Python 3.14 and dependencies isolated in `.deps314`. This Python version is required because the MetaTrader5 package publishes a Windows wheel for CPython 3.14; the wheel is not available for Python 3.15 on the [package release page](https://pypi.org/project/metatrader5/).

Install the repository requirements from the project root with:

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe" -m pip install --target .deps314 -r requirements.txt
```

Startup order:

1. `start_live.bat` runs `start_live.py` with the Python 3.14 interpreter.
2. `start_live.py` checks the runtime dependencies and launches `MT5_PATH` if `terminal64.exe` is not already running.
3. Uvicorn starts the FastAPI app.
4. Unless `--no-browser` is passed, the browser opens after Uvicorn is ready.

The `.deps` Python 3.15 workaround is not on the live launcher's import path, and its fake `MetaTrader5.py` module was removed. `config/settings.py` requires the real MetaTrader5 package from `.deps314`.

**Key constraint:** MT5 allows only **one IPC connection per process**. All MT5 calls across the codebase share a single thread lock (`_mt5_lock`) and must **never** call `mt5.shutdown()` — that kills the connection for every module at once.

---

## 2. Files involved (MT5 only)

| File | Responsibility |
|---|---|
| `config/settings.py` | MT5 path, timeout, instrument specs, timeframe map, fetch counts |
| `data/mt5_loader.py` | `MT5DataLoader` — connect, symbol resolution, OHLCV fetch |
| `execution/order_manager.py` | `OrderManager` — place/close/cancel/modify orders in MT5 |
| `execution/risk_manager.py` | `RiskManager` — account metrics, lot sizing, SL/TP |
| `execution/agent_orders.py` | `execute_proposal` — agent proposal → real MT5 pending order |

---

## 3. Data feed — `data/mt5_loader.py`

### `MT5DataLoader` class

```python
class MT5DataLoader:
    def __init__(self, symbol: str = "XAUUSD"):
        self.requested_symbol = symbol
        self.resolved_symbol = symbol
        self._connected = False
```

### `connect()` → `bool`
Checks that `terminal64.exe` is running, then initializes `mt5.initialize(timeout=30000, path=MT5_PATH)`, resolves the broker's exact symbol name (e.g. `XAUUSD` → `XAUUSDm`), selects the symbol, and sets `_connected = True`. The process check prevents a candle request from silently launching MT5 after the user closes it; the launcher owns initial terminal startup.

### `fetch_timeframe(tf_key, count=None, start=0)` → `pd.DataFrame`
- `tf_key`: `"M1"`, `"M5"`, `"M15"`, `"M30"`, `"H1"`, `"H4"`, `"D1"`, `"W1"`, `"MN1"` (mapped via `TIMEFRAME_MAP`)
- `count`: bars to fetch (defaults to `CANDLE_FETCH_COUNT[tf_key]`)
- `start`: bars to skip back from newest (offset; `start=0` = latest)

Returns DataFrame with columns `[time, open, high, low, close, volume]`, `time` = unix seconds, ascending order.

**Errors:** `ConnectionError` (can't connect), `ValueError` (unknown TF), `InsufficientHistory` (explicit count not fillable), `RuntimeError` (genuine feed failure).

If the terminal closes, `fetch_timeframe()` raises `ConnectionError` before returning bars. The candle API reports the failure and the frontend cannot display candles. Reopening MT5 allows a later request to connect again. IPC reattachment is also skipped while the terminal process is absent. M45 candle timestamps are converted to explicit Unix seconds so Pandas datetime resolution does not change the chart time values.

### `fetch_all_timeframes()` → `Dict[str, pd.DataFrame]`
Fetches `MN1, W1, D1, H4, H1, M15`. Adds `MN` alias for `MN1`.

---

## 4. Order execution — `execution/order_manager.py`

### `OrderManager(magic_number=888999)`

**`place_limit_order(plan)`** → `Dict`
Sends `TRADE_ACTION_PENDING` (`BUY_LIMIT` / `SELL_LIMIT`) with SL/TP attached:
```python
request = {
    "action": mt5.TRADE_ACTION_PENDING,
    "symbol": plan.symbol,
    "volume": float(plan.lot_size),
    "type": order_type,
    "price": float(plan.buffered_entry),
    "sl": float(plan.stop_loss),
    "tp": float(plan.take_profit),
    "deviation": 20,
    "magic": self.magic_number,
    "comment": f"MSNR_{plan.model_name[:8]}",
    "type_time": mt5.ORDER_TIME_GTC,
    "type_filling": mt5.ORDER_FILLING_IOC,
}
result = mt5.order_send(request)
```

**Returns:** `{"success": True, "ticket": int, "price": ..., "sl": ..., "tp": ..., "lots": ...}` or `{"success": False, "retcode": ..., "comment": ...}`.

**Other methods:**
- `get_open_positions()` → `List[LivePosition]`
- `get_pending_orders()` → `List[LivePosition]`
- `close_position(ticket)` → `bool` (`TRADE_ACTION_DEAL` at current bid/ask)
- `cancel_order(ticket)` → `bool` (`TRADE_ACTION_REMOVE`)
- `partial_close(ticket, fraction=0.8)` → `Dict` (Video 11: 80% partial, runner remains)
- `move_sl_to_breakeven(ticket, buffer_points=5.0)` → `bool` (`TRADE_ACTION_SLTP`)
- `manage_position_obstacles()` → `List[Dict]` (scans tracked obstacles: partial close + breakeven)

---

## 5. Risk management — `execution/risk_manager.py`

### `RiskManager(risk_percent=1.0)`

**`get_account_metrics()`** → `AccountMetrics`
Reads `mt5.account_info()` (balance, equity, margin, free_margin, currency, leverage). Falls back to simulated $10,000 if terminal not logged in.

**`calculate_position(...)`** → `PositionPlan`
Logic:
1. Instrument specs (Gold defaults: `sl_points=300`, `point_value=0.01`, `contract_size=100`, `digits=2`)
2. Spread buffer: buy entry +buffer, sell entry -buffer
3. Risk USD = equity × (risk_percent/100) × risk_multiplier
4. Lot size = target_risk_usd / (sl_points × point_value × contract_size)
5. Clamped to `min_lot` / `lot_step`

Returns `PositionPlan(symbol, direction, raw_entry, buffered_entry, stop_loss, sl_points, take_profit, obstacle_tp, risk_amount_usd, lot_size, ...)`.

---

## 6. Agent proposal → MT5 order — `execution/agent_orders.py`

`execute_proposal(proposal, symbol, fixed_lot, magic, style="auto", dry_run=False)` → `Dict`

Validates bias (`bullish`/`bearish`) and non-crossing levels (`sl < entry < tp` for bullish), then sends a pending order:
- Entry above ask → `BUY_STOP`; at/below ask → `BUY_LIMIT`
- Entry below bid → `SELL_STOP`; at/above bid → `SELL_LIMIT`
- `style="stop_limit"` wraps stop-side entries into stop-limit orders (`STOP_LIMIT_OFFSET_PTS=10`)
- `comment` = `AG{proposal_id[-8:]}`, `magic` = agent magic (`999777`)

Never raises; returns `{"success": True/False, ...}`.

---

## 7. MT5 config reference — `config/settings.py`

```python
MT5_PATH = r"C:\Program Files\MetaTrader 5\terminal64.exe"
MT5_TIMEOUT = 10_000

INSTRUMENT_SPECS = {
    "": {
        "pip_value": 0.01,
        "point_value": 0.01,
        "sl_points": 300,
        "spread_buffer_pts": 10,
        "min_lot": 0.01,
        "lot_step": 0.01,
        "contract_size": 100,
        "digits": 2,
    }
}

RISK_PERCENT = 1.0
FULL_RISK_FACTOR = 1.0
REDUCED_RISK_FACTOR = 0.2

TIMEFRAME_MAP = {
    "MN1": mt5.TIMEFRAME_MN1, "MN": mt5.TIMEFRAME_MN1,
    "W1": mt5.TIMEFRAME_W1, "D1": mt5.TIMEFRAME_D1,
    "H4": mt5.TIMEFRAME_H4, "H2": mt5.TIMEFRAME_H2, "H1": mt5.TIMEFRAME_H1,
    "M15": mt5.TIMEFRAME_M15, "M30": mt5.TIMEFRAME_M30, "M45": "SYNTH_M45",
    "M5": mt5.TIMEFRAME_M5, "M3": mt5.TIMEFRAME_M3, "M1": mt5.TIMEFRAME_M1,
}

CANDLE_FETCH_COUNT = {"MN1": 24, "MN": 24, "W1": 104, "D1": 365,
                      "H4": 500, "H2": 500, "H1": 500, "M15": 500,
                      "M30": 600, "M45": 500, "M5": 500, "M3": 500, "M1": 500}
```

---

## 8. Quick reuse snippets

**Connect and fetch candles:**
```python
from data.mt5_loader import MT5DataLoader

loader = MT5DataLoader(symbol="XAUUSDm")
loader.connect()
df = loader.fetch_timeframe("M15", count=500, start=0)
# df: time (unix), open, high, low, close, volume
```

**Place a limit order:**
```python
from execution.order_manager import OrderManager
from execution.risk_manager import RiskManager, PositionPlan, BiasDirection

rm = RiskManager()
plan = rm.calculate_position(
    symbol="XAUUSDm", direction=BiasDirection.BULLISH,
    entry_price=2650.00, sl_reference=2647.00, final_tp=2656.00,
)
om = OrderManager()
result = om.place_limit_order(plan)
```

**Get account:**
```python
rm = RiskManager()
metrics = rm.get_account_metrics()  # balance, equity, margin, free_margin
```

**Close / cancel / partial / breakeven:**
```python
om.close_position(ticket)
om.cancel_order(ticket)
om.partial_close(ticket, 0.8)
om.move_sl_to_breakeven(ticket)
```

**Agent proposal → MT5 order:**
```python
from execution.agent_orders import execute_proposal
from config.settings import AGENT_FIXED_LOT, AGENT_ORDER_MAGIC, AGENT_ORDER_STYLE

result = execute_proposal(
    proposal, symbol="XAUUSDm",
    fixed_lot=AGENT_FIXED_LOT,      # 0.01
    magic=AGENT_ORDER_MAGIC,        # 999777
    style=AGENT_ORDER_STYLE,        # "auto"
)
```

---

## 9. Gotchas

- **One IPC per process:** Never call `mt5.shutdown()` — it drops the connection for all modules (`-10004` No IPC connection). Use `_reattach()` to heal a dead pipe.
- **Thread lock:** All MT5 calls are guarded by `_mt5_lock` shared across `mt5_loader.py` and `order_manager.py`.
- **Terminal must be running & logged in:** Candle requests require the live terminal and never use synthetic candles. Closing the terminal makes candle requests fail; opening it again allows the loader to reconnect on a later request. Account and order code retain their separate handling.
- **Symbol suffixes:** Brokers often append `m`, `.raw`, etc. The loader auto-resolves `XAUUSD` → `XAUUSDm`.
