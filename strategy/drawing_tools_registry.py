"""Agent drawing-tool registry: metadata + enabled state for the settings tab.

Contract with web/app.js:
  GET  /api/settings/drawing-tools -> {"tools": [{id, name, description, enabled}]}
  POST /api/settings/drawing-tools/{id}?enabled=true|false -> {"ok": true, "tools": [...]}

State persists to config/drawing_tools_state.json (defaults = all enabled).
The consumer is the agentic chart agent: the enabled set is read fresh at each
turn and restricts which drawing tools appear in the tool schema so a disabled
tool can never be requested by the model.
"""

from __future__ import annotations

import json
import os
from typing import Dict, List

_STATE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "config", "drawing_tools_state.json",
)

TOOLS: List[Dict] = [
    {"id": "draw_line", "name": "Draw Line", "description": "Diagonal trendline or horizontal level."},
    {"id": "draw_box", "name": "Draw Box", "description": "Zone box with fill and border."},
    {"id": "remove_drawing", "name": "Remove Drawing", "description": "Remove a single agent drawing."},
    {"id": "clear_drawings", "name": "Clear Drawings", "description": "Clear all agent drawings."},
]


def _load_state() -> Dict[str, bool]:
    try:
        if os.path.isfile(_STATE_PATH):
            with open(_STATE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return {str(k): bool(v) for k, v in data.items()}
    except (OSError, ValueError):
        pass
    return {}


def _save_state(state: Dict[str, bool]) -> None:
    os.makedirs(os.path.dirname(_STATE_PATH), exist_ok=True)
    with open(_STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def list_drawing_tools() -> List[Dict]:
    """The knob rows for the settings tab (metadata + persisted enabled flag)."""
    state = _load_state()
    out: List[Dict] = []
    for tool in TOOLS:
        row = dict(tool)
        row["enabled"] = bool(state.get(tool["id"], True))
        out.append(row)
    return out


def enabled_drawing_tools() -> List[str]:
    """The ids the agent may use this turn — read fresh per turn."""
    return [t["id"] for t in list_drawing_tools() if t["enabled"]]


def set_drawing_tool_enabled(tool_id: str, enabled: bool) -> List[Dict]:
    """Persist one drawing tool's flag; raises KeyError on unknown id."""
    if tool_id not in {t["id"] for t in TOOLS}:
        raise KeyError(f"unknown drawing tool '{tool_id}'")
    state = _load_state()
    for tool in TOOLS:
        state.setdefault(tool["id"], True)
    state[tool_id] = bool(enabled)
    _save_state(state)
    return list_drawing_tools()
