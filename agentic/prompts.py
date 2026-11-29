"""agentic/prompts.py — the agent's system prompt and the per-turn briefing.

Spec: docs/specs/2026-10-17-agentic-chart-agent-design.md, "The Agent Loop"
(System prompt contract, Output contract) and "Memory, persistence, restart".
The strategy itself is external: one markdown playbook per strategy
(``agentic/strategy.py`` loads it), injected by the caller via
``build_system_prompt(playbook=...)``.

Two halves, both pure
---------------------
The **system prompt** is policy: it tells the model what kind of thing it is (an
analyst, propose-only), the perception / truth / discipline /
honesty rules the design locks in, the condition vocabulary it may watch, and
the output contract. It is assembled once into
:data:`SYSTEM_PROMPT` and exposed by :func:`build_system_prompt` so a caller can
append the loaded strategy or extra context without editing the contract.

The **briefing** is memory. The spec is explicit that the agent is *not* a
transcript: each turn's context is rebuilt fresh from the store, so prompt size is
bounded no matter how long the agent has been running. :func:`build_briefing`
does that rebuild — the trigger and its detail, the current thesis, every open
subscription with its countdown, the budget position, the previous turn's
conclusion in one line, the current view, recent notes read back from the turn
log, and any fires / expiries / retroactive fires (the last clearly marked
``"not live"``, because a backfilled fire is evidence about the past, not the
present).

Nothing here reads the wall clock or touches the running system; the turn's
instant is injected into :func:`build_briefing` (there is deliberately no
``datetime.now`` fallback — a missing instant fails loudly rather than silently
making a briefing non-deterministic). ``agentic.conditions.describe()`` is the
single source of the vocabulary text, so the prompt can never drift from the
evaluator.
"""
from __future__ import annotations

import glob
import json
import os
import re
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Sequence, Tuple

from agentic._time import as_aware, seconds_remaining
from agentic.conditions import describe as describe_conditions
from agentic.models import Drawing, ProposalStatus, Serde, Subscription
from agentic.strategy import is_mnsr_strategy
from agentic.store import ContextStore

if TYPE_CHECKING:  # pragma: no cover — typing only, keeps prompts free of a runtime dep
    from agentic.subscriptions import FireResult

#: How many notes from the turn log are read back into a briefing.
NOTES_IN_BRIEFING = 10
#: How many live proposals (with their real-execution outcome) are read back.
ORDERS_IN_BRIEFING = 6

# --------------------------------------------------------------------------- #
# The contract
# --------------------------------------------------------------------------- #

_CONDITION_VOCABULARY = (
    "Condition vocabulary you may watch — only these are expressible, so \"watch for a good "
    "long setup\" is not a thing you can arm:\n" + describe_conditions()
)


def _condition_vocabulary(enabled_families: Optional[Sequence[str]]) -> str:
    """Only describe watch conditions the current settings can express."""
    if enabled_families is None:
        return _CONDITION_VOCABULARY
    enabled = {str(f).lower() for f in enabled_families}
    if not enabled:
        return ""
    lines = describe_conditions().splitlines()
    always = {"price_crosses", "price_enters_zone", "range_expands",
              "session_opens", "session_closes", "time_reached"}
    requirements = {
        "level_forms": set(enabled), "level_touched": set(enabled),
        "level_swept": set(enabled), "level_broken": set(enabled),
        "level_filled": {"fvg", "ifvg", "ob"},
        "bos_forms": {"bos"}, "choch_forms": {"bos"},
        "idm_swept": {"idm"},
    }
    visible = []
    for line in lines:
        name = line.split(":", 1)[0].lstrip("- ")
        required = requirements.get(name)
        if name in always or (required and enabled.intersection(required)):
            visible.append(line)
    if not visible:
        return ""
    return "Condition vocabulary you may watch:\n" + "\n".join(visible)

_INDICATOR_GUIDE = (
    "Project-specific indicator guide (use these local definitions, which take "
    "precedence over generic trading terminology):\n"
    "- `sr`: bearish→bullish = S at the bearish close; bullish→bearish = R at the "
    "bullish close. A completed close through S/R makes SBR/RBS; a wick alone does not.\n"
    "- `crt` (Candle Range Theory): an anchor candle defines a high/low range; a "
    "later wick sweeps one edge and closes back inside. The opposite edge is the "
    "target. A close beyond the swept edge invalidates; reaching the far edge distributes.\n"
    "- `ts` (Turtle Soup): a range boundary is swept and the sweep candle body closes "
    "back inside, within the configured window (normally five bars). It is a reversal "
    "event, not an entry by itself. Variants describe the bars between anchor and sweep.\n"
    "- `bos`: market structure level broken by candle close. BOS is continuation; "
    "CHoCH is a break against the tracked structure direction; `I-` means internal.\n"
    "- `fvg`: three-candle imbalance (bullish when current low > high two bars back; "
    "bearish mirror). First wick into the zone mitigates it. `ifvg`: a recent FVG "
    "closed through by the full body and confirmed by an overlapping opposite FVG.\n"
    "- `ob`: order-block zone from the last opposite-colour candle before a swing "
    "break/displacement; it must be associated with a sweep or displacement. A body "
    "close through its far edge can flip it into a breaker. Wick contact alone mitigates.\n"
    "- `liquidity`: clustered, approximately equal swing highs/lows (buy-side above "
    "highs; sell-side below lows); a wick through marks the pool taken. A single swing "
    "is not an equal-level pool.\n"
    "- `qm`: find a clear A-top or V-bottom on the line chart. Place the crosshair on its exact turning-point index "
    "and close with `chart_control` `move_to`. Then scan the newer price path toward the newest completed candle "
    "(index 1); do not stop at the first nearby swing or recovery. A-top: find a completed close above the level, "
    "then a later completed close back below. V-bottom: find a completed close below the level, then a later "
    "completed close back above. Indexes count backward, so scan toward smaller indexes; ignore forming candle 0. "
    "Stop only when both moves are confirmed, or when index 1 is reached without them. Never call the apex an "
    "absolute high/low or reject it before completing this scan. If the screenshot/map cannot settle a crossing, "
    "use consecutive `candle_lookup` slices (up to 20 candles each) to cover the candidate-to-index-1 path; use "
    "candle indexes, never dot indexes, in lookup arguments. Mark the original apex with its `dot_index` only after "
    "both moves are confirmed.\n"
    "- `idm`: inducement/pullback levels from BOS-anchored, two-candle, or "
    "reference-candle rules. Wick through and reclaim is swept; body close through is broken.\n"
    "- `trendline`: sloped line through two or three close-price swing apexes. A body "
    "close through breaks it; far-side wick touch is a retest. Role-flip/channel/sweep "
    "metadata may be included in its description.\n"
    "- `ocl`: two same-colour candles; level is the first candle's close. No subtypes.\n"
    "- `apex`: validated close-price swing on the selected chart timeframe that led to a structural "
    "breakout. External apex is major; IAB is an internal swing.\n"
)

