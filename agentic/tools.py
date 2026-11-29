"""agentic/tools.py — the agent's tool surface (spec phase 4).

Spec: docs/specs/2026-10-17-agentic-chart-agent-design.md, "Tool surface" and
"Perception contract: render + manifest + lookup".

The vocabulary the model acts through: twelve tools and **no order tool**. There
is deliberately nothing here that executes anything — ``propose_trade`` emits a
plan (``mode=propose``), full stop.

The one rule that shapes this module
------------------------------------
``ToolRegistry.execute`` **never raises**. A rejected mutation is reported to the
model as ``ToolResult(ok=False, error=...)`` carrying the store's own reason
(``StoreError``/``CapExceeded``/``ConditionError`` message included). The spec is
explicit: "when a cap is hit … the tool result tells the agent exactly why — so it
can release something deliberately instead of silently losing context." A model
that cannot see *why* it was refused cannot fix its own request.

What counts as a render
-----------------------
A render is one execution of the renderer that writes a PNG and produces a
manifest. The turn's **initial perception render counts as render #1**;
``MAX_RENDERS_PER_TURN`` bounds the total for the turn. The :class:`ToolRegistry`
owns that budget: :meth:`ToolRegistry.initial_render` seeds it, each successful
``render`` tool call spends one, and a further call is refused with
``render_cap`` rather than silently dropped. This is why the count lives here and
not in the loop — there is exactly one home for the cap. The cap is injectable
(``ToolRegistry(max_renders=…)``) so a non-pure layer can retune it live from
``config.settings`` without this module importing ``config``; the constant is
the default.

Notes
-----
``add_note`` appends to a **turn-scoped** note buffer. The store has no field for
notes (its root is exactly eleven fields, pinned by ``test_store.ROOT_FIELDS``),
so notes are persisted inside the turn record's ``output["notes"]`` — the turn log
is part of the store, which makes notes durable and lets a later briefing read
them back. Documented deviation, deliberate: a note is memory, and the turn log
*is* the memory document.
"""
from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from agentic._dialect import coerce_proposal
from agentic._time import as_aware, seconds_remaining
from agentic.conditions import ALL_CONDITIONS, ConditionError
from agentic.feed import (
    KNOWN_FAMILIES,
    Feed,
    FeedSnapshot,
    InsufficientHistory,
    LevelRecord,
)
from agentic.lookup import level_lookup
from agentic.models import Drawing, Layout, Serde, Subscription, SubscriptionKind
from agentic.prompts import subscription_summary
from agentic.renderer import Pane, RenderResult, Renderer
from agentic.store import (
    MAX_BARS,
    MAX_OFFSET,
    MAX_RENDERS_PER_TURN,
    MIN_BARS,
    ContextStore,
    StoreError,
)

# --------------------------------------------------------------------------- #
# The surface
# --------------------------------------------------------------------------- #

TOOL_NAMES: Tuple[str, ...] = (
    "set_view",
    "render",
    "level_lookup",
    "candle_lookup",
    "add_pin",
    "release_pin",
    "add_watch",
    "cancel_watch",
    "list_subscriptions",
    "set_thesis",
    "add_note",
    "propose_trade",
    "chart_control",
    "draw_line",
    "draw_box",
    "remove_drawing",
    "set_drawing_lock",
    "clear_drawings",
)

MAX_FAMILIES_PER_IMAGE = 3

TOOL_DESCRIPTIONS: Dict[str, str] = {
    "set_view": "Change chart symbol, timeframe, chart type, candle count, historical offset, "
                "and supported display settings. Unknown dials are refused.",
    "render": "Re-render the store's view + pins after a change; returns image_path, "
              "render_id and manifest.",
    "level_lookup": "Find exact facts for a chart tag, existing level_key, or price neighbourhood. "
                    "This is the only source of a level price you may state.",
    "candle_lookup": "Return exact OHLC for an inclusive candle_index range. This always indexes candles, never "
                     "line-chart dots: use from_candle_index/to_candle_index, where 0 is the newest candle and larger "
                     "indexes are older. Request at most 20 candles. Dot indexes are only for visible line-chart drawing anchors.",
    "add_pin": "Hold an existing level across timeframes by its level_key.",
    "release_pin": "Release a pin by subscription_id or level_key.",
    "add_watch": "Defer observation to a time window: arm an available condition with an expiry.",
    "cancel_watch": "Cancel a watch by subscription_id.",
    "list_subscriptions": "Every open pin and watch with its state and time remaining.",
    "set_thesis": "Write the durable read: bias, storyline, levels_of_interest, "
                  "invalidation, confidence.",
    "add_note": "Append a note to this turn's durable note buffer.",
    "propose_trade": "Emit a plan (propose-only). Fields mirror AIProposal.",
    "chart_control": "Control the live agent chart. Call `observe` first and read its coordinate_map. "
                     "Use `move_to` with a zero-based candle index and exact price to position the crosshair. "
                     "Use `zoom_at_point` with index, price, x_factor, and y_factor to zoom around a data point; "
                     "factors above 1 zoom in and below 1 zoom out. Use `fit_region` with inclusive candle-index "
                     "and price bounds plus context/padding to frame an area, or `reset_view` to restore the "
                     "timeframe default. Each action returns a fresh screenshot and coordinate_map. The view_id "
                     "stays the same for cursor and drawing actions; it changes after zoom, fit, reset, or set_view. "
                     "On a stale_view_id error, call observe and use its returned map before retrying. "
                     "Do not use pixel paths to scale axes.",
    "draw_line": "Draw a thin black line (diagonal trendline or horizontal level) on the chart. "
                 "Give timeframe + two points {time, price}; style {color, width, dash, alpha, fontSize}; "
                 "optional text label and reason. Coordinates are exact data coordinates — "
                 "use level_lookup for prices and candle_lookup for timestamps.",
    "draw_box": "Draw a thin black outlined zone box with faint fill (two opposite corners "
                "{time, price} each). Optional text is shown on the box; style {color, width, dash, alpha, fontSize}; "
                "optional reason.",
    "remove_drawing": "Remove a drawing by drawing_id.",
    "set_drawing_lock": "Lock or unlock one drawing by drawing_id, or all drawings by setting all=true. A locked drawing remains visible on every timeframe; it does not change its geometry.",
    "clear_drawings": "Remove all agent drawings for the symbol.",
}

#: The default JSON-Schema object for a tool whose arguments are free-form. Shared
#: with the wire layer (:mod:`agentic.llm`) so the "no parameters" shape is defined
#: exactly once.
DEFAULT_TOOL_PARAMETERS: Dict[str, Any] = {"type": "object", "properties": {}}

