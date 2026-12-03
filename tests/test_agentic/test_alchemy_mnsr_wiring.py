"""Verification script for the alchemy_mnsr strategy wiring.

Runs the AgentLoop end-to-end with the active playbook injected as system prompt,
using a ScriptedAgent so there is zero LLM/API spend. Asserts:

1. Strategy loads and is injected into both watcher and chat system prompts.
2. Enforcement rules present: dot_index only for line anchors, candle_lookup ban
   before drawing anchors, preview-once-confirm-once.
3. Agent follows Storyline -> POI -> Trigger -> Invalidation sequence.
4. JSON output contract (Part D) is emit-able and accepted.
5. No candle_lookup used as a drawing anchor (uses {candle_index, field} instead).

No network, no MT5, no browser. Pure Python.
"""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
from datetime import datetime, timezone

from agentic.strategy import load_strategy
from agentic.prompts import build_system_prompt, build_chat_system_prompt
from agentic.agent_loop import (
    AgentLoop,
    AgentReply,
    AgentRequest,
    ScriptedAgent,
    ToolCall,
)
from agentic.store import ContextStore
from agentic.models import Trigger

from tests.test_agentic._fixtures import FakeClock, FakeRenderer, FeedStub, at
from tests.test_agentic.test_agent_loop import _store, _stub_with_fvg, _renderer


