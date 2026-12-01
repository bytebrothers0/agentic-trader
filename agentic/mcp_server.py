"""agentic/mcp_server.py — expose the trading bot's agent tools as an MCP server.

Wraps :class:`agentic.tools.ToolRegistry` so any MCP-compatible AI agent
(Claude Desktop, Cursor, etc.) can call the bot's chart tools over stdio:

  * render / candle_lookup / set_thesis / add_note / propose_trade
  * chart_control (observe, config, move_to, zoom_at_point, fit_region, reset_view)
  * draw_line / draw_box / remove_drawing / set_drawing_lock / clear_drawings

Run the FastAPI backend first (``python server.py``), then start this server:

    python -m agentic.mcp_server --headed-browser --base-url http://localhost:8000/static

With ``--headed-browser`` a real headed Playwright window opens showing the chart,
so the human can watch the agent draw lines, zoom, and move the viewport in
real time. Without it, chart-interactive tools degrade to ``chart_unavailable``
(the same behavior autonomous background runs already have).

Configure as an MCP stdio server (e.g. Claude Desktop):

    "mcpServers": {
      "trading-bot": {
        "command": ["python", "-m", "agentic.mcp_server"],
        "args": ["--headed-browser", "--base-url", "http://localhost:8000/static"],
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
from agentic.renderer import DEFAULT_RENDER_DIR, Renderer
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
# The headed Playwright browser is a shared singleton across connections so
# every agent session sees the same chart window.
# --------------------------------------------------------------------------- #

class _McpAgent:
    """Holds the per-connection store/feed/renderer/registry and runs tools."""

    _shared_browser: Optional[Any] = None  # set by _connect_browser_once

    def __init__(self, symbol: str = "XAUUSDm", timeframe: str = "M15", bars: int = 180):
        self.symbol = symbol
        self._clock = _utcnow
        self._store = ContextStore(symbol=symbol, state_dir=None, clock=self._clock)
        self._store.set_view(timeframe=timeframe, bars=bars)
        self._feed = Feed()
        self._renderer = Renderer(clock=self._clock, out_dir=DEFAULT_RENDER_DIR)
        self._registry: Optional[ToolRegistry] = None
        self._chart_action: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None

    @classmethod
    async def _connect_browser_once(cls, base_url: str, headed: bool) -> Optional[Any]:
        """Launch (or reuse) a headed Playwright browser on the chart frontend.

        Returns the Playwright page, or None if launch failed.
        """
        if cls._shared_browser is not None:
            return cls._shared_browser
        try:
            from playwright.async_api import async_playwright

            playwright = await async_playwright().start()
            browser = await playwright.chromium.launch(headless=not headed)
            page = await browser.new_page()
            await page.goto(base_url, wait_until="networkidle")
            # Wait for the chart's action entry point to be defined.
            await page.wait_for_function(
                "window.__agentExecuteChartAction !== undefined", timeout=30000
            )
            cls._shared_browser = page
            logger.info("Headed Playwright browser connected to %s", base_url)
            return page
        except Exception as exc:  # noqa: BLE001 — chart actions degrade gracefully
            logger.warning("Could not launch headed browser: %s", exc)
            cls._shared_browser = None
            return None

    @classmethod
    async def close_shared_browser(cls) -> None:
        page = cls._shared_browser
        if page is None:
            return
        try:
            await page.context.browser.close()
        except Exception:  # noqa: BLE001
            pass
        cls._shared_browser = None

    def _chart_action_callback(self, page: Any) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
        """Build the ToolRegistry chart_action callback backed by Playwright."""

        async def _call(action: Dict[str, Any]) -> Dict[str, Any]:
            try:
                result = await page.evaluate("window.__agentExecuteChartAction", action)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Playwright chart action failed")
                return {
                    "ok": False,
                    "error": f"browser_error: {type(exc).__name__}: {exc}",
                    "result": {},
                    "view_id": "",
                }
            if not isinstance(result, dict):
                return {"ok": False, "error": "browser returned non-object", "result": {}}
            return result

        return _call

    def _registry_or_build(self, page: Optional[Any]) -> ToolRegistry:
        if self._registry is None:
            chart_action = None
            if page is not None:
                chart_action = self._chart_action_callback(page)
            self._registry = ToolRegistry(
                self._store,
                self._feed,
                self._renderer,
                clock=self._clock,
                chart_action=chart_action,
                chart_view_id="",
            )
        return self._registry

    def schemas(self, page: Optional[Any]) -> list[Tool]:
        registry = self._registry_or_build(page)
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

    def call_tool(self, name: str, arguments: Dict[str, Any], page: Optional[Any]) -> Dict[str, Any]:
        registry = self._registry_or_build(page)
        call = ToolCall(call_id=f"mcp-{name}", name=name, arguments=arguments or {})
        result: ToolResult = registry.execute(call)
        return {
            "ok": result.ok,
            "name": result.name,
            "call_id": result.call_id,
            **({"result": result.result} if result.ok else {}),
            **({"error": result.error} if result.error else {}),
        }

    def panel(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "view": self._store.data.view.to_dict(),
            "thesis": self._store.data.thesis.to_dict(),
            "proposals": [p.to_dict() for p in self._store.data.proposals],
            "drawings": [d.to_dict() for d in self._store.data.drawings],
        }


# --------------------------------------------------------------------------- #
# MCP server
# --------------------------------------------------------------------------- #

class _McpServer:
    """MCP stdio server with an optional shared headed Playwright browser."""

    def __init__(self, base_url: str, headed: bool):
        self.base_url = base_url
        self.headed = headed
        self.page: Optional[Any] = None
        self.app = Server("trading-bot-agent")
        self._agents: Dict[str, _McpAgent] = {}
        self._browser_ready = False
        self._register_handlers()

    def _agent_for(self, scope_id: str) -> _McpAgent:
        agent = self._agents.get(scope_id)
        if agent is None:
            agent = _McpAgent()
            self._agents[scope_id] = agent
        return agent

    def _register_handlers(self) -> None:
        app = self.app

        @app.list_tools()
        async def list_tools() -> ListToolsResult:
            agent = self._agent_for("default")
            return ListToolsResult(tools=agent.schemas(self.page))

        @app.call_tool()
        async def call_tool(request: CallToolRequest) -> CallToolResult:
            name = request.name
            arguments = dict(request.arguments or {})
            scope_id = str(arguments.pop("_scope_id", "default") or "default")
            agent = self._agent_for(scope_id)

            try:
                result = agent.call_tool(name, arguments, self.page)
            except StoreError as exc:
                result = {
                    "ok": False,
                    "error": f"{getattr(exc, 'reason', type(exc).__name__)}: {exc}",
                }
            except Exception as exc:  # noqa: BLE001 — never crash an MCP call
                logger.exception("MCP tool %s failed", name)
                result = {
                    "ok": False,
                    "error": f"internal_error: {type(exc).__name__}: {exc}",
                }

            ok = result.get("ok", False)
            text = json.dumps(result, ensure_ascii=False, default=str)
            return CallToolResult(
                content=[TextContent(type="text", text=text)],
                isError=not ok,
            )

    async def start_browser(self) -> None:
        if self.headed:
            self.page = await _McpAgent._connect_browser_once(self.base_url, self.headed)
            self._browser_ready = self.page is not None
        else:
            self._browser_ready = True

    async def stop_browser(self) -> None:
        await _McpAgent.close_shared_browser()
        self.page = None
        self._browser_ready = False


async def _amain(symbol: str, timeframe: str, bars: int, base_url: str, headed: bool) -> None:
    mcp = _McpServer(base_url, headed)
    await mcp.start_browser()
    try:
        async with stdio_server() as (read_stream, write_stream):
            await mcp.app.run(
                read_stream,
                write_stream,
                mcp.app.create_initialization_options(),
            )
    finally:
        await mcp.stop_browser()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="MSNR Trading Bot — MCP server for agent chart tools"
    )
    parser.add_argument("--symbol", default="XAUUSDm", help="Broker symbol for this session")
    parser.add_argument("--timeframe", default="M15", help="Default chart timeframe")
    parser.add_argument("--bars", type=int, default=180, help="Default bars per view")
    parser.add_argument(
        "--base-url",
        default="http://localhost:8000/agenticdashboard",
        help="URL of the agentic chart dashboard page (has __agentExecuteChartAction)",
    )
    parser.add_argument(
        "--headed-browser",
        action="store_true",
        help="Launch a headed Playwright browser so the human can watch the agent",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    try:
        asyncio.run(_amain(args.symbol, args.timeframe, args.bars, args.base_url, args.headed_browser))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
