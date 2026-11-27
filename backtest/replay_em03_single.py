"""Replay an EM03 liquidity-raid setup on M15 history."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone

import pandas as pd

from backtest.historical import FrozenLoader, load_or_fetch
from backtest.replay import diagnose, run_replay, simulate


def main() -> int:
    symbol = "XAUUSDm"
    cache = "backtest/out_strategy_probe/history_recent.pkl"
    out_dir = "backtest/out_strategy_probe"
    _, frames = load_or_fetch(
        symbol, cache=cache, refresh=False,
        timeframes=["M15"], max_bars=5000,
    )
    import ai_agent.config as cfg
    provider, api_base, model, api_key_env = cfg.resolve_provider()

    setups_path = os.path.join(out_dir, "em03_manual_setups.json")
    with open(setups_path, "r", encoding="utf-8") as f:
        manual_setups = json.load(f)["setups"]

    print(f"Provider={provider} model={model}; {len(manual_setups)} EM03 setups")

    all_checks = []
    for setup in manual_setups:
        as_of = pd.Timestamp(setup["taken_time"])
        manual = dict(setup)
        entry = setup["entry"]; sl = setup["stop"]; tp = setup["target"]
        direction = setup["direction"]
        workdir = tempfile.mkdtemp(prefix=f"em03_replay_{pd.Timestamp(setup['decision_time']).strftime('%Y%m%dT%H%MZ')}_")
        print(f"\n=== Replay EM03 {direction.upper()} raid @ {setup['pool_price']} (decision {setup['decision_time']}) ===")
        print(f"Manual entry={entry} SL={sl} TP={tp} RR={setup.get('rr')} outcome={setup.get('outcome')}")
        as_of = pd.Timestamp(setup["decision_time"])

        replay = run_replay(
            FrozenLoader(symbol, frames, as_of.to_pydatetime()),
            symbol=symbol,
            model=model,
            api_base=api_base,
            api_key_env=api_key_env,
            timeframe="M15",
            bars=180,
            max_tokens=65536,
            mode="live",
            message=(
                "Analyze the available market context and determine whether a valid EM03 "
                "liquidity-raid setup exists now. Identify the liquidity pool, confirm it "
                "was taken (swept), then look for a reclaim close back on the intended side "
                "and a confirming structure-shift candle. If valid, record a directional "
                "thesis and a complete risk-defined proposal."
            ),
            families=["liquidity", "bos"],
            workdir=workdir,
            timeout_s=300.0,
            progress=True,
        )
        data = replay.to_dict()
        diag = diagnose(data)
        agent_bias = str(data["thesis"].get("bias") or "").lower()
        future = frames["M15"].loc[frames["M15"].index >= as_of]
        manual_sim = simulate(future, direction, entry, sl, tp)
        proposal = (data["proposals"] or [{}])[0]
        proposal_sim = simulate(
            future, proposal.get("bias"), proposal.get("entry"), proposal.get("sl"), proposal.get("tp")
        ) if proposal else None
        setup_label = str(proposal.get("setup") or "")
        checks = {
            "direction": agent_bias == direction.lower(),
            "model": setup_label.startswith("EM03"),
            "entry": proposal.get("entry") is not None and abs(float(proposal["entry"]) - entry) <= 0.5,
            "stop": proposal.get("sl") is not None and abs(float(proposal["sl"]) - sl) <= 0.5,
            "target": proposal.get("tp") is not None and abs(float(proposal["tp"]) - tp) <= 0.5,
            "outcome": bool(proposal_sim and proposal_sim.outcome == manual_sim.outcome),
        }
        agreement = bool(proposal) and all(checks.values())
        all_checks.append(checks)

        print(f"Agent result: ok={replay.ok}, reason={replay.reason!r}")
        print(f"Model calls={diag.get('model_calls')}, tools={replay.tool_calls}, renders={replay.renders}")
        print(f"Thesis: bias={agent_bias or 'none'} confidence={data['thesis'].get('confidence')}")
        print(f"Proposals={len(data['proposals'])}; agreement={agreement}; checks={checks}")
        print(f"Outcomes: manual={manual_sim.outcome} ({manual_sim.r_multiple}R); "
              f"agent={proposal_sim.outcome if proposal_sim else 'none'} "
              f"({proposal_sim.r_multiple if proposal_sim else 'n/a'}R)")
        for row in data["proposals"]:
            print("  " + json.dumps(row, ensure_ascii=True, default=str))
        print(f"First chart seen: {replay.first_render_path}")
        print(f"Latest chart: {replay.image_path}")

    # Aggregate
    n = len(all_checks)
    passed = {k: sum(c[k] for c in all_checks) for k in all_checks[0]} if n else {}
    full = sum(1 for c in all_checks if all(c.values()))
    print(f"\n=== EM03 AGGREGATE: {n} cases, {full} full agreement ===")
    for k, v in passed.items():
        print(f"  {k}: {v}/{n}")
    print(f"  full-agreement: {full}/{n} ({100.0*full/n:.0f}% if n else 'n/a')")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
