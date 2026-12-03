"""End-to-end verification of Advance MSNR top-down analysis flow.

Covers:
1. Strategy loads & injects into system prompts (watcher + chat)
2. Enforcement rules: dot_index only, candle_lookup ban before drawing, preview-once-confirm
3. Top-down analysis: FTFL (D1) → STFL (H4) → TTFL (H1) box/line marking
4. POI marking across timeframes with {candle_index, field} anchors (no candle_lookup)
5. Entry level identification at TTFL equilibrium
6. JSON output contract (Part D) with ftfl/stfl/ttfl fields
7. Knowledge layer: OCL subtypes, Apex/iAB, zone box marking

No network, no MT5, no browser. Pure Python via AgentLoop + ScriptedAgent.
"""
from __future__ import annotations

from pathlib import Path
import tempfile

from agentic.strategy import load_strategy
from agentic.prompts import build_system_prompt, build_chat_system_prompt, knowledge_layer
from agentic.agent_loop import AgentLoop, AgentReply, ScriptedAgent, ToolCall
from agentic.store import ContextStore
from tests.test_agentic._fixtures import FakeClock, at
from tests.test_agentic.test_agent_loop import _store, _stub_with_fvg, _renderer


def check(label, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {label}" + (f" — {detail}" if detail and not condition else ""))
    return condition


def test_advance_msnr_top_down_entry() -> None:
    """Full top-down analysis: FTFL->STFL->TTFL, POI marking, entry level."""
    failures = 0

    # ------------------------------------------------------------------ #
    # 1. Strategy loads & injects
    # ------------------------------------------------------------------ #
    from config.settings import STRATEGY_DIR, STRATEGY_ACTIVE

    strat = load_strategy(str(STRATEGY_DIR), STRATEGY_ACTIVE)
    print(f"\nLoaded strategy: {strat.name} ({len(strat.text)} chars)")
    failures += not check("strategy not empty", bool(strat.text.strip()))

    watcher_prompt = build_system_prompt(playbook=strat.text, enabled_families=None)
    chat_prompt = build_chat_system_prompt(playbook=strat.text, enabled_families=None)
    failures += not check("playbook in watcher prompt", "ALCHEMIST MSNR" in watcher_prompt)
    failures += not check("playbook in chat prompt", "ALCHEMIST MSNR" in chat_prompt)

    # ------------------------------------------------------------------ #
    # 2. Enforcement rules present in chat system prompt
    # ------------------------------------------------------------------ #
    failures += not check("dot_index enforcement", "dot_index only" in chat_prompt)
    failures += not check(
        "candle_lookup ban before drawing",
        "Never call `candle_lookup` to read a candle" in chat_prompt,
    )
    failures += not check("{candle_index, field} shortcut", "{candle_index, field}" in chat_prompt)
    failures += not check("preview once / adjust same preview", "adjust the same preview" in chat_prompt)

    # ------------------------------------------------------------------ #
    # 3. Top-down analysis in ONE turn (multiple tool rounds)
    # Round 1: observe D1 (FTFL) + draw FTFL POI box
    # Round 2: observe H4 (STFL) + draw STFL line inside FTFL box
    # Round 3: observe H1 (TTFL) — no S/R inside STFL box -> equilibrium
    # Round 4: emit thesis JSON + proposal at TTFL equilibrium
    # ------------------------------------------------------------------ #
    clock = FakeClock(at(6, 0))
    store = _store(Path(tempfile.mkdtemp()), clock, timeframe="D1", bars=90)
    feed = _stub_with_fvg().build()

    agent = ScriptedAgent([
        # Round 1: FTFL on D1
        AgentReply(tool_calls=[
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
                name="draw_box",
                arguments={
                    "upper": {"candle_index": 5, "field": "H"},
                    "lower": {"candle_index": 5, "field": "L"},
                    "left_candle_index": 5,
                    "right_candle_index": 0,
                    "text": "FTFL",
                },
            ),
        ]),
        # Round 2: STFL on H4 inside FTFL box
        AgentReply(tool_calls=[
            ToolCall(
                name="chart_control",
                arguments={
                    "action": "observe",
                    "symbol": "XAUUSDm",
                    "timeframe": "H4",
                    "chart_type": "candles",
                    "bars": 120,
                    "offset": 0,
                },
            ),
            ToolCall(
                name="draw_line",
                arguments={
                    "level": {"candle_index": 3, "field": "C"},
                    "end_candle_index": 0,
                    "text": "STFL",
                },
            ),
        ]),
        # Round 3: TTFL on H1
        AgentReply(tool_calls=[
            ToolCall(
                name="chart_control",
                arguments={
                    "action": "observe",
                    "symbol": "XAUUSDm",
                    "timeframe": "H1",
                    "chart_type": "candles",
                    "bars": 240,
                    "offset": 0,
                },
            ),
        ]),
        # Round 4: thesis JSON + proposal at TTFL equilibrium
        AgentReply(output={
            "thesis": {
                "bias": "BEAR",
                "storyline": "Weekly reject Weekly resistance, Daily breaking down",
                "invalidation": "close above FTFL upper band",
                "confidence": 0.75,
            },
            "proposals": [
                {
                    "bias": "BEAR",
                    "setup": "FTFL/STFL/TTFL equilibrium entry",
                    "entry": 4050.0,
                    "sl": 4100.0,
                    "tp": 3950.0,
                    "invalidation": "close above FTFL upper band",
                    "confidence": 0.65,
                    "reason": "TTFL equilibrium inside STFL box inside FTFL box",
                    "provenance": ["chart_screenshot", "coordinate_map"],
                },
            ],
            "notes": [
                {"text": "FTFL: D1 candle 5 S/R box marked"},
                {"text": "STFL: H4 candle 3 close line inside FTFL box"},
                {"text": "TTFL: H1 equilibrium entry at 4050"},
            ],
            "reasoning": "Top-down analysis complete: FTFL->STFL->TTFL, entry at TTFL equilibrium.",
        }),
    ])

    loop = AgentLoop(
        store, feed, _renderer(Path(tempfile.mkdtemp()), clock), agent,
        clock=clock, playbook=strat.text,
    )
    outcome = loop.run_turn(trigger="request")

    # Inspect tool calls made across all rounds of the turn
    turn = store.data.turns[0]
    all_tool_calls = [e["call"]["name"] for e in turn.tool_calls]
    print(f"\n  Turn outcome: ok={outcome.ok} reason={outcome.reason}")
    print(f"  Tool calls across rounds: {all_tool_calls}")

    # ------------------------------------------------------------------ #
    # 4. Assertions on tool usage
    # ------------------------------------------------------------------ #
    failures += not check("chart_control observe called across rounds", "chart_control" in all_tool_calls)
    failures += not check("draw_box called (FTFL POI)", "draw_box" in all_tool_calls)
    failures += not check("draw_line called (STFL/TTFL)", "draw_line" in all_tool_calls)

    # No candle_lookup used anywhere as a drawing anchor
    lookup_calls = [c for c in all_tool_calls if c == "candle_lookup"]
    failures += not check("zero candle_lookup calls in top-down flow", len(lookup_calls) == 0,
                          f"{len(lookup_calls)} found")

    # Verify each draw used {candle_index, field} not explicit price
    draw_calls = [e for e in turn.tool_calls if e["call"]["name"] in ("draw_box", "draw_line")]
    for dc in draw_calls:
        args = dc["call"]["arguments"]
        level = args.get("level", args.get("upper", {}))
        uses_field_shortcut = "field" in level and "candle_index" in level
        failures += not check(
            f"{dc['call']['name']} uses {{candle_index, field}} shortcut",
            uses_field_shortcut,
            f"level={level}" if not uses_field_shortcut else "",
        )

    # ------------------------------------------------------------------ #
    # 5. Final output contract (Part D)
    # ------------------------------------------------------------------ #
    output = outcome.output or {}
    thesis = output.get("thesis", {})
    proposals = output.get("proposals", [])

    failures += not check("turn ok", outcome.ok is True)
    failures += not check("thesis has bias", "bias" in thesis)
    failures += not check("thesis has storyline", "storyline" in thesis)
    failures += not check("thesis has invalidation", "invalidation" in thesis)
    failures += not check("proposals present", len(proposals) > 0)

    if proposals:
        p = proposals[0]
        for field in ("bias", "setup", "entry", "sl", "tp", "invalidation", "confidence"):
            failures += not check(f"proposal has {field}", field in p)
        failures += not check("entry is numeric", isinstance(p.get("entry"), (int, float)))

    # ------------------------------------------------------------------ #
    # 6. Knowledge layer
    # ------------------------------------------------------------------ #
    knowledge = knowledge_layer(enabled_families=None)
    failures += not check("knowledge layer loads", bool(knowledge))
    failures += not check("OCL subtypes present", "sOCL" in knowledge or "1 LAB" in knowledge)
    failures += not check("Apex/iAB present", "Apex" in knowledge or "iAB" in knowledge)
    failures += not check("zone box marking present", "box" in knowledge.lower() or "FTFL" in knowledge)

    # ------------------------------------------------------------------ #
    # Summary
    # ------------------------------------------------------------------ #
    print(f"\n{'='*60}")
    print(f"Top-down entry verification: {failures} failure(s)")
    print(f"Tool calls across rounds: {all_tool_calls}")
    if failures:
        print("SOME CHECKS FAILED — review above.")
    assert failures == 0, f"{failures} verification check(s) failed"


if __name__ == "__main__":
    test_advance_msnr_top_down_entry()
    print("\nAll top-down entry checks passed.")