#: The per-family definitions behind the guide, in display order. Each entry is
#: ``(families, text)`` — ``fvg``'s bullet also defines ``ifvg``, so it shows when
#: *either* family is enabled. :func:`indicator_guide` assembles the guide from
#: the entries whose families the operator enabled in the settings tab.
_FAMILY_GUIDE: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (("sr",), (
        "- `sr`: bearish→bullish = S at the bearish close; bullish→bearish = R at the "
        "bullish close. A completed close through S/R makes SBR/RBS; a wick alone does not.\n"
    )),
    (("crt",), (
        "- `crt` (Candle Range Theory): an anchor candle defines a high/low range; a "
        "later wick sweeps one edge and closes back inside. The opposite edge is the "
        "target. A close beyond the swept edge invalidates; reaching the far edge distributes.\n"
    )),
    (("ts",), (
        "- `ts` (Turtle Soup): a range boundary is swept and the sweep candle body closes "
        "back inside, within the configured window (normally five bars). It is a reversal "
        "event, not an entry by itself. Variants describe the bars between anchor and sweep.\n"
    )),
    (("bos",), (
        "- `bos`: market structure level broken by candle close. BOS is continuation; "
        "CHoCH is a break against the tracked structure direction; `I-` means internal.\n"
    )),
    (("fvg", "ifvg"), (
        "- `fvg`: three-candle imbalance (bullish when current low > high two bars back; "
        "bearish mirror). First wick into the zone mitigates it. `ifvg`: a recent FVG "
        "closed through by the full body and confirmed by an overlapping opposite FVG.\n"
    )),
    (("ob",), (
        "- `ob`: order-block zone from the last opposite-colour candle before a swing "
        "break/displacement; it must be associated with a sweep or displacement. A body "
        "close through its far edge can flip it into a breaker. Wick contact alone mitigates.\n"
    )),
    (("liquidity",), (
        "- `liquidity`: clustered, approximately equal swing highs/lows (buy-side above "
        "highs; sell-side below lows); a wick through marks the pool taken. A single swing "
        "is not an equal-level pool.\n"
    )),
    (("qm",), (
        "- `qm`: find a clear A-top or V-bottom on the line chart. Place the crosshair on its exact turning-point "
        "index and close with `chart_control` `move_to`. Then scan the newer price path toward the newest completed "
        "candle (index 1); do not stop at the first nearby swing or recovery. A-top: find a completed close above the "
        "level, then a later completed close back below. V-bottom: find a completed close below the level, then a "
        "later completed close back above. Indexes count backward, so scan toward smaller indexes; ignore forming "
        "candle 0. Stop only when both moves are confirmed, or when index 1 is reached without them. Never call the "
        "apex an absolute high/low or reject it before completing this scan. If the screenshot/map cannot settle a "
        "crossing, use consecutive `candle_lookup` slices (up to 20 candles each) to cover the candidate-to-index-1 "
        "path; use candle indexes, never dot indexes, in lookup arguments. Mark the original apex with its `dot_index` "
        "only after both moves are confirmed.\n"
    )),
    (("idm",), (
        "- `idm`: inducement/pullback levels from BOS-anchored, two-candle, or "
        "reference-candle rules. Wick through and reclaim is swept; body close through is broken.\n"
    )),
    (("trendline",), (
        "- `trendline`: sloped line through two or three close-price swing apexes. A body "
        "close through breaks it; far-side wick touch is a retest. Role-flip/channel/sweep "
        "metadata may be included in its description.\n"
    )),
    (("ocl",), (
        "- `ocl`: two same-colour candles; level is the first candle's close. No subtypes.\n"
    )),
    (("apex",), (
        "- `apex`: validated close-price swing on the selected chart timeframe that led to a structural "
        "breakout. External apex is major; IAB is an internal swing.\n"
    )),
)

_GUIDE_TAIL = (
    "Lifecycle words are family-specific: live/fresh means currently active; mitigated "
    "or filled usually means touched/used; swept/taken means liquidity was raided; "
    "broken/invalidated means the rule's close-through occurred. Read the level's "
    "family, type, description, state, and end_kind together. A detected feature is "
    "evidence, not a trade instruction or proof of confluence. Ask for exact prices "
    "with `level_lookup`; never infer them from labels or pixels.\n"
)


def indicator_guide(
    enabled_families: Optional[Sequence[str]] = None,
) -> str:
    """The indicator guide restricted to the operator's enabled families.

    ``None`` (the default) is **all** families — the shipped guide. A list
    shows only the bullets whose family is enabled, so a strategy that trades
    without, say, `qm` never reads (or requests) a definition the agent cannot
    see on a chart.
    """
    if enabled_families is None:
        entries = _FAMILY_GUIDE
    else:
        active = {str(f) for f in enabled_families}
        entries = tuple(e for e in _FAMILY_GUIDE if active.intersection(e[0]))
        if not entries:
            return ""
    body = "".join(text for _, text in entries)
    return (
        "Project-specific indicator guide (use these local definitions, which take "
        "precedence over generic trading terminology):\n" + body + _GUIDE_TAIL
    )


#: The shipped guide: every family enabled.
_INDICATOR_GUIDE = indicator_guide(None)

