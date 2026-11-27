"""Replay a higher-timeframe EM02 CRT with an M15 entry trigger."""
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
    as_of = pd.Timestamp("2026-10-06T06:30:00Z")
    _, frames = load_or_fetch(
        symbol, cache=cache, refresh=False,
        timeframes=["W1", "D1", "H4", "H1", "M15"], max_bars=5000,
    )
    import ai_agent.config as cfg
    provider, api_base, model, api_key_env = cfg.resolve_provider()

    manual = {
        "direction": "bullish",
        "formation_timeframe": "H4",
        "entry_model": "EM02 - Inside-bar CRT expansion",
        "anchor_time": "2026-10-05T12:00:00+00:00",
        "manipulation_time": "2026-10-06T00:00:00+00:00",
        "distribution_time": "2026-10-06T08:00:00+00:00",
        "range_low": 4123.085,
        "range_high": 4166.25,
        "sweep_candle_time": "2026-10-06T06:00:00+00:00",
        "sweep_low": 4113.209,
        "entry_time": as_of.isoformat(),
        "entry": 4133.689,
        "stop": 4111.38,
        "target": 4166.25,
        "rr": round((4166.25 - 4133.689) / (4133.689 - 4111.38), 2),
        "outcome": "tp",
        "target_time": "2026-10-06T11:30:00+00:00",
    }
    workdir = tempfile.mkdtemp(prefix="em02_replay_2026-10-06T06-30Z_")
    print(f"Replay: EM02 bullish H4 inside-bar CRT; M15 decision={as_of.isoformat()}")
    print("Manual M15 sweep/reclaim entry: 4133.689")
    print(f"Manual plan: SL={manual['stop']}, TP={manual['target']}, RR={manual['rr']}")
    print(f"Provider={provider} model={model}; workdir={workdir}")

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
            "Analyze the available market context and determine whether a valid setup "
            "exists now. Follow the strategy playbook and its timeframe rules; use "
            "the higher-timeframe charts for CRT formation and M15 for entry. "
            "If valid, record a directional thesis and a complete risk-defined proposal."
        ),
        families=["crt"],
        workdir=workdir,
        timeout_s=300.0,
        progress=True,
    )
    data = replay.to_dict()
    diag = diagnose(data)
    agent_bias = str(data["thesis"].get("bias") or "").lower()
    future = frames["M15"].loc[frames["M15"].index >= as_of]
    manual_sim = simulate(future, manual["direction"], manual["entry"], manual["stop"], manual["target"])
    proposal = (data["proposals"] or [{}])[0]
    proposal_sim = simulate(
        future, proposal.get("bias"), proposal.get("entry"), proposal.get("sl"), proposal.get("tp")
    ) if proposal else None
    setup_label = str(proposal.get("setup") or "")
    checks = {
        "direction": agent_bias == manual["direction"],
        "model": setup_label.startswith("EM02"),
        "entry": proposal.get("entry") is not None and abs(float(proposal["entry"]) - manual["entry"]) <= 0.5,
        "stop_beyond_sweep": proposal.get("sl") is not None and float(proposal["sl"]) < manual["sweep_low"],
        "target": proposal.get("tp") is not None and abs(float(proposal["tp"]) - manual["target"]) <= 0.5,
        "outcome": bool(proposal_sim and proposal_sim.outcome == manual_sim.outcome),
    }
    agreement = bool(proposal) and all(checks.values())

    print(f"Agent result: ok={replay.ok}, reason={replay.reason!r}")
    print(f"Model calls={diag.get('model_calls')}, tools={replay.tool_calls}, renders={replay.renders}")
    print(f"Thesis: bias={agent_bias or 'none'} confidence={data['thesis'].get('confidence')}")
    print(f"Proposals={len(data['proposals'])}; agreement={agreement}; checks={checks}")
    print(f"Outcomes: manual={manual_sim.outcome} ({manual_sim.r_multiple}R); "
          f"agent={proposal_sim.outcome if proposal_sim else 'none'} "
          f"({proposal_sim.r_multiple if proposal_sim else 'n/a'}R)")
    for row in data["proposals"]:
        # Windows terminals may use cp1252; JSON escaping keeps replay reporting
        # from crashing after a costly provider run on Unicode model text.
        print("  " + json.dumps(row, ensure_ascii=True, default=str))
    print(f"First chart seen: {replay.first_render_path}")
    print(f"Latest chart: {replay.image_path}")

    os.makedirs(out_dir, exist_ok=True)
    attempt = os.environ.get("EM02_ATTEMPT", "latest")
    result_path = os.path.join(out_dir, f"em02_attempt_{attempt}_result.json")
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "symbol": symbol,
        "entry_model": "EM02",
        "mode": "live",
        "provider": provider,
        "model": model,
        "as_of": as_of.isoformat(),
        "manual": {**manual, "simulation": manual_sim.to_dict()},
        "agent": data,
        "agent_trade_simulation": proposal_sim.to_dict() if proposal_sim else None,
        "agreement_checks": checks,
        "diagnosis": diag,
        "agreement": agreement,
        "manual_bias": manual["direction"],
        "agent_bias": agent_bias,
        "workdir": workdir,
    }
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False, default=str)
    print(f"Saved result: {result_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
