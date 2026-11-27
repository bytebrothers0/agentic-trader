"""
backtest/build_em04_setups.py — Build EM04 manual setups with real forward outcomes.

Scans M15 for fresh S/R levels, then walks forward from each decision instant to
assign a real TP/SL/OPEN outcome using the same sim logic as replay.py.
"""
from __future__ import annotations

import json
import os
from datetime import timezone
from typing import Any, Dict, List

import pandas as pd

from backtest.historical import load_or_fetch

SYMBOL = "XAUUSDm"
TIMEFRAME = "M15"
CACHE = "backtest/out_strategy_probe/history_recent.pkl"
OUT = "backtest/out_strategy_probe/em04_manual_setups.json"


def _atr_series(df: pd.DataFrame, period: int = 14) -> List[float]:
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)
    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1)
    p = max(1, int(period))
    return tr.ewm(alpha=1.0 / p, min_periods=1, adjust=False).mean().tolist()


def _simulate(bars_after: pd.DataFrame, bias: str, entry, sl, tp):
    """Walk forward: which level hit first? Returns (outcome, r_multiple)."""
    side = str(bias or "").lower().strip()
    long = side in ("bullish", "long", "buy")
    short = side in ("bearish", "short", "sell")
    if not long and not short:
        return "invalid", None
    if entry is None or sl is None or tp is None:
        return "invalid", None
    entry, sl, tp = float(entry), float(sl), float(tp)
    if not (min(sl, tp) <= entry <= max(sl, tp)):
        return "invalid", None
    risk = (entry - sl) if long else (sl - entry)
    reward = (tp - entry) if long else (entry - tp)
    if risk <= 0 or reward <= 0:
        return "invalid", None
    filled = False
    for _, bar in bars_after.iterrows():
        high, low = float(bar["high"]), float(bar["low"])
        if not filled:
            if min(low, high) <= entry <= max(low, high):
                filled = True
                hit_sl = low <= sl if long else high >= sl
                hit_tp = high >= tp if long else low <= tp
                if hit_sl and hit_tp:
                    return "sl", -1.0
                if hit_sl:
                    return "sl", -1.0
                if hit_tp:
                    return "tp", round(reward / risk, 2)
            continue
        hit_sl = low <= sl if long else high >= sl
        hit_tp = high >= tp if long else low <= tp
        if hit_sl and hit_tp:
            return "sl", -1.0
        if hit_sl:
            return "sl", -1.0
        if hit_tp:
            return "tp", round(reward / risk, 2)
    return "open", None


def main() -> int:
    sym, frames = load_or_fetch(SYMBOL, cache=CACHE, refresh=False,
                                timeframes=[TIMEFRAME], max_bars=180)
    if TIMEFRAME not in frames:
        print(f"ERROR: no {TIMEFRAME} data (have: {sorted(frames)})")
        return 1

    df = frames[TIMEFRAME]
    print(f"Loaded {len(df)} {TIMEFRAME} bars: {df.index[0]} -> {df.index[-1]}")

    from indicators.candle_analyzer import CandleAnalyzer

    analyzer = CandleAnalyzer(df)
    levels = analyzer.detect_all()

    fresh_sr = [l for l in levels if l.level_type.value in ("support", "resistance")
                and l.state.value == "fresh"]
    print(f"Found {len(fresh_sr)} fresh S/R levels")

    # Use only recent history (last ~6 months) so outcomes are walkable
    recent_cutoff = df.index[-1] - pd.Timedelta(days=180)
    recent_idx = df.index.get_indexer([recent_cutoff])[0] if recent_cutoff in df.index else df.index.searchsorted(recent_cutoff)

    atr_series = _atr_series(df, 14)

    records: List[Dict[str, Any]] = []
    for lvl in fresh_sr:
        j = int(lvl.candle_index)
        if j < recent_idx:
            continue  # skip old setups whose forward window is beyond history
        if j >= len(df) - 1:
            continue  # need at least one forward bar

        direction = lvl.level_type.value
        price = float(lvl.price)
        entry = price
        atr_val = atr_series[j] if j < len(atr_series) else 0.0
        buffer = 0.25 * (atr_val or 0.0)

        if direction == "support":
            stop = price - buffer
            target = price + (price - stop) * 2.0
            trade_dir = "bullish"
        else:
            stop = price + buffer
            target = price - (stop - price) * 2.0
            trade_dir = "bearish"

        forward = df.iloc[j + 1:]
        outcome, r = _simulate(forward, trade_dir, entry, stop, target)

        rec = {
            "entry_model": "EM04",
            "model_name": "Fresh MSNR level rejection",
            "timeframe": TIMEFRAME,
            "direction": trade_dir,
            "level_type": direction,
            "price": round(price, 3),
            "state": "fresh",
            "touch_count": int(lvl.touch_count),
            "time": pd.Timestamp(lvl.candle_time).isoformat(),
            "decision_time": pd.Timestamp(df.index[j] + pd.Timedelta(seconds=900)).isoformat(),
            "entry": round(entry, 3),
            "stop": round(stop, 3),
            "target": round(target, 3),
            "risk": round(abs(entry - stop), 3),
            "reward": round(abs(target - entry), 3),
            "rr": round(abs(target - entry) / abs(entry - stop), 3) if abs(entry - stop) > 0 else 0.0,
            "outcome": outcome,
            "r_multiple": r,
            "bars_available": int(len(forward)),
            "observation_notes": (
                f"EM04: Fresh {direction} {direction} @ {price:.3f} "
                f"at {pd.Timestamp(lvl.candle_time)}, touches={lvl.touch_count}, outcome={outcome}"
            ),
        }
        records.append(rec)

    # Sort by recency, keep top 12 for replay
    records.sort(key=lambda r: r["decision_time"], reverse=True)
    records = records[:12]

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    data = {
        "generated_at": pd.Timestamp.utcnow().isoformat(),
        "symbol": SYMBOL,
        "timeframe": TIMEFRAME,
        "entry_model": "EM04",
        "count": len(records),
        "setups": records,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)

    print(f"\nSaved {len(records)} recent EM04 setups to {OUT}")
    for r in records:
        print(f"  {r['direction']:8s} entry={r['entry']:.3f} SL={r['stop']:.3f} TP={r['target']:.3f} "
              f"outcome={r['outcome']} R={r['r_multiple']} @ {r['decision_time'][:16]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
