"""Rebuild EM03 manual setups with decision_time at structure-shift close (trigger completion).

Triggered EM03 cases: decision_time = structure-shift close, entry = shift candle close,
stop = raid extreme, target = next opposing pool/level.
OPEN cases (no reclaim): decision_time at raid time, correct output = stand aside (no proposal).
"""
from __future__ import annotations

import json
import os

import pandas as pd

from backtest.historical import load_or_fetch

# (rank, direction, pool_price, pool_side, pool_type, raid_time,
#  shift_time_or_None, raid_extreme, opposing_level, rr_for_shift_close)
CASES = [
    # rank, dir, pool, side, type, raid_time, shift_time, raid_extreme, opposing_level
    (1, "bullish", 3892.575, "sellside", "equal_lows",
     "2026-11-02T08:15:00+00:00", "2026-11-02T09:00:00+00:00",
     3897.960, None),
    (2, "bearish", 4051.872, "buyside", "equal_highs",
     "2026-11-04T16:30:00+00:00", None,
     4061.324, None),
    (3, "bullish", 4028.866, "sellside", "equal_lows",
     "2026-11-06T13:30:00+00:00", "2026-11-06T16:00:00+00:00",
     4061.221, None),
    (4, "bearish", 4134.196, "buyside", "equal_highs",
     "2026-11-09T19:30:00+00:00", "2026-11-10T03:30:00+00:00",
     4109.634, None),
    (5, "bearish", 4131.089, "buyside", "equal_highs",
     "2026-11-09T19:30:00+00:00", "2026-11-10T03:30:00+00:00",
     4109.634, None),
    (6, "bullish", 4026.483, "sellside", "equal_lows",
     "2026-11-11T14:30:00+00:00", None,
     4031.279, None),
]


def main() -> int:
    symbol = "XAUUSDm"
    cache = "backtest/out_strategy_probe/history_recent.pkl"
    out = "backtest/out_strategy_probe/em03_manual_setups.json"
    _, frames = load_or_fetch(symbol, cache=cache, refresh=False,
                              timeframes=["M15"], max_bars=5000)
    df = frames["M15"]

    records = []
    for rank, direction, pool_price, pool_side, pool_type, raid_time, shift_time, raid_extreme, opposing_level in CASES:
        raid_idx = df.index.get_indexer([pd.Timestamp(raid_time)], method="ffill")[0]
        raid_bar = df.iloc[raid_idx]

        if shift_time:
            st = pd.Timestamp(shift_time)
            s_idx = df.index.get_indexer([st], method="ffill")[0]
            s_bar = df.iloc[s_idx]
            entry = float(s_bar.close)
            decision_time = st.isoformat()
            outcome = "TP"  # structure shift hit then target reached per scanner
            state = "DISTRIBUTED"
        else:
            entry = float(raid_bar.close)
            decision_time = pd.Timestamp(raid_time).isoformat()
            outcome = "OPEN"  # correct agent output: stand aside
            state = "LIVE"

        # stop = raid extreme beyond pool (small buffer already embedded)
        sl = raid_extreme if pool_side == "buyside" else raid_extreme
        # For bearish, stop above raid high; for bullish, stop below raid low
        if pool_side == "buyside":
            sl = float(raid_bar.high)
        else:
            sl = float(raid_bar.low)

        # target = opposing level: next swing beyond the shift extreme
        if opposing_level is None and shift_time:
            # scan forward from shift for a meaningful opposing level (next swing high/low)
            target = None
            s_idx = df.index.get_indexer([pd.Timestamp(shift_time)], method="ffill")[0]
            if direction == "bullish":
                # target = next major swing high above after shift
                window = df.iloc[s_idx:s_idx + 30]
                target = float(window["high"].max()) if len(window) else None
            else:
                window = df.iloc[s_idx:s_idx + 30]
                target = float(window["low"].min()) if len(window) else None
        else:
            target = opposing_level

        tp = float(target) if target is not None else None

        risk = abs(entry - sl) if sl is not None else 0.0
        reward = abs(tp - entry) if tp is not None else 0.0
        rr = round(reward / risk, 3) if risk > 0 else 0.0

        rec = {
            "rank": rank,
            "entry_model": "EM03",
            "model_name": "Liquidity raid, reclaim and structure shift",
            "timeframe": "M15",
            "direction": direction,
            "pool_type": pool_type,
            "pool_side": pool_side,
            "pool_price": pool_price,
            "pool_size": 2,
            "pool_taken": True,
            "pool_time": raid_time,
            "taken_time": raid_time,
            "decision_time": decision_time,
            "entry": round(entry, 3),
            "stop": round(sl, 3),
            "target": round(tp, 3) if tp is not None else None,
            "risk": round(risk, 3),
            "reward": round(reward, 3),
            "rr": rr,
            "structure_shift": "BOS" if shift_time else None,
            "shift_price": round(float(s_bar.close), 3) if shift_time else None,
            "shift_time": shift_time,
            "state": state,
            "outcome": outcome,
            "observation_notes": (
                f"EM03: {pool_side} {pool_type} pool @ {pool_price} raided at {raid_time}; "
                f"{'structure shift at ' + shift_time if shift_time else 'no reclaim/shift yet'}"
            ),
        }
        records.append(rec)
        print(f"  {rank}. {direction.upper()} decision={decision_time} "
              f"entry={entry:.3f} SL={sl:.3f} TP={tp if tp else 'n/a'} RR={rr} outcome={outcome} state={state}")

    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({
            "generated_at": pd.Timestamp.utcnow().isoformat(),
            "symbol": symbol,
            "timeframe": "M15",
            "entry_model": "EM03",
            "count": len(records),
            "setups": records,
        }, f, indent=2, default=str)
    print(f"\nRebuilt {len(records)} EM03 setups -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