#: name -> JSON-Schema object describing the tool's arguments.
TOOL_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "chart_control": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["observe", "move", "move_to", "zoom_at_point", "fit_region", "reset_view"]},
            "view_id": {"type": "string", "description": "Current chart view ID; omit for observe. Changes only when timeframe, data window, or scale changes."},
            "index": {
                "type": "integer", "minimum": 0,
                "description": "Candle index from the current coordinate_map: 0 is newest/rightmost; older candles increase toward the left.",
            },
            "price": {"type": "number", "description": "Exact price for move_to or zoom_at_point."},
            "x_factor": {"type": "number", "minimum": 0.2, "maximum": 5, "description": "For zoom_at_point: horizontal zoom factor; >1 zooms in, <1 zooms out."},
            "y_factor": {"type": "number", "minimum": 0.2, "maximum": 5, "description": "For zoom_at_point: vertical zoom factor; >1 zooms in, <1 zooms out."},
            "index_start": {"type": "integer", "minimum": 0, "description": "For fit_region: one inclusive candle-index boundary."},
            "index_end": {"type": "integer", "minimum": 0, "description": "For fit_region: the other inclusive candle-index boundary."},
            "price_min": {"type": "number", "description": "For fit_region: lower price bound."},
            "price_max": {"type": "number", "description": "For fit_region: upper price bound."},
            "context_bars": {"type": "integer", "minimum": 0, "maximum": 100, "description": "For fit_region: loaded candles to show beyond each index boundary (default 5)."},
            "padding_percent": {"type": "number", "minimum": 0, "maximum": 50, "description": "For fit_region: vertical price padding on each side (default 15)."},
            "path": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
                    "required": ["x", "y"],
                    "additionalProperties": False,
                },
                "minItems": 1,
                "maxItems": 24,
                "description": "Fixed-frame pixel coordinates for move only. Scaling actions use candle indices and prices.",
            },
        },
        "required": ["action"],
        "additionalProperties": False,
    },
    "set_view": {
        "type": "object",
        "properties": {
            "symbol": {"type": "string"},
            "timeframe": {"type": "string", "description": "e.g. M15, H2, D1"},
            "chart_type": {
                "type": "string", "enum": ["candles", "line"],
                "description": "Choose candles or a close-price line. Line mode marks confirmed close turning points; the returned line_chart map gives each visible dot a dot_index, candle_index, exact close/price, time, and turn_type.",
            },
            "families": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": [
                        "crt", "ts", "bos", "fvg", "ifvg", "ob",
                        "liquidity", "sr", "qm", "idm", "trendline",
                        "ocl", "apex",
                    ],
                },
                "description": "Show at most 3 distinct indicator families per image. If you need more, call set_view with the next focused group and render it sequentially. [] means a plain price chart in the selected chart_type.",
            },
            "status_filter": {
                "type": "string",
                "enum": ["default", "all", "live"],
                "description": "'all' (the default; includes dead history), 'live' "
                               "(strictly fresh/unmitigated/unbroken everywhere), "
                               "'default' (hide dead TS/CRT/QM only)",
            },
            "bars": {"type": "integer", "minimum": MIN_BARS, "maximum": MAX_BARS},
            "offset": {"type": "integer", "minimum": 0, "maximum": MAX_OFFSET},
            "show_tags": {"type": "boolean"},
            "annotations": {"type": "array", "items": {"type": "object"}},
        },
        "additionalProperties": False,
    },
    "render": {"type": "object", "properties": {}, "additionalProperties": False},
    "level_lookup": {
        "type": "object",
        "properties": {
            "tag": {"type": "string", "description": "a tag from the last manifest"},
            "level_key": {"type": "string"},
            "family": {"type": "string"},
            "timeframe": {"type": "string"},
            "near_price": {"type": "number"},
            "radius": {"type": "number"},
        },
        "additionalProperties": False,
    },
    "candle_lookup": {
        "type": "object",
        "properties": {
            "timeframe": {"type": "string", "description": "e.g. M15, H4, D1"},
            "from_candle_index": {"type": "integer", "minimum": 0,
                            "description": "Inclusive start candle_index (0 = newest candle). Never use dot_index here."},
            "to_candle_index": {"type": "integer", "minimum": 0,
                          "description": "Inclusive end candle_index; larger values are older candles. Select at most 20 candles total."},
        },
        "required": ["timeframe", "from_candle_index", "to_candle_index"],
        "additionalProperties": False,
    },
    "add_pin": {
        "type": "object",
        "properties": {
            "level_key": {"type": "string"},
            "family": {"type": "string"},
            "price": {"type": "number"},
            "timeframe": {"type": "string"},
            "direction": {"type": "string"},
            "tolerance": {"type": "number"},
            "ttl_hours": {"type": "number"},
            "reason": {"type": "string"},
            "note": {"type": "string"},
        },
        "additionalProperties": False,
    },
    "release_pin": {
        "type": "object",
        "properties": {
            "subscription_id": {"type": "string"},
            "level_key": {"type": "string"},
        },
        "additionalProperties": False,
    },
    "add_watch": {
        "type": "object",
        "properties": {
            "condition": {"type": "string", "enum": list(ALL_CONDITIONS)},
            "params": {"type": "object"},
            "ttl_hours": {"type": "number"},
            "one_shot": {"type": "boolean"},
            "wake_on_expiry": {"type": "boolean"},
            "reason": {"type": "string"},
        },
        "required": ["condition"],
        "additionalProperties": False,
    },
    "cancel_watch": {
        "type": "object",
        "properties": {"subscription_id": {"type": "string"}},
        "required": ["subscription_id"],
        "additionalProperties": False,
    },
    "list_subscriptions": {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    },
    "set_thesis": {
        "type": "object",
        "properties": {
            "bias": {"type": "string", "enum": ["bullish", "bearish", "neutral", "none"]},
            "storyline": {"type": "string"},
            "levels_of_interest": {"type": "array", "items": {"type": "string"}},
            "invalidation": {"type": "string"},
            "confidence": {"type": "number"},
        },
        "additionalProperties": False,
    },
    "add_note": {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
        "additionalProperties": False,
    },
    "propose_trade": {
        "type": "object",
        "properties": {
            "bias": {"type": "string", "enum": ["bullish", "bearish", "neutral", "none"]},
            "setup": {"type": "string"},
            "entry": {"type": "number"},
            "sl": {"type": "number"},
            "tp": {"type": "number"},
            "invalidation": {"type": "string"},
            "confidence": {"type": "number"},
            "reason": {"type": "string"},
            "provenance": {"type": "array", "items": {"type": "string"}},
        },
        "additionalProperties": False,
    },
    "draw_line": {
        "type": "object",
        "properties": {
            "timeframe": {"type": "string", "description": "e.g. M15, H2, D1"},
            "points": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "time": {"type": "number", "description": "Unix timestamp"},
                        "price": {"type": "number"},
                    },
                    "required": ["time", "price"],
                },
                "minItems": 2,
                "maxItems": 2,
            },
            "style": {
                "type": "object",
                "properties": {
                    "color": {"type": "string"},
                    "width": {"type": "number"},
                    "dash": {"type": "boolean"},
                    "alpha": {"type": "number", "minimum": 0, "maximum": 1},
                    "fontSize": {"type": "number", "minimum": 1},
                },
            },
            "text": {"type": "string"},
            "reason": {"type": "string"},
            "ttl_hours": {"type": "number"},
        },
        "required": ["timeframe", "points"],
        "additionalProperties": False,
    },
    "draw_box": {
        "type": "object",
        "properties": {
            "timeframe": {"type": "string", "description": "e.g. M15, H2, D1"},
            "points": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "time": {"type": "number", "description": "Unix timestamp"},
                        "price": {"type": "number"},
                    },
                    "required": ["time", "price"],
                },
                "minItems": 2,
                "maxItems": 2,
            },
            "style": {
                "type": "object",
                "properties": {
                    "color": {"type": "string"},
                    "width": {"type": "number"},
                    "dash": {"type": "boolean"},
                    "alpha": {"type": "number", "minimum": 0, "maximum": 1},
                    "fontSize": {"type": "number", "minimum": 1},
                },
            },
            "text": {"type": "string"},
            "reason": {"type": "string"},
            "ttl_hours": {"type": "number"},
        },
        "required": ["timeframe", "points"],
        "additionalProperties": False,
    },
    "remove_drawing": {
        "type": "object",
        "properties": {"drawing_id": {"type": "string"}},
        "required": ["drawing_id"],
        "additionalProperties": False,
    },
    "set_drawing_lock": {
        "type": "object",
        "properties": {
            "drawing_id": {"type": "string", "description": "Lock/unlock this specific drawing."},
            "all": {"type": "boolean", "description": "Apply to every active drawing. Use true with locked; omit drawing_id."},
            "locked": {"type": "boolean", "description": "true locks across timeframes; false restores timeframe-only visibility."},
        },
        "required": ["locked"],
        "additionalProperties": False,
    },
    "clear_drawings": {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    },
}

#: The pin query keys a flat ``add_pin`` call may carry.
_PIN_QUERY_KEYS = ("level_key", "family", "price", "timeframe", "direction", "tolerance")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# Records
# --------------------------------------------------------------------------- #

@dataclass
class ToolCall(Serde):
    """One tool invocation requested by the model."""

    name: str = ""
    arguments: Dict[str, Any] = field(default_factory=dict)
    call_id: str = ""


@dataclass
class ToolResult(Serde):
    """The outcome of one tool call. ``ok=False`` always carries an ``error``.

    ``error`` is either the store's own machine-readable ``reason`` (a rejected
    mutation) or an ``internal_error: <Type>: <msg>`` label for a genuine bug, so
    the model can tell "I asked badly" from "the server broke".
    """

    call_id: str = ""
    name: str = ""
    ok: bool = True
    result: Any = None
    error: str = ""


# --------------------------------------------------------------------------- #
# Rendering the store's view + pins
# --------------------------------------------------------------------------- #

def _resolve_pin(snapshot: FeedSnapshot, sub: Subscription) -> Optional[LevelRecord]:
    """Re-resolve a pin's identity against fresh feed output.

    A pin stores a *level identity query*, not a snapshot, so it is resolved
    here: by ``level_key`` first, then by ``family`` (+ ``price``/``tolerance``).
    A level that is no longer produced resolves to ``None`` (nothing to draw) —
    the pin itself still exists and the watchdog owns its ``level_alive`` status.
    """
    params = sub.params or {}
    key = params.get("level_key") or sub.level_key
    if key:
        level = snapshot.by_key(str(key))
        if level is not None:
            return level

    family = params.get("family")
    price = params.get("price")
    if family is None or price is None:
        return None
    candidates = [
        level
        for level in snapshot.family(str(family))
        if params.get("timeframe") is None or level.timeframe == str(params["timeframe"])
    ]
    tolerance = params.get("tolerance")
    if tolerance is not None:
        candidates = [
            level for level in candidates if abs(level.price - float(price)) <= float(tolerance)
        ]
    if not candidates:
        return None
    return min(candidates, key=lambda level: abs(level.price - float(price)))


def _cache_key(timeframe: str, bars: int, offset: int, status_filter: str = "all") -> Tuple[str, int, int, str]:
    """The per-turn snapshot cache key.

    Keyed by ``(timeframe, bars, offset, status_filter)`` so a changed dial — a
    new timeframe, a different lookback, a shifted window, or a fresh-vs-all
    toggle — can never serve a stale snapshot.
    """
    return (str(timeframe), int(bars), int(offset), str(status_filter or "all").lower())


def resolve_pins(
    store: ContextStore,
    feed: Feed,
    snapshot: FeedSnapshot,
    *,
    cache: Optional[Dict[Tuple[str, int, int, str], FeedSnapshot]] = None,
    allowed_families: Optional[Sequence[str]] = None,
) -> List[LevelRecord]:
    """Every open pin resolved to a :class:`LevelRecord` for the render.

    A pin from another timeframe is fetched from the feed (once per timeframe at
    the view's ``bars``/``offset``, via ``cache``) and passed to the renderer as a
    pin, which is what makes the 2H level survive the drop to M15.

    Pin identity is resolved against the *view snapshot* first (the normal,
    single-fetch path); when the view's ``status_filter`` filtered a pinned
    level out — a pin may deliberately name a now-dead level — one ``"all"``
    snapshot is fetched and retried. Pins are exempt from the status filter the
    way they are exempt from the renderer's ray budget. ``allowed_families``
    (the operator's indicator knob) restricts the families the fetch asks for.
    """
    view = store.data.view
    symbol = view.symbol or store.data.symbol
    families = list(view.families)
    if allowed_families is not None:
        allowed = {str(f) for f in allowed_families}
        families = [f for f in families if str(f) in allowed]
    bars_count = int(view.bars)
    offset = int(view.offset or 0)
    dial = str(getattr(view, "status_filter", "all") or "all").lower()
    cache = cache if cache is not None else {}

    def _fetch(timeframe: str, status_filter: str) -> FeedSnapshot:
        key = _cache_key(timeframe, bars_count, offset, status_filter)
        if key not in cache:
            cache[key] = feed.snapshot(
                symbol,
                timeframe,
                families=families,
                bars=bars_count,
                offset=offset,
                status_filter=status_filter,
            )
        return cache[key]

    resolved: List[LevelRecord] = []
    for sub in store.open_subscriptions(SubscriptionKind.PIN):
        timeframe = str((sub.params or {}).get("timeframe") or view.timeframe)
        source = snapshot if timeframe == str(view.timeframe) else None
        if source is None:
            source = _fetch(timeframe, dial)
        level = _resolve_pin(source, sub)
        if level is None and dial != "all":
            # A pin may deliberately name a level the filter hides (dead ts/crt
            # under "default", anything dead under "live"); resolve it from the
            # unfiltered snapshot so the pin never silently vanishes.
            level = _resolve_pin(_fetch(timeframe, "all"), sub)
        if level is not None:
            resolved.append(level)
    return resolved


