"""
backtest/replay_em04_multi.py — Replay the agent at ALL EM04 decision instants.

Runs every manual setup in em04_manual_setups.json and aggregates agreement.
"""
from __future__ import annotations

import json
import os
import tempfile
from types import SimpleNamespace

import pandas as pd

from backtest.historical import load_or_fetch, FrozenLoader
from backtest.replay import run_replay, diagnose, score


def main() -> int:
    symbol = "XAUUSDm"
    timeframe = "M15"
    cache = "backtest/out_strategy_probe/history_recent.pkl"
    out_dir = "backtest/out_strategy_probe"

    import ai_agent.config as cfg
    provider, api_base, model, api_key_env = cfg.resolve_provider()

    sym, frames = load_or_fetch(symbol, cache=cache, refresh=False,
                                timeframes=[timeframe], max_bars=180)

    setups_path = os.path.join(out_dir, "em04_manual_setups.json")
    if not os.path.isfile(setups_path):
        print("No EM04 manual setups found. Run build_em04_setups.py first.")
        return 1

    with open(setups_path, "r", encoding="utf-8") as f:
        setups_data = json.load(f)

    setups = setups_data["setups"]
    if not setups:
        print("No EM04 setups found.")
        return 1

    print(f"EM04 multi-replay: {len(setups)} setups\n")

    results = []
    n_full = 0
    n_dir = n_model = n_entry = n_stop = n_target = n_outcome = 0

    for i, setup in enumerate(setups, 1):
        as_of = pd.Timestamp(setup["decision_time"])
        workdir = tempfile.mkdtemp(prefix=f"em04_replay_{setup['decision_time'].replace(':', '-')}_")

        loader = FrozenLoader(symbol, frames, as_of)
        replay = run_replay(
            loader,
            symbol=symbol,
            model=model,
            api_base=api_base,
            api_key_env=api_key_env,
            timeframe=timeframe,
            bars=180,
            max_tokens=65536,
            mode="live",
            message="",
            families=["sr", "bos", "liquidity"],
            workdir=workdir,
        )

        replay_dict = replay.to_dict()
        setup_ns = SimpleNamespace(
            **setup,
            manipulation_index=0,
            bars_to_target=0,
        )
        verdict = score(setup_ns, replay_dict["thesis"], replay_dict["proposals"], frames[timeframe])
        diag = diagnose(replay_dict)

        manual_bias = setup["direction"]
        agent_bias = str(replay_dict["thesis"].get("bias") or "").lower()
        has_proposal = len(replay_dict["proposals"]) > 0

        # Score individual checks vs manual
        manual_entry = setup["entry"]
        manual_sl = setup["stop"]
        manual_tp = setup["target"]
        manual_outcome = setup["outcome"]

        entry_ok = sl_ok = tp_ok = outcome_ok = model_ok = False
        if has_proposal and verdict.trade:
            prop = verdict.trade
            agent_entry = prop.get("entry")
            agent_sl = prop.get("sl")
            agent_tp = prop.get("tp")
            agent_sim = prop.get("sim", {})
            agent_outcome = agent_sim.get("outcome")

            model_ok = (agent_bias == manual_bias)  # EM04 == EM04
            entry_ok = agent_entry is not None and abs(float(agent_entry) - manual_entry) < 0.05
            sl_ok = agent_sl is not None and abs(float(agent_sl) - manual_sl) < 0.5
            tp_ok = agent_tp is not None and abs(float(agent_tp) - manual_tp) < 0.5
            outcome_ok = agent_outcome == manual_outcome

        full = (agent_bias == manual_bias) and has_proposal and entry_ok and sl_ok and tp_ok and outcome_ok

        n_dir += (agent_bias == manual_bias)
        n_model += model_ok
        n_entry += entry_ok
        n_stop += sl_ok
        n_target += tp_ok
        n_outcome += outcome_ok
        n_full += full

        results.append({
            "rank": setup.get("rank", i),
            "decision_time": setup["decision_time"],
            "manual": setup,
            "agent": replay_dict,
            "verdict": verdict.to_dict(),
            "diagnosis": diag,
            "manual_bias": manual_bias,
            "agent_bias": agent_bias,
            "has_proposal": has_proposal,
            "checks": {
                "direction": agent_bias == manual_bias,
                "model": model_ok,
                "entry": entry_ok,
                "stop": sl_ok,
                "target": tp_ok,
                "outcome": outcome_ok,
                "full": full,
            },
        })

        print(f"[{i}/{len(setups)}] {setup['direction']:8s} @ {setup['decision_time'][:16]} "
              f"| agent bias={agent_bias or 'none'} | proposal={has_proposal} "
              f"| entry={entry_ok} stop={sl_ok} target={tp_ok} outcome={outcome_ok} | FULL={full}")

    # Save aggregate
    agg = {
        "generated_at": pd.Timestamp.utcnow().isoformat(),
        "symbol": symbol,
        "timeframe": timeframe,
        "entry_model": "EM04",
        "count": len(setups),
        "agreement": {
            "direction": f"{n_dir}/{len(setups)}",
            "model": f"{n_model}/{len(setups)}",
            "entry": f"{n_entry}/{len(setups)}",
            "stop": f"{n_stop}/{len(setups)}",
            "target": f"{n_target}/{len(setups)}",
            "outcome": f"{n_outcome}/{len(setups)}",
            "full": f"{n_full}/{len(setups)}",
        },
        "results": results,
    }
    agg_path = os.path.join(out_dir, "em04_multi_result.json")
    with open(agg_path, "w", encoding="utf-8") as f:
        json.dump(agg, f, indent=2, default=str)

    print(f"\n=== EM04 AGGREGATE: {len(setups)} cases ===")
    print(f"  direction: {n_dir}/{len(setups)}")
    print(f"  model:     {n_model}/{len(setups)}")
    print(f"  entry:     {n_entry}/{len(setups)}")
    print(f"  stop:      {n_stop}/{len(setups)}")
    print(f"  target:    {n_target}/{len(setups)}")
    print(f"  outcome:   {n_outcome}/{len(setups)}")
    print(f"  full:      {n_full}/{len(setups)}")
    print(f"\nSaved to {agg_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
