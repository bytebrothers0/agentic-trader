"""Bounded request/reply bridge for the agent's interactive chart client.

The model-side tool runs on the chat worker thread. It publishes a typed action
to that chat's SSE stream and waits for the matching browser response. Only one
action may be pending at a time, which makes viewport mutations serial and keeps
stale response races out of the chart state.
"""

from __future__ import annotations

import json
import math
import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional


MAX_ACTION_BYTES = 64 * 1024
MAX_RESULT_BYTES = 10 * 1024 * 1024
MAX_ACTION_WAIT_S = 20.0
ALLOWED_OPERATIONS = frozenset({
    "observe", "config", "move", "move_to", "zoom_at_point", "fit_region", "reset_view",
    "preview_draw_line", "preview_draw_box", "clear_preview", "set_view",
    "set_drawing_lock",
})
VIEW_CHANGING_OPERATIONS = frozenset({
    "observe", "zoom_at_point", "fit_region", "reset_view", "set_view", "config",
})
#: Drawing-preview operations do not mutate the viewport, so a browser may
#: return a different view_id without being rejected as a stale view.
DRAWING_PREVIEW_OPERATIONS = frozenset({
    "preview_draw_line", "preview_draw_box", "clear_preview",
})


class ChartActionError(RuntimeError):
    """An interactive chart action was refused, cancelled, or not completed."""


@dataclass
class _Pending:
    action_id: str
    turn_id: str
    view_id: str
    operation: str
    scope_id: str
    completed: threading.Event = field(default_factory=threading.Event)
    response: Optional[Dict[str, Any]] = None


def _check_finite_numbers(value: Any, *, path: str = "payload") -> None:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ValueError(f"{path} contains a non-finite number")
        return
    if isinstance(value, list):
        if len(value) > 512:
            raise ValueError(f"{path} contains too many items")
        for index, item in enumerate(value):
            _check_finite_numbers(item, path=f"{path}[{index}]")
        return
    if isinstance(value, dict):
        if len(value) > 128:
            raise ValueError(f"{path} contains too many fields")
        for key, item in value.items():
            _check_finite_numbers(item, path=f"{path}.{key}")


def _json_size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"))