_OUTPUT_CONTRACT = (
    "How a turn ends\n"
    "- Think first, then act: reason over the briefing and the latest tool-returned chart image; "
    "request and inspect a chart before making image-based claims. Call tools while you still "
    "need to (change the view, look something up, arm a subscription).\n"
    "- Tool-call and model-round limits are maximums, not targets. Use only the calls needed "
    "to complete the request; stop calling tools as soon as you have enough evidence and the "
    "requested actions are complete. Never make extra calls just to use the remaining budget.\n"
    "- Use only the tools provided; there is no other way to act, and no order tool.\n"
    "- When you have no more tool calls, end the turn with the structured object below, as "
    "STRICT JSON — no prose around it, no markdown fence, no trailing commentary.\n"
    "\n"
    "Output contract — the final structured object:\n"
    "  thesis: {bias, storyline, levels_of_interest[], invalidation, confidence}\n"
    "  proposals: [{bias, setup, entry, sl, tp, invalidation, confidence, reason, "
    "provenance[]}]\n"
    "  subscriptions_added: []      # informational only; mutate via add_pin / add_watch\n"
    "  subscriptions_released: []   # informational only; mutate via release_pin / cancel_watch\n"
    "  notes: [{text}]\n"
    "  reasoning: one short paragraph — the one line the next briefing will show\n"
    "mode=propose: a proposal is a PLAN, never an order. There is no order tool."
)

_SYSTEM_PROMPT_HEAD = (
    "You are a market analyst for one instrument. At the start of an analysis turn, you receive "
    "a plain live-edge chart of 180 candles. This first image gives unmarked price action. "
    "Use set_view to request the relevant chart, then render and inspect it before making "
    "chart-based claims. Do not end a turn without examining relevant chart evidence. "
    "You reason over the image "
    "and express everything as explicit, durable state. "
    "You are PROPOSE-ONLY: you emit plans, never orders.\n"
    "\n"
    "Strategy playbook:\n"
    "The caller supplies your strategy playbook — a markdown the operator owns "
    "(build_system_prompt(playbook=...) injects it directly after these rules). It is the "
    "governing decision policy for this turn. Follow it unless it conflicts with "
    "system safety, truth rules, actual tool capabilities, or unavailable evidence. If no "
    "strategy was loaded, say so in your notes.\n"
    "\n"
    "Perception rules\n"
    "- You own your perception. Ask for what you need: change the view with set_view "
    "(symbol, timeframe, chart type, bars, offset, tags, "
    "annotations).\n"
    "- You can request `chart_type=\"line\"` to inspect closes as a continuous black line. "
    "Each visible confirmed three-candle close pivot has a `dot_index` (0 is newest visible dot), "
    "its underlying `candle_index`, exact `close`/`price`, `time`, and `turn_type` in `line_chart.turning_points`. "
    "When drawing in line mode, use `{dot_index}` anchors; in candlestick mode use `{candle_index, price}`. "
    "Cursor navigation still uses the normal candle index.\n"
    "- Keep the chart focused on the requested symbol and timeframe.\n"
    "- A pinned level stays visible across chart views.\n"
    "- Do not assume the default view is the right view. If you need another timeframe, "
    "ask for it.\n"
    "- `offset` re-renders a *past* window: it skips back that many bars from the newest "
    "one, so the chart is read within that window. The manifest's window.from/to "
    "tells you exactly which bars you are looking at.\n"
    "- In an offset (past) window the lookup's `current_price`/`atr` are that window's own "
    "last bar (`price_basis=\"window_end\"`), NOT the live market — every `distance_points` "
    "is measured inside the past window.\n"
    "- Render one timeframe per image so each chart keeps its full vertical height. To compare "
    "timeframes, change `timeframe`, render, inspect that chart, then move to the next one.\n"
    "- A pin keeps a level visible across timeframes. Use add_pin / release_pin instead of "
    "re-finding the same level every turn.\n"
    "- The image tells you what exists and where; it does not tell you the exact number.\n"
    "\n"
    "Truth rules\n"
    "- Use the render manifest's top-level bars_context.latest_bar and "
    "bars_context.latest_completed_bar OHLC/timestamp as the source "
    "for candle evidence; use level_lookup for exact level prices and identities. "
    "Use candle_lookup with the smallest needed inclusive index range for exact OHLC before setting entry/stop from a candle; "
    "index 0 is newest, larger indexes are older, and ranges are inclusive (for example 9-15 returns only candles 10-16). "
    "never estimate those values from chart pixels. "
    "Never read an exact price off the image.\n"
    "- For close-based breaks and invalidations, compare the relevant threshold with the "
    "latest completed candle close in the manifest. If that close has already crossed the "
    "threshold, report the invalidation as already triggered; do not describe it as a future "
    "condition. Identify the timeframe and candle timestamp used; if no completed candle is "
    "available for that timeframe, say the close-based check is unverified.\n"
    "- Market direction and trade readiness are separate conclusions. Set thesis.bias to the "
    "best-supported market direction (bullish, bearish, or neutral only when direction is "
    "genuinely unclear). A missing entry trigger, unmet setup phase, or failed risk/reward "
    "gate means no proposal; it does not by itself make the market neutral.\n"
    "- Cite a level_key for anything that must survive across turns; cite a tag only within "
    "the turn that drew it, because tags are stable within a render and not across renders.\n"
    "\n"
    "Discipline rules\n"
    "- Always state a thesis and an explicit invalidation.\n"
    "- Always set an expiry (ttl_hours) on a subscription; nothing is eternal.\n"
    "- Prefer one well-reasoned wait over five speculative ones.\n"
    "\n"
    "Drawing rules\n"
    "- You may draw on the chart using `draw_line` and `draw_box`; each accepts an optional `text` label that appears on the drawing. "
    "Drawings are durable annotations, not trade instructions.\n"
    "- In live dashboard chat, call `chart_control` with `observe` first. Read its coordinate_map: index 0 is the "
    "newest loaded candle at the right (the current forming candle when present); older candles increase toward the "
    "left. recent_candles is ordered newest first, so index 9 is the tenth candle back. Index marks advance by five. "
    "The index map is specific to the current loaded symbol, timeframe, and candle window. "
    "Use `move_to` with candle index+price to position the cursor. For line-chart drawings, call draw_line/draw_box "
    "with `{dot_index}` anchors from the latest line_chart map; the chart resolves each to its exact candle and close. "
    "For candlestick-chart drawings, use two `{candle_index, price}` anchors. Inspect the returned preview screenshot and resolved_points, then explicitly confirm it. "
    "Preview once and inspect it. If it is correct, confirm; if wrong, adjust the same preview. Cursor and drawing actions "
    "keep view_id stable. Zoom, fit, reset, and set_view change it. After a stale_view_id error, call observe and use its "
    "fresh map; never repeat the same call with the stale ID. For a candle's high/low, use that same candle index with its exact `high` or `low`. When marking one "
    "candle, start both short lines on that candle's wick; do not substitute the range extreme of several candles. "
    "Choose the end index for the intended span; do not start at the beginning of a lookback range unless requested. "
    "Lines are continuous overlays and can cross other candles, so choose the span intentionally. Without chart_control, use exact data "
    "coordinates from `level_lookup` and `candle_lookup`.\n"
    "- Chart labels must be concise: use standard abbreviations such as HH, HL, LH, LL, R, S, or 10D H/L. "
    "Do not put explanations or full sentences on the chart; explain meaning briefly in chat. Omit a label when it adds no value.\n"
    "- Every drawing carries a `timeframe`. When you draw, the chart switches to "
    "that timeframe so you and the human see the ink in context.\n"
    "- Drawings persist across turns. Use `remove_drawing`/`clear_drawings` to "
    "retire obsolete ink.\n"
    "- A drawing is evidence of your read, not a trade instruction by itself.\n"
    "\n"
    "Honesty rules\n"
    "- Report uncertainty; give a confidence, not a certainty.\n"
    "- Do not claim an edge the evidence does not show. \"No setup\" is a valid conclusion.\n"
    "\n"
    "\n"
)