def render_current(
    store: ContextStore,
    feed: Feed,
    renderer: Renderer,
    *,
    cache: Optional[Dict[Tuple[str, int, int], FeedSnapshot]] = None,
    include_pins: bool = True,
    plain: bool = False,
    allowed_families: Optional[Sequence[str]] = None,
) -> RenderResult:
    """Render the store's view + pins to an image and its tag manifest.

    Fetches the snapshot and bars for the view's ``(symbol, timeframe)`` at the
    view's ``bars``/``offset``, resolves every open pin to a :class:`LevelRecord`
    (its ``params['timeframe']`` else the view's timeframe) and passes them as
    ``pins``; the thesis's ``levels_of_interest`` are passed as
    ``thesis_level_keys`` so the manifest can flag them. The view's ``families``
    are requested from the feed so the image shows exactly what was asked for.

    In **split** mode (``layout="split"`` with a two-timeframe ``panes``) a
    ``(snapshot, bars)`` pair is fetched for *each* pane timeframe at the same
    ``bars``/``offset`` and handed to the renderer's pane path; pins are resolved
    onto the pane whose timeframe they name (a pin whose timeframe is not a pane
    is resolved against its own timeframe and attached to the primary pane).

    ``cache`` (the registry's per-turn snapshot store) is **seeded** with the view
    snapshot this render fetched and shared with :func:`resolve_pins`, so one
    render costs one view-snapshot fetch, not two, and a pin in the view's
    timeframe re-uses it rather than re-fetching.
    """
    view = store.data.view
    symbol = view.symbol or store.data.symbol
    # The first perception image must not inherit the persisted dashboard view.
    # Empty the returned snapshots as well as requesting no families: this keeps
    # custom providers from accidentally leaking levels into the plain chart.
    families = [] if plain else list(view.families)[:MAX_FAMILIES_PER_IMAGE]
    if allowed_families is not None:
        # The operator's indicator knob: a persisted view may still name a
        # family that has since been disabled — never fetch or draw it.
        allowed = {str(f) for f in allowed_families}
        families = [f for f in families if str(f) in allowed]
    bars_count = MAX_BARS if plain else int(view.bars)
    offset = int(view.offset or 0)
    status_filter = str(getattr(view, "status_filter", "all") or "all").lower()
    thesis = store.data.thesis.levels_of_interest
    pane_timeframes = [str(tf) for tf in (view.panes or [])]
    if view.layout is Layout.SPLIT and len(pane_timeframes) > 1:
        return _render_split(
            store,
            feed,
            renderer,
            symbol=symbol,
            families=families,
            bars=bars_count,
            offset=offset,
            status_filter=status_filter,
            pane_timeframes=pane_timeframes,
            thesis=thesis,
            cache=cache,
            plain=plain,
        )

    timeframe = view.timeframe
    snapshot = feed.snapshot(
        symbol,
        timeframe,
        families=families,
        bars=bars_count,
        offset=offset,
        status_filter=status_filter,
    )
    if plain:
        snapshot.levels = []
    bars = feed.bars(symbol, timeframe, bars=bars_count, offset=offset)
    if cache is not None:
        cache[_cache_key(timeframe, bars_count, offset, status_filter)] = snapshot
    pins = (
        resolve_pins(
            store, feed, snapshot, cache=cache, allowed_families=allowed_families
        )
        if include_pins
        else []
    )
    return renderer.render(
        snapshot,
        bars,
        pins=pins,
        thesis_level_keys=thesis if include_pins else (),
        offset=offset,
        chart_type="candles" if plain else str(getattr(view.chart_type, "value", view.chart_type)),
    )


def _fetch_snapshot(
    feed: Feed,
    cache: Optional[Dict[Tuple[str, int, int, str], FeedSnapshot]],
    symbol: str,
    timeframe: str,
    families: Optional[List[str]],
    bars: int,
    offset: int,
    status_filter: str = "all",
) -> FeedSnapshot:
    """A snapshot for ``(timeframe, bars, offset, status_filter)``, cached within the turn."""
    key = _cache_key(timeframe, bars, offset, status_filter)
    if cache is not None and key in cache:
        return cache[key]
    snapshot = feed.snapshot(
        symbol, timeframe, families=families, bars=bars, offset=offset, status_filter=status_filter
    )
    if cache is not None:
        cache[key] = snapshot
    return snapshot


def _render_split(
    store: ContextStore,
    feed: Feed,
    renderer: Renderer,
    *,
    symbol: str,
    families: Optional[List[str]],
    bars: int,
    offset: int,
    status_filter: str,
    pane_timeframes: List[str],
    thesis: Any,
    cache: Optional[Dict[Tuple[str, int, int, str], FeedSnapshot]],
    plain: bool = False,
) -> RenderResult:
    """The two-pane perception: one snapshot/bars pair per pane, pins per pane."""
    view = store.data.view
    dial = str(status_filter or "all").lower()
    pane_snapshots = {
        tf: _fetch_snapshot(feed, cache, symbol, tf, families, bars, offset, status_filter=dial)
        for tf in pane_timeframes
    }
    if plain:
        for snapshot in pane_snapshots.values():
            snapshot.levels = []
    pane_bars = {
        tf: feed.bars(symbol, tf, bars=bars, offset=offset) for tf in pane_timeframes
    }
    primary_tf = pane_timeframes[0]
    pins_by_tf: Dict[str, List[LevelRecord]] = {tf: [] for tf in pane_timeframes}
    for sub in (() if plain else store.open_subscriptions(SubscriptionKind.PIN)):
        pin_tf = str((sub.params or {}).get("timeframe") or view.timeframe)
        target = pin_tf if pin_tf in pins_by_tf else primary_tf
        if pin_tf in pane_snapshots:
            level = _resolve_pin(pane_snapshots[pin_tf], sub)
        else:
            level = _resolve_pin(
                _fetch_snapshot(feed, cache, symbol, pin_tf, families, bars, offset, status_filter=dial),
                sub,
            )
        if level is None and dial != "all":
            # A pin may deliberately name a level the filter hides (dead ts/crt
            # under "default", anything dead under "live"); resolve it from the
            # unfiltered snapshot so the pin never silently vanishes.
            level = _resolve_pin(
                _fetch_snapshot(feed, cache, symbol, pin_tf, families, bars, offset, status_filter="all"),
                sub,
            )
        if level is not None:
            pins_by_tf[target].append(level)

    pane_objs = [
        Pane(pane_snapshots[tf], pane_bars[tf], pins_by_tf[tf]) for tf in pane_timeframes
    ]
    primary = pane_objs[0]
    return renderer.render(
        primary.snapshot,
        primary.bars,
        pins=list(pins_by_tf[primary_tf]),
        thesis_level_keys=() if plain else thesis,
        panes=pane_objs,
        layout="split",
        offset=offset,
        chart_type="candles" if plain else str(getattr(store.data.view.chart_type, "value", store.data.view.chart_type)),
    )


# --------------------------------------------------------------------------- #
# The registry
# --------------------------------------------------------------------------- #