class ChartActionBroker:
    """One-shot, turn-scoped handoff from model tool execution to a browser tab."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._pending: Optional[_Pending] = None
        self._closed_scopes = set()

    def request(
        self,
        action: Dict[str, Any],
        emit: Callable[[str, Dict[str, Any]], None],
        *,
        scope_id: str,
        timeout: float = MAX_ACTION_WAIT_S,
    ) -> Dict[str, Any]:
        action = dict(action or {})
        turn_id = str(action.get("turn_id") or "").strip()
        view_id = str(action.get("view_id") or "").strip()
        operation = str(action.get("operation") or "").strip()
        payload = action.get("payload") or {}
        if not turn_id or len(turn_id) > 128:
            raise ChartActionError("chart action needs a valid turn_id")
        if not view_id or len(view_id) > 128:
            raise ChartActionError("chart action needs a current view_id")
        if operation not in ALLOWED_OPERATIONS:
            raise ChartActionError("unsupported chart action")
        if not isinstance(payload, dict):
            raise ChartActionError("chart action payload must be an object")
        try:
            _check_finite_numbers(payload)
            if _json_size(payload) > MAX_ACTION_BYTES:
                raise ValueError("chart action payload is too large")
        except (TypeError, ValueError) as exc:
            raise ChartActionError(str(exc)) from exc

        wait_s = min(MAX_ACTION_WAIT_S, max(0.1, float(timeout)))
        pending = _Pending(uuid.uuid4().hex, turn_id, view_id, operation, str(scope_id or ""))
        with self._lock:
            if pending.scope_id in self._closed_scopes:
                raise ChartActionError("chat chart-control scope is closed")
            if self._pending is not None:
                raise ChartActionError("another chart action is already in progress")
            self._pending = pending

        try:
            emit("chart_action", {
                "action_id": pending.action_id,
                "turn_id": turn_id,
                "operation": operation,
                "view_id": view_id,
                "payload": payload,
            })
            if not pending.completed.wait(wait_s):
                # Browser dropped the connection (page refresh, tab closed, etc.).
                # Return a rejected result instead of raising — the agent needs
                # a proper tool error, not a hung turn.
                pending.response = {
                    "ok": False,
                    "error": "chart client did not respond before the action timed out",
                    "result": {},
                }
                pending.completed.set()
            response = pending.response or {}
            result = dict(response.get("result") or {})
            return {
                "ok": bool(response.get("ok")),
                "result": result,
                "error": str(response.get("error") or "")[:500],
                "view_id": str(result.get("view_id") or ""),
            }
        finally:
            with self._lock:
                if self._pending is pending:
                    self._pending = None

    def respond(self, action_id: str, response: Dict[str, Any]) -> bool:
        """Resolve a pending action only when both turn and view match.

        Every validation failure is recorded as a rejected result and the
        waiting ``request()`` is always unblocked — a bad browser response must
        never leave the agent hanging for the full action timeout.
        """
        response = dict(response or {})
        with self._lock:
            pending = self._pending
            if pending is None or str(action_id) != pending.action_id:
                return False
            if pending.completed.is_set():
                return False

            ok = response.get("ok") is True
            error = str(response.get("error") or "")[:500]
            result: Dict[str, Any] = {}
            rejected = False
            try:
                if str(response.get("turn_id") or "") != pending.turn_id:
                    raise ValueError("chart response turn_id does not match")
                if str(response.get("source_view_id") or "") != pending.view_id:
                    raise ValueError("chart response source_view_id does not match")
                new_view_id = str(response.get("view_id") or "").strip()
                if not new_view_id or len(new_view_id) > 128:
                    raise ValueError("chart response needs a valid view_id")
                if pending.operation in DRAWING_PREVIEW_OPERATIONS:
                    # Previews do not mutate the viewport; accept any view_id.
                    pass
                elif pending.operation in VIEW_CHANGING_OPERATIONS:
                    if new_view_id == pending.view_id:
                        raise ValueError("chart view change needs a new view_id")
                elif new_view_id != pending.view_id and (
                    ok or "stale chart view" not in str(response.get("error") or "").lower()
                ):
                    raise ValueError("non-view chart action must preserve view_id")
                result = response.get("result") or {}
                if not isinstance(result, dict):
                    raise ValueError("chart response result must be an object")
                _check_finite_numbers(result, path="result")
                result_view_id = result.get("view_id")
                if result_view_id is not None and str(result_view_id) != new_view_id:
                    raise ValueError("chart result view_id does not match response view_id")
                if _json_size(result) > MAX_RESULT_BYTES:
                    raise ValueError("chart response result is too large")
            except (TypeError, ValueError) as exc:
                rejected = True
                ok = False
                error = str(exc)[:500]
                result = {}
            else:
                result["view_id"] = str(response.get("view_id") or "").strip()

            pending.response = {
                "ok": ok,
                "result": result,
                "error": error,
            }
            pending.completed.set()
            return not rejected

    def cancel(self, reason: str = "chart action cancelled", *, scope_id: str = "") -> None:
        """Unblock the worker and discard any unfinished browser request."""
        with self._lock:
            if scope_id:
                self._closed_scopes.add(str(scope_id))
                if len(self._closed_scopes) > 2048:
                    self._closed_scopes.remove(next(iter(self._closed_scopes)))
            pending = self._pending
            if pending is None or (scope_id and pending.scope_id != str(scope_id)):
                return
            pending.response = {"ok": False, "error": str(reason)[:500], "result": {}}
            pending.completed.set()

    def pending_action_id(self) -> Optional[str]:
        with self._lock:
            return self._pending.action_id if self._pending else None