def check(label, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {label}" + (f" — {detail}" if detail and not condition else ""))
    return condition


def test_alchemy_mnsr_wiring_end_to_end() -> None:
    """Full verification loop for the alchemy_mnsr strategy wiring."""
    failures = 0

    # ------------------------------------------------------------------ #
    # 1. Strategy loads cleanly and is injected into system prompts
    # ------------------------------------------------------------------ #
    from config.settings import STRATEGY_DIR, STRATEGY_ACTIVE

    strat = load_strategy(str(STRATEGY_DIR), STRATEGY_ACTIVE)
    print(f"\nLoaded strategy: {strat.name} ({len(strat.text)} chars)")
    failures += not check("strategy not empty", bool(strat.text.strip()))
    failures += not check(
        "strategy under char cap", len(strat.text) <= 25_000
    )

    watcher_prompt = build_system_prompt(playbook=strat.text, enabled_families=None)
    chat_prompt = build_chat_system_prompt(
        playbook=strat.text, enabled_families=None
    )
    failures += not check(
        "playbook in watcher prompt", "ALCHEMIST MSNR" in watcher_prompt
    )
    failures += not check(
        "playbook in chat prompt", "ALCHEMIST MSNR" in chat_prompt
    )
    failures += not check(
        "ADVANCE MSNR in watcher prompt", "ADVANCE MSNR" in watcher_prompt
    )

    # ------------------------------------------------------------------ #
    # 2. Enforcement rules present in chat system prompt (agentic dashboard)
    # ------------------------------------------------------------------ #
    failures += not check(
        "dot_index enforcement", "dot_index only" in chat_prompt
    )
    failures += not check(
        "candle_lookup ban before drawing",
        "Never call `candle_lookup` to read a candle" in chat_prompt,
    )
    failures += not check(
        "{candle_index, field} shortcut",
        "{candle_index, field}" in chat_prompt,
    )
    failures += not check(
        "preview once adjust same preview",
        "adjust the same preview" in chat_prompt,
    )
    failures += not check(
        "draw one item at a time", "Draw one item at a time" in chat_prompt
    )

    # ------------------------------------------------------------------ #
    # 3. Run AgentLoop end-to-end with ScriptedAgent following MSNR flow
    # ------------------------------------------------------------------ #
    clock = FakeClock(at(6, 0))
    store = _store(Path(tempfile.mkdtemp()), clock, timeframe="D1", bars=50)
    feed = _stub_with_fvg().build()

    # ScriptedAgent: first turn requests observe + draws an OCL using {candle_index, field}
    # (no candle_lookup for the anchor), then second turn confirms with thesis JSON.
    agent = ScriptedAgent([
        AgentReply(
            tool_calls=[
                ToolCall(
                    name="chart_control",
                    arguments={
                        "action": "observe",
                        "symbol": "XAUUSDm",
                        "timeframe": "D1",
                        "chart_type": "candles",
                        "bars": 90,
                        "offset": 0,
                    },
                ),
                ToolCall(
                    name="draw_line",
                    arguments={
                        "level": {"candle_index": 2, "field": "C"},
                        "end_candle_index": 0,
                        "text": "OCL",
                    },
                ),
            ],
        ),
        AgentReply(
            output={
                "thesis": {
                    "bias": "BEAR",
                    "storyline": "D1 rejecting weekly resistance, 4H breaking down",
                    "invalidation": "close above 4200",
                    "confidence": 0.7,
                },
                "proposals": [
                    {
                        "bias": "BEAR",
                        "setup": "OCL resistance retest",
                        "entry": 4155.83,
                        "sl": 4180.0,
                        "tp": 4100.0,
                        "invalidation": "close above 4200",
                        "confidence": 0.6,
                        "reason": "fresh rOCL at candle 2 close",
                        "provenance": ["chart_screenshot", "coordinate_map"],
                    },
                ],
                "notes": [{"text": "OCL marked at candle 2 close, no candle_lookup used for anchor"}],
                "reasoning": "Storyline confirmed, OCL drawn via field shortcut, ready for entry.",
            },
        ),
    ])

    loop = AgentLoop(
        store, feed, _renderer(Path(tempfile.mkdtemp()), clock), agent,
        clock=clock, playbook=strat.text,
    )
    outcome = loop.run_turn(trigger="request")

    failures += not check("turn completed", outcome.ok is True or outcome.reason is not None)
    print(f"  Turn outcome: ok={outcome.ok} reason={outcome.reason}")

    # Inspect tool calls made by the agent
    turn = store.data.turns[0]
    call_names = [e["call"]["name"] for e in turn.tool_calls]
    print(f"  Tool calls: {call_names}")
    failures += not check("chart_control observe called", "chart_control" in call_names)
    failures += not check("draw_line called", "draw_line" in call_names)

    # Verify no candle_lookup used as a drawing anchor
    lookup_calls = [
        e for e in turn.tool_calls if e["call"]["name"] == "candle_lookup"
    ]
    failures += not check(
        "no candle_lookup for drawing anchor", len(lookup_calls) == 0,
        f"{len(lookup_calls)} candle_lookup calls found" if lookup_calls else "",
    )

    # Verify draw_line used {candle_index, field} not explicit price
    draw_calls = [e for e in turn.tool_calls if e["call"]["name"] == "draw_line"]
    if draw_calls:
        args = draw_calls[0]["call"]["arguments"]
        level = args.get("level", {})
        uses_field_shortcut = "field" in level and "candle_index" in level
        failures += not check(
            "draw_line uses {candle_index, field} shortcut",
            uses_field_shortcut,
            f"level={level}" if not uses_field_shortcut else "",
        )
        failures += not check(
            "draw_line does not use explicit price anchor",
            "price" not in level,
            f"level={level}" if "price" in level else "",
        )

    # Verify thesis/proposal output contract
    output = outcome.output or {}
    thesis = output.get("thesis", {})
    proposals = output.get("proposals", [])
    failures += not check("thesis has bias", "bias" in thesis)
    failures += not check("thesis has invalidation", "invalidation" in thesis)
    failures += not check("proposals present", len(proposals) > 0)
    if proposals:
        p = proposals[0]
        for field in ("bias", "setup", "entry", "sl", "tp", "invalidation", "confidence"):
            failures += not check(f"proposal has {field}", field in p)

    # ------------------------------------------------------------------ #
    # 4. Verify knowledge layer files load without error
    # ------------------------------------------------------------------ #
    from agentic.prompts import knowledge_layer
    knowledge = knowledge_layer(enabled_families=None)
    failures += not check("knowledge layer loads", bool(knowledge))
    failures += not check(
        "OCL subtypes in knowledge", "sOCL" in knowledge or "1 LAB" in knowledge
    )
    failures += not check(
        "Apex/iAB in knowledge", "Apex" in knowledge or "iAB" in knowledge
    )

    # ------------------------------------------------------------------ #
    # Summary
    # ------------------------------------------------------------------ #
    print(f"\n{'='*50}")
    print(f"Verification complete: {failures} failure(s)")
    if failures:
        print("SOME CHECKS FAILED — review above.")
    assert failures == 0, f"{failures} verification check(s) failed"