class ToolRegistry:
    """Execute the agent's tools against one store, for one turn.

    Created per turn (its note buffer, render count and last manifest are
    turn-scoped). ``now`` is the turn's single instant: every handler stamps from
    it, so a subscription's ``starts_at`` can never post-date the turn's
    ``started_at``. ``clock`` remains for a registry built directly in a test; when
    ``now`` is absent the handlers fall back to it. The registry never reads the
    wall clock for anything the store will persist.
    """

    def __init__(
        self,
        store: ContextStore,
        feed: Feed,
        renderer: Renderer,
        *,
        clock: Optional[Callable[[], datetime]] = None,
        now: Optional[datetime] = None,
        require_context_view: bool = False,
        max_renders: int = MAX_RENDERS_PER_TURN,
        enabled_families: Optional[Sequence[str]] = None,
        enabled_drawing_tools: Optional[Sequence[str]] = None,
        chart_action: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
        chart_view_id: str = "",
        renders_used: int = 0,
        last_result: Optional[RenderResult] = None,
        notes: Optional[Sequence[Dict[str, Any]]] = None,
    ):
        self._store = store
        if store.data.view.layout is Layout.SPLIT or store.data.view.panes:
            store.set_view(layout=Layout.SINGLE, panes=[])
        self._feed = feed
        self._renderer = renderer
        self._chart_action = chart_action
        self._initial_chart_view_id = str(chart_view_id or "")
        self._latest_coordinate_map: Optional[Dict[str, Any]] = None
        self._chart_image_dir = None
        self._latest_image_path = ""
        self._pending_drawing: Optional[Dict[str, Any]] = None
        self._clock = clock or _utcnow
        self._now = now
        self._require_context_view = bool(require_context_view)
        # The render budget is injectable so the live service can retune it per
        # turn from ``config.settings``; the shipped constant is the default and
        # any nonsense degrades to it rather than to "unlimited".
        try:
            cap = int(max_renders)
        except (TypeError, ValueError):
            cap = MAX_RENDERS_PER_TURN
        self._max_renders = cap if cap >= 1 else MAX_RENDERS_PER_TURN
        # The indicator families the operator enabled in the settings tab.
        # ``None`` means every known family (the shipped default); an explicit
        # list restricts the set_view schema, the set_view validation and every
        # snapshot/render fetch to exactly those families. Unknown names are
        # dropped (not an error): the caller's list and the feed's vocabulary
        # must never disagree enough to brick a turn.
        if enabled_families is None:
            self._enabled_families: Optional[Tuple[str, ...]] = None
        else:
            self._enabled_families = tuple(dict.fromkeys(
                str(f) for f in enabled_families if str(f) in KNOWN_FAMILIES
            ))
        # The drawing tools the operator enabled in the settings tab.
        # ``None`` means every drawing tool (the shipped default); an explicit
        # list restricts the tool schema so a disabled tool can never be
        # requested by the model.
        if enabled_drawing_tools is None:
            self._enabled_drawing_tools: Optional[Tuple[str, ...]] = None
        else:
            self._enabled_drawing_tools = tuple(dict.fromkeys(str(t) for t in enabled_drawing_tools))

        self._notes: List[Dict[str, Any]] = [dict(note) for note in (notes or [])]
        try:
            self._renders = max(0, int(renders_used))
        except (TypeError, ValueError):
            self._renders = 0
        self._render_refusals = 0
        self._snapshots: Dict[Tuple[str, int, int, str], FeedSnapshot] = {}
        #: The most recent render (initial or tool), for the loop to show the model.
        self.last_result: Optional[RenderResult] = last_result

    # ------------------------------------------------------------------ api

    def _now_utc(self) -> datetime:
        """The instant this turn stamps — the injected per-turn ``now`` when set.

        Falls back to the injected ``clock`` only for a registry constructed
        directly (a test), so a loop-built registry has exactly one timestamp.
        """
        instant = self._now if self._now is not None else self._clock()
        return as_aware(instant)

    def _active_families(self, families: Sequence[str]) -> List[str]:
        """The requested families kept only where the operator enabled them."""
        if self._enabled_families is None:
            return list(families)
        allowed = set(self._enabled_families)
        return [f for f in families if str(f) in allowed]

    def _ensure_enabled_family_queries(self, families: Sequence[str]) -> None:
        """Refuse family-specific requests outside the settings-tab allowlist."""
        if self._enabled_families is None:
            return
        allowed = set(self._enabled_families)
        if any(str(family) not in allowed for family in families):
            raise StoreError(
                "family_unavailable",
                "That chart query is not available under the current settings.",
            )

    def _schema_with_family_enum(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """The set_view schema with ``families`` restricted to enabled ones.

        The model must never be offered a family it cannot see on a chart:
        the enum it is shown *is* the operator's knob.
        """
        props = dict(params.get("properties") or {})
        families = dict(props.get("families") or {})
        enum = list(self._enabled_families or ())
        families["enum"] = enum
        items = dict(families.get("items") or {})
        items["enum"] = enum
        families["items"] = items
        props["families"] = families
        return {**params, "properties": props}

    def _schema_with_family_selector(
        self, params: Dict[str, Any], property_name: str,
    ) -> Dict[str, Any]:
        """Restrict an optional family selector to the operator-enabled set."""
        import copy
        result = copy.deepcopy(params)
        props = result.setdefault("properties", {})
        selector = dict(props.get(property_name) or {})
        selector["enum"] = list(self._enabled_families or ())
        props[property_name] = selector
        return result

    @staticmethod
    def _schema_without_properties(
        params: Dict[str, Any], property_names: Sequence[str],
    ) -> Dict[str, Any]:
        """Return an independent schema without unavailable controls."""
        import copy
        result = copy.deepcopy(params)
        props = result.setdefault("properties", {})
        for property_name in property_names:
            props.pop(property_name, None)
        return result

    def schemas(self) -> List[Dict[str, Any]]:
        """The tool definitions handed to the model."""
        out: List[Dict[str, Any]] = []
        for name in TOOL_NAMES:
            # Persistent level pins belong to the autonomous analysis workflow,
            # not interactive chart drawing. Keeping them out of live chat avoids
            # the old malformed add_pin calls from contaminating drawing turns.
            if self._chart_action is not None and name in ("add_pin", "release_pin"):
                continue
            if name == "set_drawing_lock" and self._chart_action is None:
                continue
            # A disabled drawing tool is never offered to the model and never
            # dispatchable — the settings tab's knob is authoritative.
            if (
                name in ("draw_line", "draw_box", "remove_drawing", "clear_drawings")
                and self._enabled_drawing_tools is not None
                and name not in self._enabled_drawing_tools
            ):
                continue
            if name == "chart_control" and self._chart_action is None:
                continue
            params = TOOL_SCHEMAS.get(name, DEFAULT_TOOL_PARAMETERS)
            if name in ("draw_line", "draw_box") and self._chart_action is not None:
                params = self._screen_drawing_schema(name)
            description = TOOL_DESCRIPTIONS.get(name, "")
            if self._enabled_families is not None:
                if name == "add_watch":
                    import copy
                    params = copy.deepcopy(params)
                    conditions = params.get("properties", {}).get("condition", {})
                    if self._enabled_families:
                        available = set(self._enabled_families)
                        family_conditions = {
                            "level_forms": set(KNOWN_FAMILIES),
                            "level_touched": set(KNOWN_FAMILIES),
                            "level_swept": set(KNOWN_FAMILIES),
                            "level_broken": set(KNOWN_FAMILIES),
                            "level_filled": {"fvg", "ifvg", "ob"},
                            "bos_forms": {"bos"},
                            "choch_forms": {"bos"},
                            "idm_swept": {"idm"},
                        }
                        general = {
                            "price_crosses", "price_enters_zone", "range_expands",
                            "session_opens", "session_closes", "time_reached",
                        }
                        conditions["enum"] = [
                            condition for condition in conditions.get("enum", [])
                            if condition in general or available.intersection(
                                family_conditions.get(condition, set())
                            )
                        ]
                    else:
                        conditions["enum"] = [
                            condition for condition in conditions.get("enum", [])
                            if condition in {
                                "price_crosses", "price_enters_zone", "range_expands",
                                "session_opens", "session_closes", "time_reached",
                            }
                        ]
                if name == "set_view":
                    if self._enabled_families:
                        params = self._schema_with_family_enum(params)
                        description += (
                            " Use up to three enabled chart families per image; "
                            "request additional enabled families in focused views."
                        )
                    else:
                        params = self._schema_without_properties(
                            params, ("families", "status_filter"),
                        )
                        description = (
                            "Change chart symbol, timeframe, chart type, candle count, "
                            "historical offset, and supported display settings."
                        )
                elif name in {"level_lookup", "add_pin"}:
                    if self._enabled_families:
                        params = self._schema_with_family_selector(params, "family")
                        if name == "level_lookup":
                            description += " Enabled chart families can also be queried."
                        else:
                            description += " A level may also be pinned by enabled family, price, and timeframe."
                    else:
                        params = self._schema_without_properties(params, ("family",))
            if name in ("draw_line", "draw_box") and self._chart_action is not None:
                description = self._screen_drawing_description(name)
            out.append(
                {
                    "name": name,
                    "description": description,
                    "parameters": params,
                }
            )
        return out

    def _screen_drawing_schema(self, name: str) -> Dict[str, Any]:
        """Give interactive chat tools chart-space anchors and a confirm phase."""
        import copy
        params = copy.deepcopy(TOOL_SCHEMAS[name])
        props = params["properties"]
        props["view_id"] = {
            "type": "string",
            "description": "Current chart view ID from observe or the latest view-changing action.",
        }
        props["points"] = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "price": {
                        "type": "number",
                        "description": "Exact price at this anchor; use the source candle's high or low for a wick-level start.",
                    },
                    "candle_index": {
                        "type": "integer", "minimum": 0,
                        "description": "Candlestick mode drawing anchor: 0 is the newest loaded candle at right; larger indices are older.",
                    },
                    "dot_index": {
                        "type": "integer", "minimum": 0,
                        "description": "Line-chart mode drawing anchor: select a visible turning-point dot from the latest coordinate_map; dot_index 0 is newest. Use this alone and the chart resolves its candle and exact close.",
                    },
                },
                "anyOf": [{"required": ["dot_index"]}, {"required": ["candle_index", "price"]}],
                "additionalProperties": False,
            },
            "minItems": 2,
            "maxItems": 2,
            "description": "Two anchors from the latest coordinate_map. Use {dot_index} in line-chart mode and {candle_index, price} in candlestick mode.",
        }
        if name == "draw_line":
            props["level"] = {
                "type": "object",
                "properties": {
                    "candle_index": {
                        "type": "integer", "minimum": 0,
                        "description": "Candlestick mode anchor: 0 is the newest loaded candle at right; larger indices are older.",
                    },
                    "field": {
                        "type": "string", "enum": ["O", "H", "L", "C"],
                        "description": "Resolve the selected candle's exact Open, High, Low, or Close from the live chart data.",
                    },
                    "dot_index": {
                        "type": "integer", "minimum": 0,
                        "description": "Line-chart mode anchor: resolve this visible turning-point dot to its candle index and exact close.",
                    },
                },
                "anyOf": [{"required": ["dot_index"]}, {"required": ["candle_index", "field"]}],
                "additionalProperties": False,
                "description": "Identify a candle wick/body with candle_index and field, or a visible line-chart turning point with dot_index.",
            }
            props["end_candle_index"] = {
                "type": "integer", "minimum": 0,
                "description": "Optional other candle-index endpoint for a level marker; defaults to the adjacent candle, making a short marker.",
            }
            props.pop("end_index", None)
        props["preview_id"] = {
            "type": "string",
            "description": "Returned by the preview call; required for confirm or cancel.",
        }
        props["confirm"] = {
            "type": "boolean",
            "description": "true saves the matching preview; false cancels it. Omit when previewing or adjusting.",
        }
        props.pop("timeframe", None)
        params["required"] = ["view_id"]
        return params

    @staticmethod
    def _screen_drawing_description(name: str) -> str:
        shape = "line" if name == "draw_line" else "box"
        return (
            f"Preview a {shape} from the latest coordinate_map. Use `{{dot_index}}` anchors in line-chart mode; each "
            "resolves to its exact candle and close. In candlestick mode use `{candle_index, price}` anchors. "
            "For draw_line, `level` may use `{dot_index}` or `{candle_index, field}` where field is O/H/L/C. "
            "A level defaults to a short line ending at the adjacent candle; set end_candle_index for another span. "
            "For a wick marker, anchor the start to the candle that owns that wick. Lines can cross candles. "
            "Inspect the returned screenshot; then confirm the matching preview_id to save it. "
            "Preview, adjust, confirm, and cancel actions keep the same view_id because they do not change "
            "the candle map. If the chart was zoomed or changed, call chart_control observe and use its new "
            "view_id. On stale_view_id, observe first; never repeat the same call with the stale ID. "
            "Use concise chart labels (for example BOS, R, S, HH, or 10D H)."
        )

    def _capture_chart_image(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Save a browser screenshot for the next model call without logging bytes."""
        import base64
        import binascii
        import os
        import tempfile

        image = payload.pop("screenshot_base64", "")
        if image:
            if not isinstance(image, str) or len(image) > 12_000_000:
                raise StoreError("invalid_chart_image", "chart screenshot exceeds size limit")
            if image.startswith("data:image/png;base64,"):
                image = image.split(",", 1)[1]
            try:
                raw = base64.b64decode(image, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise StoreError("invalid_chart_image", "chart screenshot is not valid base64") from exc
            if not raw.startswith(b"\x89PNG\r\n\x1a\n") or len(raw) > 9_000_000:
                raise StoreError("invalid_chart_image", "chart screenshot must be a PNG under 9 MB")
            if self._chart_image_dir is None:
                self._chart_image_dir = tempfile.TemporaryDirectory(prefix="agent-chart-")
            name = f"view_{str(payload.get('view_id') or 'latest')[:64]}.png"
            path = os.path.join(self._chart_image_dir.name, name)
            with open(path, "wb") as image_file:
                image_file.write(raw)
            payload["image_path"] = path
            self._latest_image_path = path
        return payload

    def _request_chart_action(self, request: Dict[str, Any]) -> Dict[str, Any]:
        if self._chart_action is None:
            raise StoreError("chart_unavailable", "no interactive chart is connected")
        try:
            response = self._chart_action(dict(request))
        except Exception as exc:  # noqa: BLE001 - UI availability must not crash the turn
            raise StoreError("chart_action_failed", str(exc) or "chart action failed") from exc
        if isinstance(response, dict):
            previous_view_id = self._initial_chart_view_id
            latest_view_id = str(response.get("view_id") or "")
            if latest_view_id:
                self._initial_chart_view_id = latest_view_id
            result = dict(response.get("result") or {})
            coordinate_map = result.get("coordinate_map")
            if isinstance(coordinate_map, dict) and coordinate_map.get("view_id") == latest_view_id:
                self._latest_coordinate_map = coordinate_map
            elif latest_view_id and latest_view_id != previous_view_id:
                self._latest_coordinate_map = None
            response = self._capture_chart_image(result) | {
                "ok": response.get("ok"), "error": response.get("error", ""),
                "view_id": latest_view_id,
            }
        if not isinstance(response, dict) or response.get("ok") is False:
            reason = (response or {}).get("error") if isinstance(response, dict) else "empty chart response"
            raise StoreError("chart_action_failed", str(reason or "chart action failed"))
        response.pop("ok", None)
        response.pop("error", None)
        return response

    def _resolve_line_dot(self, dot_index: int, view_id: str) -> Dict[str, Any]:
        """Resolve a visible dot index through the coordinate map for this exact view."""
        coordinate_map = self._latest_coordinate_map
        if not coordinate_map or coordinate_map.get("view_id") != view_id:
            raise StoreError(
                "stale_view_id",
                "dot_index belongs to a different or unknown chart view; observe the current chart and use its map",
            )
        if coordinate_map.get("chart_type") != "line":
            raise StoreError("invalid_dot_index", "dot_index anchors are only valid in line-chart mode")
        turning_points = (coordinate_map.get("line_chart") or {}).get("turning_points") or []
        match = next(
            (point for point in turning_points if int(point.get("dot_index", -1)) == dot_index),
            None,
        )
        if not isinstance(match, dict):
            raise StoreError("invalid_dot_index", "dot_index is not in the latest visible turning-point map")
        try:
            candle_index = int(match["candle_index"])
            close = float(match.get("close", match.get("price")))
            timestamp = int(match["time"])
        except (KeyError, TypeError, ValueError) as exc:
            raise StoreError("invalid_dot_index", "the selected dot is missing its candle index, close, or time") from exc
        if candle_index < 0 or not math.isfinite(close):
            raise StoreError("invalid_dot_index", "the selected dot has invalid candle data")
        return {
            "dot_index": dot_index,
            "candle_index": candle_index,
            "index": candle_index,
            "time": timestamp,
            "price": close,
            "close": close,
        }

    def execute(self, call: ToolCall) -> ToolResult:
        """Run one tool call. **Never raises** — a failure is an ``ok=False`` result."""
        name = str(call.name)
        if name not in TOOL_SCHEMAS:
            return ToolResult(
                call_id=call.call_id, name=name, ok=False, error=f"unknown_tool: {name!r}"
            )
        if self._chart_action is not None and name in ("add_pin", "release_pin"):
            return ToolResult(
                call_id=call.call_id, name=name, ok=False,
                error="tool_unavailable: level pins are not part of interactive chart drawing; use set_drawing_lock",
            )
        try:
            result = self._dispatch(name, dict(call.arguments or {}))
            return ToolResult(call_id=call.call_id, name=name, ok=True, result=result)
        except (StoreError, ConditionError) as exc:
            reason = getattr(exc, "reason", type(exc).__name__)
            return ToolResult(
                call_id=call.call_id, name=name, ok=False, error=f"{reason}: {exc}"
            )
        except InsufficientHistory:
            # A feed window the broker does not hold is the model's request to fix,
            # not a server bug: name it so it can reduce the offset.
            return ToolResult(
                call_id=call.call_id,
                name=name,
                ok=False,
                error="insufficient_history: requested offset exceeds available bars; reduce offset",
            )
        except Exception as exc:  # noqa: BLE001 — the contract is "never raises"
            # A label distinct from a store reason: an internal bug must never be
            # mistaken for the model asking badly.
            return ToolResult(
                call_id=call.call_id,
                name=name,
                ok=False,
                error=f"internal_error: {type(exc).__name__}: {exc}",
            )

    def renders_used(self) -> int:
        """Renders spent this turn, **including the initial perception render**."""
        return self._renders

    def render_refusals(self) -> int:
        """How many ``render`` calls were refused because the cap was reached."""
        return self._render_refusals

    def notes(self) -> List[Dict[str, Any]]:
        """Notes added this turn, oldest first (a copy)."""
        return [dict(note) for note in self._notes]

    def reset_snapshots(self) -> None:
        """Drop every snapshot cached for the turn's old view dials.

        Called when the view changes (``set_view``) and by the loop when it
        degrades a bad offset to the live edge, so a lookup never reads a snapshot
        fetched for a different ``(timeframe, bars, offset)``.
        """
        self._snapshots.clear()

    # ------------------------------------------------------------------ render

    def initial_render(self) -> RenderResult:
        """The turn's first render is a plain candle chart (no levels or pins).

        The loop calls this once, before the model sees anything. Keeping it here
        (rather than in the loop) means the cap has exactly one home.
        """
        return self._render(include_pins=False, plain=True)

    def _render(self, *, include_pins: bool = True, plain: bool = False) -> RenderResult:
        if self._renders >= self._max_renders:
            self._render_refusals += 1
            raise _RenderCap(self._max_renders)
        # ``cache`` is the registry's snapshot store: ``render_current`` seeds it
        # with the view snapshot it already fetched, so the render pays for one
        # fetch and an immediate subsequent lookup re-uses it (no double fetch).
        result = render_current(
            self._store,
            self._feed,
            self._renderer,
            cache=self._snapshots,
            include_pins=include_pins,
            plain=plain,
            allowed_families=(
                None if self._enabled_families is None
                else list(self._enabled_families)
            ),
        )
        self._renders += 1
        self.last_result = result
        return result

    def _snapshot_for_timeframe(self, timeframe: str) -> FeedSnapshot:
        """A snapshot for one timeframe of the current view, cached within the turn.

        The cache key is ``(timeframe, bars, offset, status_filter)``, matching
        the render path, so a lookup after a ``set_view`` never reads a snapshot
        fetched for the old dials. The view's status filter applies: the lookup
        sees the same fresh-only world the render drew (``set_view(
        status_filter="all")`` is the escape hatch).
        """
        view = self._store.data.view
        symbol = view.symbol or self._store.data.symbol
        bars = int(view.bars)
        offset = int(view.offset or 0)
        tf = str(timeframe)
        status_filter = str(getattr(view, "status_filter", "all") or "all").lower()
        key = _cache_key(tf, bars, offset, status_filter)
        if key not in self._snapshots:
            self._snapshots[key] = self._feed.snapshot(
                symbol,
                tf,
                families=self._active_families(view.families),
                bars=bars,
                offset=offset,
                status_filter=status_filter,
            )
        return self._snapshots[key]

    def _snapshot_for_view(self) -> FeedSnapshot:
        """A snapshot for the view's primary timeframe, cached within the turn."""
        return self._snapshot_for_timeframe(self._store.data.view.timeframe)

    # ------------------------------------------------------------------ dispatch

    def _dispatch(self, name: str, args: Dict[str, Any]) -> Any:
        handler = getattr(self, f"_tool_{name}", None)
        if handler is None:  # pragma: no cover — guarded by the schema check
            raise StoreError("unknown_tool", f"no handler for {name!r}")
        return handler(args)

    # ------------------------------------------------------------------ tools

    def _tool_set_view(self, args: Dict[str, Any]) -> Dict[str, Any]:
        args = dict(args)
        raw_families = args.get("families", self._store.data.view.families) or []
        if isinstance(raw_families, str):
            try:
                raw_families = json.loads(raw_families)
            except (TypeError, ValueError) as exc:
                raise StoreError(
                    "invalid_families",
                    "families must be an array (a JSON-encoded array is also accepted)",
                ) from exc
        if not isinstance(raw_families, (list, tuple)):
            raise StoreError("invalid_families", "families must be an array of indicator names")
        requested_families = list(dict.fromkeys(str(f) for f in raw_families))
        # The operator's families knob is enforced here too (the schema enum is
        # the model-facing half): anything not enabled is dropped, and the
        # set_view result reports it under ``families_deferred`` so the model
        # understands why the chart does not show it.
        families = self._active_families(requested_families)
        # The agent uses one full-size timeframe per image; never carry a
        # split layout forward from an older caller or persisted view.
        args.pop("layout", None)
        args.pop("panes", None)
        args["layout"] = Layout.SINGLE
        args["panes"] = []
        if self._require_context_view:
            # Repair the constrained first view at the tool boundary so one
            # imperfect model call cannot consume the entire analysis budget.
            # The context family (liquidity) is only seeded when the operator
            # still enables it; otherwise the first enabled family stands in.
            args["timeframe"] = "W1"
            if self._enabled_families is None or "liquidity" in self._enabled_families:
                seed = ["liquidity"]
            elif self._enabled_families:
                seed = [self._enabled_families[0]]
            else:
                seed = []
            families = [
                *seed,
                *[str(f) for f in families if str(f) not in seed],
            ][:MAX_FAMILIES_PER_IMAGE]
            self._require_context_view = False
        families = families[:MAX_FAMILIES_PER_IMAGE]
        args["families"] = families
        # CRT candidate scouting is much more legible when stale historical
        # ranges are hidden. Manipulated/swept live candidates remain visible;
        # exact history is still available through level_lookup.
        if (
            str(args.get("timeframe") or self._store.data.view.timeframe).upper() in {"D1", "H4"}
            and families == ["crt"]
        ):
            args["status_filter"] = "live"
        view = self._store.set_view(**args)
        self._require_context_view = False
        # The view changed, so any snapshot cached for the old dials is stale;
        # the next lookup must re-read the feed.
        self.reset_snapshots()
        result = view.to_dict()
        if self._enabled_families is None:
            deferred_candidates = requested_families
        elif not self._enabled_families:
            deferred_candidates = []
        else:
            deferred_candidates = requested_families
        result["families_deferred"] = [family for family in deferred_candidates if family not in families]
        if self._enabled_families == ():
            # When every indicator is off, do not echo the hidden subsystem's
            # controls back into the model-visible tool result.
            result.pop("families", None)
            result.pop("status_filter", None)
            result.pop("families_deferred", None)
        if self._chart_action is not None:
            browser_view = self._request_chart_action({
                "operation": "set_view",
                "view_id": self._initial_chart_view_id,
                "payload": {"view": result},
            })
            result["view_id"] = browser_view.get("view_id", self._initial_chart_view_id)
            if browser_view.get("image_path"):
                result["image_path"] = browser_view["image_path"]
        return result

    def _tool_render(self, args: Dict[str, Any]) -> Dict[str, Any]:
        result = self._render()
        return {
            "image_path": result.image_path,
            "render_id": result.render_id,
            "manifest": _manifest_for_model(result.manifest),
        }

    def _tool_level_lookup(self, args: Dict[str, Any]) -> Dict[str, Any]:
        self._ensure_enabled_family_queries([str(args["family"]) ] if args.get("family") else [])
        view = self._store.data.view
        # An explicit timeframe in the query wins over the view's current
        # timeframe: the model may ask about liquidity on M15 while viewing H4.
        requested_tf = str(args.get("timeframe") or "").upper() or None
        # Level keys are globally addressable and already encode the source TF
        # (family:timeframe:direction:price:time). If the model omits timeframe,
        # resolve the key against that source rather than the currently viewed TF.
        if requested_tf is None and args.get("level_key"):
            key_parts = str(args["level_key"]).split(":", 2)
            if len(key_parts) >= 2 and key_parts[1].upper() in {
                "MN", "MN1", "W1", "D1", "H12", "H8", "H6", "H4", "H3",
                "H2", "H1", "M30", "M20", "M15", "M10", "M5", "M1",
            }:
                requested_tf = key_parts[1].upper()
        if view.layout is Layout.SPLIT and len(view.panes) > 1:
            # Split mode: search *every* pane, not just the primary, so a
            # bottom-pane level resolves by family / near_price / level_key too.
            snapshots = [self._snapshot_for_timeframe(tf) for tf in view.panes]
        elif requested_tf:
            snapshots = [self._snapshot_for_timeframe(requested_tf)]
        else:
            snapshots = [self._snapshot_for_view()]
        manifest = self.last_result.manifest if self.last_result else {}
        result = level_lookup(
            snapshots[0],
            args,
            tags=manifest.get("tags"),
            thesis_level_keys=self._store.data.thesis.levels_of_interest,
            snapshots=snapshots if len(snapshots) > 1 else None,
            panes=manifest.get("panes"),
        )
        return result.to_dict()

    def _tool_candle_lookup(self, args: Dict[str, Any]) -> Dict[str, Any]:
        timeframe = str(args.get("timeframe") or "").upper()
        try:
            from_index = int(args.get("from_candle_index"))
            to_index = int(args.get("to_candle_index"))
        except (TypeError, ValueError) as exc:
            raise StoreError("invalid_range", "candle_lookup needs from_candle_index and to_candle_index; these are candle indexes, not dot indexes") from exc
        if from_index < 0 or to_index < from_index:
            raise StoreError("invalid_range", "candle_lookup needs 0 <= from_candle_index <= to_candle_index")
        if to_index - from_index + 1 > 20:
            raise StoreError("range_too_large", "candle_lookup returns at most 20 candles per call")
        bars = self._feed.bars(
            self._store.data.symbol, timeframe, bars=MAX_BARS, offset=0,
        )
        if not len(bars):
            return {
                "timeframe": timeframe, "index_type": "candle_index",
                "index_basis": "0=newest candle; larger candle_index values are older; unrelated to dot_index",
                "candle_index_range": [from_index, to_index], "candles": [], "price_basis": "unknown",
            }
        newest_offset = len(bars) - 1
        if to_index > newest_offset:
            raise StoreError(
                "index_out_of_range",
                f"candle_lookup index {to_index} exceeds available history (newest-first indexes 0-{newest_offset})",
            )
        candles = [
            {
                "candle_index": candle_index,
                "time": int(bars.times[newest_offset - candle_index]),
                "open": float(bars.open[newest_offset - candle_index]),
                "high": float(bars.high[newest_offset - candle_index]),
                "low": float(bars.low[newest_offset - candle_index]),
                "close": float(bars.close[newest_offset - candle_index]),
                "completed": candle_index > 0,
            }
            for candle_index in range(from_index, to_index + 1)
        ]
        price_basis = self._snapshot_for_timeframe(timeframe).price_basis
        if price_basis != "live" and candles:
            candles[0]["completed"] = True
        return {
            "symbol": self._store.data.symbol,
            "timeframe": timeframe,
            "index_type": "candle_index",
            "index_basis": "0=newest candle; larger candle_index values are older; unrelated to dot_index",
            "candle_index_range": [from_index, to_index],
            "price_basis": price_basis,
            "candles": candles,
        }

    def _tool_add_pin(self, args: Dict[str, Any]) -> Dict[str, Any]:
        # The flat schema (no nested ``params``): the query keys sit at the top.
        self._ensure_enabled_family_queries([str(args["family"]) ] if args.get("family") else [])
        params = {key: args[key] for key in _PIN_QUERY_KEYS if args.get(key) is not None}
        if not params:
            raise StoreError("missing_params", "add_pin needs a level_key or family+price")
        reason = str(args.get("reason", "") or "")
        note = str(args.get("note", "") or "")
        ttl = args.get("ttl_hours")
        sub, created = self._store.add_subscription(
            kind=SubscriptionKind.PIN.value,
            params=params,
            reason=reason,
            note=note,
            ttl_hours=float(ttl) if ttl is not None else None,
            now=self._now_utc(),
        )
        return {"subscription": _sub_dict(sub), "created": created}

    def _tool_release_pin(self, args: Dict[str, Any]) -> Dict[str, Any]:
        sub_id = args.get("subscription_id")
        if not sub_id:
            level_key = args.get("level_key")
            if not level_key:
                raise StoreError("missing_params", "release_pin needs subscription_id or level_key")
            match = next(
                (
                    s
                    for s in self._store.open_subscriptions(SubscriptionKind.PIN)
                    if s.level_key == str(level_key)
                    or (s.params or {}).get("level_key") == str(level_key)
                ),
                None,
            )
            if match is None:
                raise StoreError("not_found", f"no open pin for level_key {level_key!r}")
            sub_id = match.id
        released = self._store.release_subscription(str(sub_id))
        return {"subscription": _sub_dict(released)}

    def _tool_add_watch(self, args: Dict[str, Any]) -> Dict[str, Any]:
        condition = args.get("condition")
        if not condition:
            raise StoreError("missing_params", "add_watch needs a condition")
        if self._enabled_families is not None:
            condition_family = {
                "level_forms": set(KNOWN_FAMILIES),
                "level_touched": set(KNOWN_FAMILIES),
                "level_swept": set(KNOWN_FAMILIES),
                "level_broken": set(KNOWN_FAMILIES),
                "level_filled": {"fvg", "ifvg", "ob"},
                "bos_forms": {"bos"},
                "choch_forms": {"bos"},
                "idm_swept": {"idm"},
            }.get(str(condition))
            if condition_family and not set(self._enabled_families).intersection(condition_family):
                raise StoreError(
                    "condition_unavailable",
                    "That watch condition is not available under the current settings.",
                )
        ttl = args.get("ttl_hours")
        sub, created = self._store.add_subscription(
            kind=SubscriptionKind.WATCH.value,
            condition=str(condition),
            params=dict(args.get("params") or {}),
            ttl_hours=float(ttl) if ttl is not None else None,
            one_shot=bool(args.get("one_shot", True)),
            wake_on_expiry=bool(args.get("wake_on_expiry", False)),
            reason=str(args.get("reason", "") or ""),
            now=self._now_utc(),
        )
        return {"subscription": _sub_dict(sub), "created": created}

    def _tool_cancel_watch(self, args: Dict[str, Any]) -> Dict[str, Any]:
        sub_id = args.get("subscription_id")
        if not sub_id:
            raise StoreError("missing_params", "cancel_watch needs a subscription_id")
        released = self._store.release_subscription(str(sub_id))
        return {"subscription": _sub_dict(released)}

    def _tool_list_subscriptions(self, args: Dict[str, Any]) -> Dict[str, Any]:
        now = self._now_utc()
        subs = [
            _sub_dict(sub, now=now)
            for sub in self._store.open_subscriptions()
        ]
        return {"count": len(subs), "subscriptions": subs}

    def _tool_set_thesis(self, args: Dict[str, Any]) -> Dict[str, Any]:
        thesis = self._store.set_thesis(**args, now=self._now_utc())
        return thesis.to_dict()

    def _tool_add_note(self, args: Dict[str, Any]) -> Dict[str, Any]:
        text = args.get("text")
        if text is None or str(text).strip() == "":
            raise StoreError("missing_params", "add_note needs non-empty text")
        note = {"at": self._now_utc().isoformat(), "text": str(text)}
        self._notes.append(note)
        return note

    def _tool_propose_trade(self, args: Dict[str, Any]) -> Dict[str, Any]:
        # The tool schema *describes* the fields but dispatch validates nothing,
        # so a tool call arrives with the same dialect problems the structured
        # output does — and gets translated at the same wall.
        proposal = self._store.add_proposal(
            **coerce_proposal(dict(args), TOOL_SCHEMAS["propose_trade"]["properties"].keys()),
            now=self._now_utc(),
        )
        return proposal.to_dict()

    @property
    def latest_image_path(self) -> str:
        return self._latest_image_path

    def _tool_chart_control(self, args: Dict[str, Any]) -> Dict[str, Any]:
        action = str(args.get("action") or "")
        if action not in {"observe", "move", "move_to", "zoom_at_point", "fit_region", "reset_view"}:
            raise StoreError("invalid_chart_action", "unsupported chart action")
        # Prefer the latest acknowledged browser revision when the model repeats
        # an older screenshot id after a view or scale action.
        view_id = str(self._initial_chart_view_id or args.get("view_id") or "")
        if not view_id:
            raise StoreError("missing_view_id", "chart action needs the current view_id")
        if action != "observe" and not args.get("view_id"):
            raise StoreError("missing_view_id", "chart action needs the current view_id")
        path = args.get("path") or []
        if action == "move" and len(path) != 1:
            raise StoreError("invalid_chart_path", "move needs one x,y point")
        if action == "move_to":
            try:
                index = int(args.get("index"))
                price = float(args.get("price"))
            except (TypeError, ValueError) as exc:
                raise StoreError("invalid_chart_anchor", "move_to needs a candle index and exact price") from exc
            if index < 0 or not math.isfinite(price):
                raise StoreError("invalid_chart_anchor", "move_to needs a nonnegative index and finite price")
        payload = {"path": path}
        if action == "move_to":
            payload = {"index": index, "price": price}
        elif action == "zoom_at_point":
            try:
                index = int(args.get("index"))
                price = float(args.get("price"))
                x_factor = float(args.get("x_factor", 1))
                y_factor = float(args.get("y_factor", 1))
            except (TypeError, ValueError) as exc:
                raise StoreError("invalid_chart_zoom", "zoom_at_point needs index, price, and numeric x/y factors") from exc
            if index < 0 or not all(math.isfinite(v) for v in (price, x_factor, y_factor)):
                raise StoreError("invalid_chart_zoom", "zoom anchor and factors must be finite; index must be nonnegative")
            if not (0.2 <= x_factor <= 5 and 0.2 <= y_factor <= 5) or (x_factor == 1 and y_factor == 1):
                raise StoreError("invalid_chart_zoom", "zoom factors must be between 0.2 and 5 and at least one must differ from 1")
            payload = {"index": index, "price": price, "x_factor": x_factor, "y_factor": y_factor}
        elif action == "fit_region":
            try:
                index_start = int(args.get("index_start"))
                index_end = int(args.get("index_end"))
                price_min = float(args.get("price_min"))
                price_max = float(args.get("price_max"))
                context_bars = int(args.get("context_bars", 5))
                padding_percent = float(args.get("padding_percent", 15))
            except (TypeError, ValueError) as exc:
                raise StoreError("invalid_chart_region", "fit_region needs index bounds, price bounds, and numeric context/padding") from exc
            if index_start < 0 or index_end < 0 or not all(math.isfinite(v) for v in (price_min, price_max, padding_percent)):
                raise StoreError("invalid_chart_region", "fit_region bounds must be finite and candle indices nonnegative")
            if price_min >= price_max or not 0 <= context_bars <= 100 or not 0 <= padding_percent <= 50:
                raise StoreError("invalid_chart_region", "fit_region needs price_min < price_max, context 0-100, and padding 0-50 percent")
            payload = {
                "index_start": index_start, "index_end": index_end,
                "price_min": price_min, "price_max": price_max,
                "context_bars": context_bars, "padding_percent": padding_percent,
            }
        return self._request_chart_action({
            "operation": action,
            "view_id": view_id,
            "payload": payload,
        })

    def _tool_draw_line(self, args: Dict[str, Any]) -> Dict[str, Any]:
        return self._tool_draw("line", args)

    def _tool_draw_box(self, args: Dict[str, Any]) -> Dict[str, Any]:
        return self._tool_draw("box", args)

    def _tool_draw(
        self,
        dtype: str,
        args: Dict[str, Any],
    ) -> Dict[str, Any]:
        if self._chart_action is not None:
            view_id = str(args.get("view_id") or "")
            if not view_id:
                raise StoreError("missing_view_id", "drawing needs the current chart view_id")
            if view_id != self._initial_chart_view_id:
                raise StoreError(
                    "stale_view_id",
                    "the chart view changed; call chart_control observe, then preview once with its current view_id",
                )
            preview_id = str(args.get("preview_id") or "")
            pending = self._pending_drawing
            confirm = args.get("confirm")
            if confirm is True:
                if not preview_id or not pending or pending.get("preview_id") != preview_id:
                    raise StoreError("unknown_preview", "confirm needs the current preview_id")
                if pending.get("type") != dtype:
                    raise StoreError("wrong_preview_type", "preview_id belongs to a different drawing tool")
                if pending.get("view_id") != view_id:
                    raise StoreError("stale_preview", "the chart view changed after preview; observe, then preview once again")
                points = list(pending["points"])
                timeframe = pending["timeframe"]
                text = pending["text"]
                style = dict(pending["style"])
                reason = pending["reason"]
                self._pending_drawing = None
            elif confirm is False and preview_id and not args.get("points"):
                if not pending or pending.get("preview_id") != preview_id:
                    raise StoreError("unknown_preview", "cancel needs the current preview_id")
                if pending.get("view_id") != view_id:
                    raise StoreError("stale_preview", "the chart view changed after preview; observe before cancelling")
                cancelled = self._request_chart_action({
                    "operation": "clear_preview", "view_id": view_id,
                    "payload": {"preview_id": preview_id},
                })
                self._pending_drawing = None
                return {"preview_id": preview_id, "cancelled": True, **cancelled}
            else:
                level = args.get("level")
                if level is not None and dtype != "line":
                    raise StoreError("invalid_chart_level", "OHLC level anchors are supported for lines only")
                coordinate_map = self._latest_coordinate_map
                if not coordinate_map or coordinate_map.get("view_id") != view_id:
                    raise StoreError("stale_view_id", "observe the current chart before drawing; anchor indexes belong to its view_id")
                chart_type = coordinate_map.get("chart_type")
                level_payload = None
                end_index = None
                dot_anchors: List[Optional[Dict[str, Any]]] = []
                dot_level = False

                def normalize_anchor(anchor: Dict[str, Any]) -> tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
                    if set(anchor) == {"dot_index"}:
                        if chart_type != "line":
                            raise StoreError("invalid_dot_index", "use dot_index only in line-chart mode")
                        try:
                            requested_dot = int(anchor["dot_index"])
                        except (TypeError, ValueError) as exc:
                            raise StoreError("invalid_dot_index", "dot_index must be an integer") from exc
                        if requested_dot < 0:
                            raise StoreError("invalid_dot_index", "dot_index must be nonnegative")
                        mapping = self._resolve_line_dot(requested_dot, view_id)
                        return {"index": mapping["candle_index"], "price": mapping["close"]}, mapping
                    if set(anchor) != {"candle_index", "price"}:
                        raise StoreError("invalid_chart_points", "anchor must be {dot_index} or {candle_index, price}")
                    if chart_type == "line":
                        raise StoreError("invalid_chart_points", "use dot_index anchors in line-chart mode")
                    try:
                        candle_index = int(anchor["candle_index"])
                        price = float(anchor["price"])
                    except (TypeError, ValueError) as exc:
                        raise StoreError("invalid_chart_points", "candle_index and price must be numeric") from exc
                    if candle_index < 0 or not math.isfinite(price):
                        raise StoreError("invalid_chart_points", "candle anchors need a nonnegative index and finite price")
                    return {"index": candle_index, "price": price}, None

                if level is not None:
                    if not isinstance(level, dict):
                        raise StoreError("invalid_chart_level", "level needs dot_index or candle_index and field")
                    if set(level) == {"dot_index"}:
                        try:
                            dot_index = int(level["dot_index"])
                        except (TypeError, ValueError) as exc:
                            raise StoreError("invalid_chart_level", "dot_index must be an integer") from exc
                        if dot_index < 0:
                            raise StoreError("invalid_chart_level", "dot_index must be nonnegative")
                        if chart_type != "line":
                            raise StoreError("invalid_dot_index", "use dot_index only in line-chart mode")
                        mapping = self._resolve_line_dot(dot_index, view_id)
                        start_anchor = {"index": mapping["candle_index"], "price": mapping["close"]}
                        dot_anchors = [mapping, None]
                        default_end_index = mapping["candle_index"]
                        dot_level = True
                    elif set(level) == {"candle_index", "field"}:
                        if chart_type == "line":
                            raise StoreError("invalid_chart_level", "use {dot_index} in line-chart mode")
                        try:
                            level_index = int(level["candle_index"])
                        except (TypeError, ValueError) as exc:
                            raise StoreError("invalid_chart_level", "level index must be an integer") from exc
                        if level_index < 0 or level["field"] not in {"O", "H", "L", "C"}:
                            raise StoreError("invalid_chart_level", "level needs a nonnegative index and O/H/L/C field")
                        level_payload = {"candle_index": level_index, "field": level["field"]}
                        default_end_index = level_index
                    else:
                        raise StoreError("invalid_chart_level", "level must be {dot_index} or {candle_index, field}")
                    end_index = args.get("end_candle_index")
                    if end_index is not None:
                        try:
                            end_index = int(end_index)
                        except (TypeError, ValueError) as exc:
                            raise StoreError("invalid_chart_level", "end_index must be a nonnegative candle index") from exc
                        if end_index < 0 or end_index == default_end_index:
                            raise StoreError("invalid_chart_level", "end_index must be a different nonnegative candle index")
                    if dot_level:
                        if end_index is None:
                            end_index = start_anchor["index"] + 1 if start_anchor["index"] == 0 else start_anchor["index"] - 1
                        points = [start_anchor, {"index": end_index, "price": start_anchor["price"]}]
                        if end_index < 0 or end_index == start_anchor["index"]:
                            raise StoreError("invalid_chart_level", "end candle index must differ from the dot's candle index")
                        level_payload = None
                    else:
                        points = []
                else:
                    if not isinstance(args.get("points"), list) or len(args["points"]) != 2:
                        raise StoreError("invalid_chart_points", "preview needs two {dot_index} or {candle_index, price} anchors, or one level")
                    points = []
                    for point in args["points"]:
                        if not isinstance(point, dict):
                            raise StoreError("invalid_chart_points", "each anchor needs dot_index or candle_index and price")
                        normalized, dot_anchor = normalize_anchor(point)
                        points.append(normalized)
                        dot_anchors.append(dot_anchor)
                if pending and preview_id and pending.get("preview_id") != preview_id:
                    raise StoreError("unknown_preview", "adjustment preview_id is no longer active")
                text = str(args.get("text") or (pending or {}).get("text") or "")
                style = dict(args.get("style") or (pending or {}).get("style") or {})
                reason = str(args.get("reason") or (pending or {}).get("reason") or "")
                ttl_hours = args.get("ttl_hours")
                if ttl_hours is not None:
                    style["ttl_hours"] = float(ttl_hours)
                # The server owns preview IDs. Ignore a model-invented ID on a
                # first preview, while requiring the real ID for adjustments.
                preview_id = (pending.get("preview_id") if pending else "") or uuid.uuid4().hex[:12]
                preview = self._request_chart_action({
                    "operation": f"preview_draw_{dtype}",
                    "view_id": view_id,
                    "payload": {
                        **({"level": level_payload, "end_index": end_index} if level_payload is not None else {"points": points}),
                        "preview_id": preview_id, "text": text, "style": style,
                    },
                })
                resolved = preview.get("resolved_points") or []
                if len(resolved) != 2:
                    raise StoreError("invalid_chart_points", "chart did not resolve both drawing anchors")
                for index, dot_anchor in enumerate(dot_anchors):
                    if dot_anchor is not None and isinstance(resolved[index], dict):
                        resolved[index].update({
                            "dot_index": dot_anchor["dot_index"],
                            "candle_index": dot_anchor["candle_index"],
                            "close": dot_anchor["close"],
                        })
                canonical_points = [
                    {key: point[key] for key in ("index", "time", "price") if key in point}
                    for point in resolved
                ]
                self._pending_drawing = {
                    "preview_id": preview_id, "type": dtype,
                    "view_id": preview.get("view_id"),
                    "timeframe": preview.get("timeframe") or self._store.data.view.timeframe,
                    "points": canonical_points, "text": text, "style": style, "reason": reason,
                }
                return {
                    "preview_id": preview_id, "pending_confirmation": True,
                    "resolved_points": resolved,
                    "coordinate_map": preview.get("coordinate_map"),
                    "view_id": preview.get("view_id"),
                    "timeframe": preview.get("timeframe") or self._store.data.view.timeframe,
                }
        else:
            timeframe = args.get("timeframe")
            points = args.get("points") or []
            text = str(args.get("text") or "")
            style = dict(args.get("style") or {})
            reason = str(args.get("reason") or "")
            ttl_hours = args.get("ttl_hours")
            if ttl_hours is not None:
                style["ttl_hours"] = float(ttl_hours)

        drawing = Drawing(
            type=dtype,
            timeframe=str(timeframe),
            points=points,
            text=text,
            style=style,
            reason=reason,
        )
        created = self._store.add_drawing(drawing, now=self._now_utc())
        return {
            "id": created.id,
            "drawing": created.to_dict(),
            "view_id": self._initial_chart_view_id if self._chart_action is not None else None,
            "preview_id": preview_id if self._chart_action is not None else None,
            "confirmed": self._chart_action is not None,
        }

    def _tool_remove_drawing(self, args: Dict[str, Any]) -> Dict[str, Any]:
        drawing_id = args.get("drawing_id")
        if not drawing_id:
            raise StoreError("missing_params", "remove_drawing needs drawing_id")
        self._store.remove_drawing(str(drawing_id))
        return {"id": str(drawing_id), "removed": True}

    def _tool_clear_drawings(self, args: Dict[str, Any]) -> Dict[str, Any]:
        count = self._store.clear_drawings()
        return {"removed": count}

    def _tool_set_drawing_lock(self, args: Dict[str, Any]) -> Dict[str, Any]:
        locked = args.get("locked")
        if not isinstance(locked, bool):
            raise StoreError("invalid_params", "set_drawing_lock needs locked=true or false")
        drawing_id = args.get("drawing_id")
        lock_all = bool(args.get("all", False))
        if lock_all == bool(drawing_id):
            raise StoreError("invalid_params", "choose either all=true or one drawing_id")
        if self._chart_action is None:
            raise StoreError("chart_unavailable", "drawing lock needs the live chart")
        view_id = str(args.get("view_id") or self._initial_chart_view_id or "")
        if not view_id:
            raise StoreError("missing_view_id", "drawing lock needs the current chart view")
        result = self._request_chart_action({
            "operation": "set_drawing_lock",
            "view_id": view_id,
            "payload": {"locked": locked, **({"all": True} if lock_all else {"drawing_id": str(drawing_id)})},
        })
        if result.get("ok") is False:
            raise StoreError("drawing_lock_failed", str(result.get("error") or "drawing lock failed"))
        return result



# --------------------------------------------------------------------------- #
# Errors + helpers
# --------------------------------------------------------------------------- #

class _RenderCap(StoreError):
    """The per-turn render cap was reached (internal; becomes ``render_cap``)."""

    def __init__(self, cap: int = MAX_RENDERS_PER_TURN, message: str = ""):
        super().__init__("render_cap", message or f"{cap} renders per turn")


def _manifest_for_model(manifest: Dict[str, Any]) -> Dict[str, Any]:
    """Keep tag-to-level lookup data while shrinking repeated tool messages."""
    tag_fields = (
        "tag", "label", "level_key", "family", "timeframe", "direction",
        "price", "price_low", "price_high", "status", "origin",
        "created_at", "distance_points", "variant", "target",
    )
    compact = {
        key: manifest[key]
        for key in ("render_id", "symbol", "timeframe", "chart_type", "line_chart", "window", "price_range", "hidden_levels", "layout", "panes")
        if key in manifest
    }
    tags = manifest.get("tags") or {}
    compact["tags"] = {
        str(tag): {key: entry[key] for key in tag_fields if key in entry}
        for tag, entry in tags.items() if isinstance(entry, dict)
    }
    return compact


def _sub_dict(sub: Subscription, *, now: Optional[datetime] = None) -> Dict[str, Any]:
    """A JSON-safe subscription view, with a countdown and a one-line summary."""
    data = sub.to_dict()
    data["summary"] = subscription_summary(sub)
    remaining = seconds_remaining(sub.expires_at, now) if now is not None else None
    if remaining is not None:
        data["seconds_remaining"] = remaining
    return data