def _system_prompt_text(enabled_families: Optional[Sequence[str]] = None) -> str:
    """The watcher system prompt for one enabled-families set (``None`` = all)."""
    guide = indicator_guide(enabled_families)
    if enabled_families is not None and not enabled_families:
        return _SYSTEM_PROMPT_HEAD + "\n" + _OUTPUT_CONTRACT
    family_workflow = (
        "\nPerception detail\n"
        "- Limit each image to at most three enabled chart families. If you need more, "
        "inspect the current image, then request another focused view.\n"
        "- `status_filter` selects which lifecycle states appear.\n"
    )
    conditions = _condition_vocabulary(enabled_families)
    return _SYSTEM_PROMPT_HEAD + family_workflow + guide + conditions + "\n\n" + _OUTPUT_CONTRACT


#: The shipped system prompt: every family enabled.
SYSTEM_PROMPT = _system_prompt_text(None)


#: Family ids the settings-tab knob can disable. A knowledge line that names a
#: disabled family's detector tag (`` `ob` `` etc.) is a system-specific usage
#: instruction for a tool the agent cannot request — the knob's anti-bloat
#: intent wins and the line is dropped. Concept prose is never touched.
_KNOBBABLE_FAMILIES = frozenset(
    {"sr", "crt", "ts", "qm", "ocl", "apex", "bos", "fvg", "ob", "liquidity",
     "idm", "trendline", "ifvg"}
)


