"""agentic/mcp_server.py — expose the trading bot's agent tools as an MCP server.

This wraps :class:`agentic.tools.ToolRegistry` so any MCP-compatible AI agent
(Claude, Cursor, etc.) can use the bot's chart tools over stdio:

  * render / candle_lookup / set_thesis / add_note / propose_trade
  * chart_control (observe, config, move_to, zoom_at_point, fit_region, reset_view)
  * draw_line / draw_box / remove_drawing / set_drawing_lock / clear_drawings

Chart-interactive tools (chart_control with browser actions, drawing preview)
require a live chart client connection. Without one they report
``chart_unavailable`` to the model — the same degradation the live service
applies to autonomous background runs.

Run:

    python -m agentic.mcp_server

or configure it in an MCP client (e.g. Claude Desktop) as a stdio server:

    "mcpServers": {
      "trading-bot": {
        "command": ["python", "-m", "agentic.mcp_server"],
        "cwd": "/path/to/trading bot"
      }
    }
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import (
    CallToolRequest,
    CallToolResult,
    ListToolsRequest,
    ListToolsResult,
    Tool,
    TextContent,
)

from agentic._time import as_aware
from agentic.feed import Feed
from agentic.models import Layout
from agentic.renderer import DEFAULT_RENDER_DIR, RenderResult, Renderer
from agentic.store import ContextStore, StoreError
from agentic.tools import (
    TOOL_NAMES,
    TOOL_SCHEMAS,
    TOOL_DESCRIPTIONS,
    ToolCall,
    ToolRegistry,
    ToolResult,
)

logger = logging.getLogger("agentic.mcp_server")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# One connection = one store + registry. MCP statelessness is an illusion here:
# each stdio session owns its own in-memory state for the session's lifetime.
# --------------------------------------------------------------------------- #

class _McpAgent:
    """Holds the per-connection store/feed/renderer/registry and runs tools."""

    def __init__(self, symbol: str = "XAUUSDm", timeframe: str = "M15", bars: int = 180):
        self.symbol = symbol
        self._clock = _utcnow
        self._store = ContextStore(symbol=symbol, state_dir=None, clock=self._clock)
        self._store.set_view(timeframe=timeframe, bars=bars)
        self._feed = Feed()
        self._renderer = Renderer(clock=self._clock, out_dir=DEFAULT_RENDER_DIR)
        self._registry: Optional[ToolRegistry] = None
        self._chart_action = None  # no live browser in MCP by default

    def _registry_or_build(self) -> ToolRegistry:
        if self._registry is None:
            self._registry = ToolRegistry(
                self._store,
                self._feed,
                self._renderer,
                clock=self._clock,
                chart_action=self._chart_action,
                chart_view_id="",
            )
        return self._registry

    def schemas(self) -> list[Tool]:
        registry = self._registry_or_build()
        out: list[Tool] = []
        for spec in registry.schemas():
            out.append(
                Tool(
                    name=spec["name"],
                    description=spec.get("description") or "",
                    inputSchema=spec.get("parameters", {"type": "object", "properties": {}}),
                )
            )
        return out

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        registry = self._registry_or_build()
        call = ToolCall(call_id=f"mcp-{name}", name=name, arguments=arguments or {})
        result: ToolResult = registry.execute(call)
        return {
            "ok": result.ok,
            "name": result.name,
            "call_id": result.call_id,
            **({"result": result.result} if result.ok else {}),
            **({"error": result.error} if result.error else {}),
        }

    def set_chart_action(self, chart_action: Callable[[Dict[str, Any]], Dict[str, Any]]) -> None:
        """Inject a live browser chart-action callback (enables chart_control drawing)."""
        self._chart_action = chart_action
        self._registry = None  # force rebuild so it picks up the callback

    def panel(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "view": self._store.data.view.to_dict(),
            "thesis": self._store.data.thesis.to_dict(),
            "proposals": [p.to_dict() for p in self._store.data.proposals],
            "drawings": [d.to_dict() for d in self._store.data.drawings],
            "subscriptions": [
                {"kind": s.kind.value, "condition": s.condition, "params": s.params}
                for s in self._store.data.subscriptions
            ],
        }


# --------------------------------------------------------------------------- #
# MCP server
# --------------------------------------------------------------------------- #

def create_server() -> Server:
    app = Server("trading-bot-agent")

    _agents: Dict[str, _McpAgent] = {}

    def _agent_for(scope_id: str) -> _McpAgent:
        agent = _agents.get(scope_id)
        if agent is None:
            agent = _McpAgent()
            _agents[scope_id] = agent
        return agent

    @app.list_tools()
    async def list_tools() -> ListToolsResult:
        agent = _agent_for("default")
        return ListToolsResult(tools=agent.schemas())

    @app.call_tool()
    async def call_tool(request: CallToolRequest) -> CallToolResult:
        name = request.name
        arguments = dict(request.arguments or {})
        scope_id = str(arguments.pop("_scope_id", "default") or "default")
        agent = _agent_for(scope_id)

        try:
            result = agent.call_tool(name, arguments)
        except StoreError as exc:
            result = {"ok": False, "error": f"{getattr(exc, 'reason', type(exc).__name__)}: {exc}"}
        except Exception as exc:  # noqa: BLE001 — never crash an MCP call
            logger.exception("MCP tool %s failed", name)
            result = {"ok": False, "error": f"internal_error: {type(exc).__name__}: {exc}"}

        ok = result.get("ok", False)
        text = json.dumps(result, ensure_ascii=False, default=str)
        return CallToolResult(
            content=[TextContent(type="text", text=text)],
            isError=not ok,
        )

    return app


# --------------------------------------------------------------------------- #
# stdio entry point
# --------------------------------------------------------------------------- #

async def _amain(symbol: str, timeframe: str, bars: int) -> None:
    app = create_server()
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options(),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="MSNR Trading Bot — MCP server for agent chart tools")
    parser.add_argument("--symbol", default="XAUUSDm", help="Broker symbol for this session")
    parser.add_argument("--timeframe", default="M15", help="Default chart timeframe")
    parser.add_argument("--bars", type=int, default=180, help="Default bars per view")
    args = parser.parse_args()

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    try:
        asyncio.run(_amain(args.symbol, args.timeframe, args.bars))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