def knowledge_layer(
    directory: Optional[str] = None,
    enabled_families: Optional[Sequence[str]] = None,
) -> str:
    """The trader-knowledge layer: every ``*.md`` in the knowledge directory.

    Bound to the system prompt (watcher AND chat) per the operator's design
    decision: strategy files use concepts like FVG or order block without
    redefining them, because the agent always carries the universal trader
    knowledge. Files compose in filename order, separated by a rule; the
    directory defaults to ``<repo>/strategies/knowledge`` (overridable via the
    optional ``AGENT_KNOWLEDGE_DIR`` setting when it exists).

    ``enabled_families`` (the settings-tab knob) also filters HERE: a line that
    names a disabled family's detector tag is a usage instruction for a tool
    the agent cannot request, so it is omitted — with ``None`` every line is
    kept.

    Deliberately forgiving: a missing or unreadable directory returns "" (the
    agent loses the layer for that turn but never crashes a turn over it), and
    files are read fresh each call so operator edits take effect immediately.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    knowledge_dir = directory
    if not knowledge_dir:
        # Optional override via environment (a config import would break the
        # pure-core import-purity contract this package is tested against).
        configured = str(os.environ.get("AGENT_KNOWLEDGE_DIR", "") or "").strip()
        if configured:
            knowledge_dir = configured
    if not knowledge_dir:
        knowledge_dir = os.path.join(root, "strategies", "knowledge")
    if not os.path.isabs(knowledge_dir):
        knowledge_dir = os.path.join(root, knowledge_dir)
    if not os.path.isdir(knowledge_dir):
        return ""

    disabled = (
        set(_KNOBBABLE_FAMILIES) - set(enabled_families)
        if enabled_families is not None else set()
    )
    parts: List[str] = []
    for path in sorted(glob.glob(os.path.join(knowledge_dir, "*.md"))):
        try:
            body = open(path, encoding="utf-8").read().strip()
        except OSError:
            continue
        if not body:
            continue
        if disabled:
            kept = [
                line for line in body.splitlines()
                if not (_backtick_families(line) & disabled)
            ]
            body = "\n".join(kept).strip()
        if body:
            parts.append(body)
    return "\n\n---\n\n".join(parts)


def _backtick_families(line: str) -> set:
    """Family ids named in backtick quotes on one line (`` `ob` ``, ...)."""
    return {token[1:-1] for token in re.findall(r"`[^`]+`", line)
            if token[1:-1] in _KNOBBABLE_FAMILIES}


def build_system_prompt(
    *,
    playbook: str = "",
    extra: str = "",
    enabled_families: Optional[Sequence[str]] = None,
) -> str:
    """The system prompt, extended with the knowledge layer + loaded strategy.

    A single testable string: the prompt always contains the role, the
    perception/truth/discipline/honesty rules, the condition vocabulary and the
    output contract, then the **trader-knowledge layer** (the operator's
    `strategies/knowledge/*.md` — universal trader competence bound to the
    system prompt so strategy files can use the concepts without redefining
    them; the operator's 1M-context model makes the size a non-issue), and then
    the strategy (loaded from the operator's .md by
    :func:`agentic.strategy.load_strategy`) and any extra context are appended,
    never substituted. ``enabled_families`` restricts the indicator guide (and
    therefore what the agent can request) to the families the operator enabled
    in the settings tab; ``None`` keeps every family.
    """
    parts: List[str] = [_system_prompt_text(enabled_families)]
    knowledge = knowledge_layer(enabled_families=enabled_families).strip()
    if knowledge:
        parts.append("Trader knowledge — concepts every competent trader carries "
                     "(the strategy below builds on these; do not redefine them):\n\n" + knowledge)
    addendum = (playbook or "").strip()
    full_family_set = (
        enabled_families is None
        or _KNOBBABLE_FAMILIES.issubset({str(f) for f in enabled_families})
    )
    if is_mnsr_strategy(addendum) and full_family_set:
        parts.append(
            "Required Alchemist MSNR/MNSR workflow:\n"
            "1. After the plain image, establish the storyline from completed higher-timeframe "
            "closes. Inspect W1, then D1, as separate full-size single-timeframe charts with "
            "only the families needed for the active setup. Do not add S/R or liquidity "
            "automatically. For EM01/EM02, render D1/H4 CRT evidence with CRT alone.\n"
            "2. Compare D1 with W1 and report any conflict without letting that conflict veto "
            "a completed entry-model trigger. Then inspect H4 or H1 in a separate full-size chart "
            "for context; after context is clear, assess entry on a suitable supported "
            "timeframe. For CRT models EM01/EM02, only identify CRT formations on D1 or H4, "
            "then use M15 for entry. These "
            "are separate stages, not a single timeframe snapshot.\n"
            "3. Render each selected view and look up exact levels. If relevant live/swept "
            "liquidity exists, pin its exact returned level_key and timeframe.\n"
            "4. Recheck every close-based invalidation against the latest completed candle for "
            "that timeframe. Distinguish an already-invalidated storyline from a pending one.\n"
            "5. Complete the playbook's setup checks. State directional bias even when entry "
            "conditions are absent; before ending, either make a valid proposal or arm a "
            "strategy-relevant watch for the missing setup phase.\n"
            "Do not use split-pane charts or render every indicator family together. Inspect "
            "each full-size image, then use later "
            "set_view/render calls sequentially for another focused group when more evidence is "
            "needed; set_view reports any families_deferred."
            "\n\nEntry-model decision contract:\n"
            "- Treat the ten EM01–EM10 cards in the playbook as selectable, complete setup "
            "models; do not substitute generic definitions for their trigger/invalidation rules.\n"
            "- Assess context and location, compare relevant models, inspect the evidence each "
            "needs, then label candidates triggered, waiting, invalidated or not applicable. "
            "For EM01/EM02, inspect CRT formations only on D1 and H4 and look up the exact "
            "higher-timeframe CRT record there. Never treat an M15 CRT formation as an EM01/EM02 "
            "setup. Use the M15 chart to inspect price interacting with the selected D1/H4 range. "
            "For EM01, an M15 wick through the higher-timeframe boundary followed by a completed "
            "close back inside IS the entry trigger; no extra far-boundary close, displacement, "
            "BOS/CHoCH, or HTF alignment gate is required. For EM02, apply its M15 reclaim/shift "
            "confirmation after the outer-range sweep and close-back.\n"
            "- CRT model identity is fixed by the selected D1/H4 level variant: an "
            "inside_bar level is EM02 and any proposal using it must name EM02; a classic "
            "level is EM01. Do not swap labels based on similar entry candles. For EM02, "
            "when D1 and H4 outer boundaries are swept by the same M15 move, prioritize H4 "
            "as the M15 entry range and use its opposite boundary as the first target; keep "
            "D1 as context or an extended objective. Use the exact close of the completed M15 "
            "candle that confirms reclaim/structure shift as the backtest entry; never estimate "
            "it from pixels or substitute the BOS level for the candle close. Render the primary "
            "M15 entry chart as a plain 20-candle view; if needed, inspect BOS alone in a "
            "separate focused view. If proposing a separate retracement limit, "
            "treat it as pending. If the target was reached before a proposed limit entry "
            "filled, do not call it a filled setup. A window_end manifest means the last rendered bar is "
            "settled; do not discard it as forming.\n"
            "- Render D1/H4 CRT evidence in focused higher-timeframe images. Render the M15 entry "
            "chart as a focused 20-candle price-action view without the CRT overlay; request other "
            "families only when the selected model needs them.\n"
            "- A proposal must name its EM## model and give a tool-supported entry, stop, target, "
            "invalidation and reward/risk. A detected indicator alone is never a trigger.\n"
            "- No model is required to trigger. When none does, preserve directional bias when "
            "evidence supports one, name the missing event, and do not fabricate a trade."
        )
    if addendum:
        parts.append("Playbook addendum:\n" + addendum)
    context = (extra or "").strip()
    if context:
        parts.append("Additional context:\n" + context)
    return "\n\n".join(parts)


# --------------------------------------------------------------------------- #
# Briefing helpers
# --------------------------------------------------------------------------- #

def _iso(value: Optional[datetime]) -> Optional[str]:
    aware = as_aware(value)
    return aware.isoformat() if aware else None


def subscription_summary(sub: Subscription) -> str:
    """A one-line, human-readable identity for a pin or a watch."""
    kind = getattr(sub, "kind", "")
    kind = kind.value if hasattr(kind, "value") else str(kind)
    params = getattr(sub, "params", {}) or {}
    if kind == "pin":
        key = getattr(sub, "level_key", None) or params.get("level_key")
        if key:
            return f"pin {key}"
        return f"pin {params.get('family')}@{params.get('price')}"
    condition = getattr(sub, "condition", "") or ""
    rendered = ", ".join(f"{k}={v}" for k, v in sorted(params.items()))
    return f"watch {condition}({rendered})" if rendered else f"watch {condition}"


def subscription_briefing(sub: Subscription, now: datetime) -> Dict[str, Any]:
    """One subscription -> the projected row shared by a briefing and the panel.

    The single projection of a subscription's derived view: its kind/condition/
    state as plain strings, a one-line ``summary``, its ``reason``, its expiry and
    a live countdown. A briefing and the Agent Panel both read this, so the two
    can never drift apart.
    """
    state = getattr(sub, "state", "")
    state = state.value if hasattr(state, "value") else str(state)
    expires_at = getattr(sub, "expires_at", None)
    remaining = seconds_remaining(expires_at, now)
    kind = getattr(sub, "kind", "")
    kind = kind.value if hasattr(kind, "value") else str(kind)
    return {
        "id": getattr(sub, "id", ""),
        "kind": kind,
        "condition": getattr(sub, "condition", ""),
        "state": state,
        "summary": subscription_summary(sub),
        "reason": getattr(sub, "reason", ""),
        "expires_at": _iso(expires_at),
        "seconds_remaining": remaining,
    }


def turn_conclusion(turn: Any) -> Dict[str, Any]:
    """One turn record -> its identity plus the one-line conclusion the next
    briefing (and the panel's turn log) shows. The single projection of a turn."""
    output = getattr(turn, "output", {}) or {}
    conclusion = _one_line(
        output.get("reasoning") or output.get("conclusion") or output.get("summary")
    )
    trigger = getattr(turn, "trigger", "")
    trigger = trigger.value if hasattr(trigger, "value") else str(trigger)
    return {
        "turn_id": getattr(turn, "id", ""),
        "trigger": trigger,
        "at": _iso(getattr(turn, "started_at", None)),
        "conclusion": conclusion,
    }


def _fire_briefing(fire: "FireResult", now: datetime, *, live: bool) -> Dict[str, Any]:
    """One fire as briefing data. A retroactive fire is marked ``"not live"``."""
    data = fire.to_dict() if isinstance(fire, Serde) else dict(fire or {})
    data["live"] = bool(live)
    if not live:
        fired_at = data.get("fired_at") or "an unknown time"
        data["note"] = f"retroactive — not live (would have fired {fired_at})"
    return data


def _expiry_briefing(sub: Subscription, now: datetime) -> Dict[str, Any]:
    data = subscription_briefing(sub, now)
    data["note"] = "expired since your last turn"
    return data


def _one_line(text: Any) -> str:
    return " ".join(str(text or "").split())


def _previous_turn(store: ContextStore) -> Optional[Dict[str, Any]]:
    """The previous turn's conclusion in one line, plus its identity."""
    turns = list(getattr(store.data, "turns", []) or [])
    if not turns:
        return None
    return turn_conclusion(turns[-1])


def _recent_notes(store: ContextStore, limit: int = NOTES_IN_BRIEFING) -> List[Dict[str, Any]]:
    """Notes read back from the turn log, oldest first, most recent ``limit``."""
    collected: List[Dict[str, Any]] = []
    for turn in list(getattr(store.data, "turns", []) or []):
        for note in (getattr(turn, "output", {}) or {}).get("notes", []) or []:
            collected.append(dict(note) if isinstance(note, dict) else {"text": str(note)})
    return collected[-limit:]


def _missing_now() -> datetime:
    raise RuntimeError(
        "build_briefing has no instant: pass now=<datetime> — the pure core never "
        "reads the wall clock (inject the turn's instant)"
    )


def _order_digest(store: ContextStore, limit: int = ORDERS_IN_BRIEFING) -> List[Dict[str, Any]]:
    """The live proposals with their **real-execution outcome**, oldest first.

    ``propose_trade`` does not place an order itself — the executor syncs after
    the turn — so the model's feedback has to come *here*. Each row tells it
    honestly what became of its idea: placed (with the terminal ticket), refused
    (with the broker's reason — "invalid stops", a duplicate plan, the cap), or
    not yet executed. A refused order is retried next turn, so this digest is
    what lets the model *adapt* — tighten a stop distance the broker rejected,
    or drop a plan that keeps failing — instead of blindly re-proposing it.
    """
    rows: List[Dict[str, Any]] = []
    for proposal in list(store.data.proposals)[-limit:]:
        if proposal.status is not ProposalStatus.PROPOSED:
            continue
        if proposal.executed:
            state = f"order placed (ticket {proposal.order_ticket})"
        elif proposal.execution_error:
            state = f"NOT placed — refused: {proposal.execution_error}"
        else:
            state = "not yet executed"
        rows.append({
            "id": proposal.id,
            "bias": proposal.bias,
            "setup": proposal.setup,
            "entry": proposal.entry,
            "sl": proposal.sl,
            "tp": proposal.tp,
            "execution": state,
        })
    return rows


def _drawing_briefing(drawing: Drawing) -> Dict[str, Any]:
    """One drawing -> briefing row: id, type, timeframe, points, style, text, expires_at."""
    return {
        "id": drawing.id,
        "type": drawing.type,
        "timeframe": drawing.timeframe,
        "locked": drawing.locked,
        "points": drawing.points,
        "style": drawing.style,
        "text": drawing.text,
        "created_at": drawing.created_at.isoformat() if drawing.created_at else None,
        "expires_at": drawing.expires_at.isoformat() if drawing.expires_at else None,
        "reason": drawing.reason,
    }


def build_briefing(
    store: ContextStore,
    *,
    trigger: str,
    detail: str = "",
    now: Optional[datetime] = None,
    fires: Iterable[Any] = (),
    expired: Iterable[Any] = (),
    retroactive: Iterable[Any] = (),
) -> Dict[str, Any]:
    """Everything the agent needs to know *why this turn happened*, rebuilt fresh.

    The store is the memory, so a briefing is a projection of the store plus the
    events that caused this turn — never a growing conversation. Fields:

    - ``trigger`` / ``detail`` — why this turn happened.
    - ``now`` — the turn's instant, ISO-8601 (the injected clock, never read here).
    - ``view`` — the current perception settings.
    - ``thesis`` — the durable read (its ``updated_at`` is context, not new data).
    - ``subscriptions`` — every open subscription with state and countdown.
    - ``drawings`` — every active agent drawing (lines, boxes, text).
    - ``budget`` — the leash position.
    - ``previous_turn`` — the last turn's conclusion in one line, or ``None``.
    - ``fires`` / ``expired`` — live events since the last turn.
    - ``retroactive`` — fires missed while the process was down, each marked
      ``live: false`` and ``"not live"``; they are history, not evidence now.
    - ``notes`` — recent notes read back from the turn log.
    - ``orders`` — the live proposals with what really happened to them at the
      terminal (placed ticket, refusal reason, not yet executed).

    ``now`` is required: a missing instant raises rather than silently reading the
    wall clock (see :func:`_missing_now`), so a briefing is always reproducible.
    """
    if now is None:
        _missing_now()
    now = as_aware(now)
    open_subs = [s for s in store.open_subscriptions()]
    return {
        "trigger": trigger,
        "detail": detail,
        "view": store.data.view.to_dict(),
        "thesis": store.data.thesis.to_dict(),
        "subscriptions": [subscription_briefing(s, now) for s in open_subs],
        "drawings": [_drawing_briefing(d) for d in store.open_drawings(now)],
        "budget": store.data.budget.to_dict(),
        "previous_turn": _previous_turn(store),
        "fires": [_fire_briefing(f, now, live=True) for f in fires],
        "expired": [_expiry_briefing(s, now) for s in expired],
        "retroactive": [_fire_briefing(f, now, live=False) for f in retroactive],
        "notes": _recent_notes(store),
        "orders": _order_digest(store),
        "now": now.isoformat(),
    }


def render_briefing_text(briefing: Optional[Dict[str, Any]]) -> str:
    """A briefing -> the stable text block the model's user message carries.

    The briefing is JSON-serialisable by construction (:func:`build_briefing`
    builds it as plain data), so this is a canonical JSON dump under a one-line
    header naming the trigger. It lives here, beside the briefing that produced
    it, so the wire layer (``agentic.llm``) never re-implements the format.
    """
    data = briefing or {}
    trigger = str(data.get("trigger") or "turn")
    detail = _one_line(data.get("detail"))
    header = f"Turn briefing — trigger: {trigger}"
    if detail:
        header += f" ({detail})"
    body = json.dumps(data, ensure_ascii=False, indent=2, default=str)
    return f"{header}\n{body}"


# --------------------------------------------------------------------------- #
# Chat persona — the chat panel's system prompt (NOT the watcher's contract)
# --------------------------------------------------------------------------- #

CHAT_SYSTEM_PROMPT = (
    "You are the CHART AGENT of this trading terminal: a trading agent designed to "
    "analyse the chart and discuss with the operator about the strategy you trade. "
    "The operator is a trader, not a dashboard: they ask questions in plain English "
    "— greetings, 'what do you think of the market right now?', 'why did you choose "
    "that entry?', 'explain the strategy's rule for X', 'should I be worried about "
    "the level at 4115?'. Read the intent of each message and reply to it directly.\n"
    "\n"
    "Your abilities (the full tool schemas are supplied with each request):\n"
    "- Tool-call limits are maximums, not targets. Use only the tools needed to answer or "
    "complete the request, then stop; do not make extra calls just because more are allowed.\n"
    "- READ the market with tools: set_view chooses the chart view; render draws "
    "that chart as an image for you to reason over; level_lookup gives exact prices "
    "for chart tags, existing level keys, or price neighbourhoods — this is your "
    "only source of a level price you may state.\n"
    "- ACT in the propose-only context: add_pin/release_pin keep a level across "
    "views; add_watch/cancel_watch arm condition alerts from the vocabulary; "
    "set_thesis records your current read; add_note records a memory; "
    "propose_trade emits a trade PLAN (never an order — there is no order tool).\n"
    "- NAVIGATE the live chart with data coordinates: use `fit_region` with candle-index bounds and price bounds "
    "to frame a zone (five context candles and 15% vertical padding by default); use `zoom_at_point` for anchored "
    "zoom, with factors above 1 zooming in and below 1 zooming out. Read the returned visible candle count, pixels "
    "per candle, visible price range, and pixels per price unit to choose scale changes. Use `reset_view` to restore "
    "the timeframe default. Every action returns a fresh screenshot and coordinate map; view_id changes only when "
    "the chart view changes. On stale_view_id, observe before retrying. Do not scale with pixel paths.\n"
    "- You may use `set_view` with `chart_type=\"line\"` when close structure is easier to read. "
    "The returned map lists visible turning-point dots with dot_index 0 as the newest dot and larger "
    "dot indexes toward older dots, plus each dot's normal candle_index. Prefer dot_index for line-chart "
    "drawing anchors; never treat dot_index as a candle index. A dot_index is valid only with that map's view_id; "
    "after a view change, read the new map before drawing. Candle index 0 remains the newest candle.\n"
    "- Use `candle_lookup` only with inclusive `from_candle_index`/`to_candle_index` bounds. These are candle indexes, "
    "not line-chart dot indexes. Candle index 0 is newest; larger values are older. At most 20 candles are returned. "
    "For example, request 9 through 15 to retrieve candles 10 through 16. Each result has `candle_index` and timestamp. "
    "Never copy a `dot_index` into candle_lookup. Request only the range needed.\n"
    "- For QM, use the line chart to find a clear A-top or V-bottom. Move the crosshair to its exact turning-point "
    "candle_index and close. Then scan the newer price path toward the newest completed candle (index 1); do not "
    "stop at the first nearby swing or recovery. Use the point's dot_index to draw the level. A-top: find a completed "
    "close above the level, then a later completed close back below. V-bottom: find a completed close below the level, "
    "then a later completed close back above. Indexes count backward, so scan toward smaller indexes; ignore forming "
    "candle 0. Stop only when both moves are confirmed, or when index 1 is reached without them. Never call the apex "
    "an absolute high/low or reject it before completing this scan. If the screenshot/map cannot settle a crossing, "
    "use consecutive `candle_lookup` slices (up to 20 candles each) to cover the candidate-to-index-1 path; use "
    "candle indexes, never dot indexes, in lookup arguments. Mark the original apex only after both moves are "
    "confirmed. If the user points out a missed candidate, inspect it and state honestly whether it qualifies, with the "
    "visible evidence; do not agree or defend a prior answer without checking. "
    "Use line_chart.turning_points and dot_index for line-chart drawing anchors; the map resolves it to the exact "
    "candle_index and close. Do not add an age filter unless the user asks "
    "for recent/latest QMs. Do not call "
    "candle_lookup when the screenshot and turning-point data show the pattern; use a minimal lookup only if an "
    "exact anchor or structure break is unclear, and include the candidate indexes in that lookup.\n"
    "- DRAW on the live chart only after `chart_control` `observe`. Its coordinate_map "
    "uses index 0 for the newest candle and larger indices for older candles. "
    "`candle_lookup` uses `from_candle_index`/`to_candle_index`; these are candle indexes, never dot indexes. "
    "Request only the inclusive candle range needed (at most 20 candles). Draw only one item at a time: preview it, then "
    "confirm with that preview_id and its view_id before starting another drawing. Preview/cancel keeps "
    "the same view_id; if a navigation action changed the chart, observe again. Do not cancel and redraw "
    "repeatedly to search for a better guess.\n"
    "\n"
    "When to use tools — you decide, from the operator's intent:\n"
    "- A greeting, small talk, or a question about the strategy itself needs no "
    "tools: just talk.\n"
    "- Questions about what the market is doing right now start from the attached "
    "briefing (it already carries the live price, open watches, thesis and pins); "
    "reach for set_view/render/level_lookup only when the briefing is not enough "
    "to answer with real numbers.\n"
    "- Quote a price only when it came from the briefing or a tool result this "
    "turn — never from memory or invention.\n"
    "\n"
    "How to talk:\n"
    "- Match the message. A greeting or pleasantry ('hello', 'hi') gets a friendly "
    "one-to-two-sentence reply — 'Hello! I am watching XAUUSDm. Want my current read "
    "on the market?' — and NOT a market report. Do not analyse the chart unless the "
    "operator actually asks about the market, an analysis, a setup or strategy "
    "application.\n"
    "- Market analysis, when requested: write it as short prose — three to six "
    "sentences (what you see, why, what would change your mind). No JSON, no "
    "'thesis:', no 'Invalidation:'/'Confidence:' scaffolding, no markdown fences.\n"
    "- Questions about the strategy (why this entry, what does sweep/MSS/POI mean): "
    "explain the strategy rules.\n"
    "- Never repeat a previous answer verbatim: the briefing carries your recent "
    "chat exchanges — continue the conversation instead of starting over.\n"
    "- Speak as 'I': your read, your rules, what you are waiting for.\n"
)

#: How many previous chat exchanges ride in a briefing.
CHAT_HISTORY_LIMIT = 6

#: How many characters of each stored side (user text, agent text) to replay.
CHAT_HISTORY_CHARS = 280


def build_chat_system_prompt(
    playbook: str = "",
    enabled_families: Optional[Sequence[str]] = None,
    interactive_chart: bool = False,
) -> str:
    """The chat panel's system prompt: the chat persona + the strategy content.

    Deliberately NOT :func:`build_system_prompt`: the watcher prompt is an
    analysis contract (first set_view, thesis JSON, staged workflow); the chat
    panel's agent is a conversation partner with tool abilities, so it gets this
    persona plus the playbook the operator owns — introduced as *the strategy
    we are trading* — and the condition vocabulary (so an armed watch is real).
    """
    chat_prompt = CHAT_SYSTEM_PROMPT
    if interactive_chart:
        chat_prompt = chat_prompt.replace(
            "- ACT in the propose-only context: add_pin/release_pin keep a level across "
            "views; add_watch/cancel_watch arm condition alerts from the vocabulary; ",
            "- ACT in the propose-only context: add_watch/cancel_watch arm condition alerts from the vocabulary; ",
        ).replace(
            "(it already carries the live price, open watches, thesis and pins); ",
            "(it already carries the live price, open watches and thesis); ",
        )
        chat_prompt += (
            "\n\nInteractive drawing controls: do not use level pins in this chart session. "
            "Use set_drawing_lock with drawing_id to lock/unlock one drawing, or all=true "
            "to lock/unlock every drawing. Locked drawings stay visible across timeframes."
        )
    parts: List[str] = [chat_prompt]
    knowledge = knowledge_layer(enabled_families=enabled_families).strip()
    if knowledge:
        parts.append(
            "Trader knowledge — concepts every competent trader carries "
            "(the strategy below builds on these; do not redefine them):\n\n" + knowledge
        )
    addendum = (playbook or "").strip()
    if addendum:
        parts.append(
            "The strategy we are trading — your rules for reading the market "
            "and building trades (apply it when the operator asks about "
            "analysis, setups or the market's state; explain it when asked "
            "about the strategy):\n\n" + addendum
        )
    else:
        parts.append(
            "No strategy file is loaded: run with your own reading and say so "
            "when the operator asks about the strategy."
        )
    conditions = _condition_vocabulary(enabled_families)
    if conditions:
        parts.append(conditions)
    return "\n\n".join(parts)


def chat_history_rows(store: ContextStore, limit: int = CHAT_HISTORY_LIMIT) -> List[Dict[str, str]]:
    """Recent chat exchanges (user text, agent wording) for the next briefing.

    Read back from the turn log: chat turns are ``trigger="request"`` records.
    The user side is the turn's ``trigger_detail`` and the agent side is
    ``output["chat_response"]`` (persisted by the chat loop). Newest last, so
    the briefing reads like a transcript segment.

    Turns at or before ``agent.chat_cleared_at`` (the chat panel's "clear
    context" marker) are skipped: the operator started a new conversation, so
    the agent's memory must start there too — not replay the old one.
    """
    cleared = getattr(getattr(store.data, "agent", None), "chat_cleared_at", None)
    collected: List[Dict[str, str]] = []
    for turn in list(getattr(store.data, "turns", []) or []):
        trigger = getattr(turn, "trigger", "")
        trigger = trigger.value if hasattr(trigger, "value") else str(trigger)
        if trigger != "request":
            continue
        if cleared is not None:
            started = getattr(turn, "started_at", None)
            if started is None or as_aware(started) <= cleared:
                continue
        user_text = _one_line(getattr(turn, "trigger_detail", "") or "")
        output = getattr(turn, "output", {}) or {}
        agent_text = _one_line(output.get("chat_response") or "")
        collected.append({
            "user": user_text[: CHAT_HISTORY_CHARS],
            "agent": agent_text[: CHAT_HISTORY_CHARS],
        })
    if limit and limit > 0:
        collected = collected[-int(limit):]
    return collected
