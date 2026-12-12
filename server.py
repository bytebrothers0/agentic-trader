"""
server.py — MSNR TradingView-Style Interactive Web Engine API

FastAPI backend serving:
  - Live MT5 OHLCV bar data formatted for TradingView Lightweight Charts
  - On-demand MSNR indicator calculations (S/R, OCL, QM, Apex, Freshness)
  - Static interactive TradingView web frontend
"""

from __future__ import annotations

import os
import asyncio
import json
import threading
from typing import Callable, Optional, Tuple
from fastapi import FastAPI, Query, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
import pandas as pd
import numpy as np

from config.settings import (
    INSTRUMENTS, INDICATORS_ENABLED, TS_ENABLED,
    SR_ENABLED, QM_ENABLED, OCL_ENABLED, APEX_ENABLED, IDM_ENABLED,
    BOS_ENABLED, BOS_SWING_LENGTH,
    BOS_INTERNAL_LENGTH, BOS_SHOW_INTERNAL, FVG_ENABLED, IFVG_ENABLED,
    FVG_MIN_ATR_MULT, IFVG_MAX_GAP_BARS, IFVG_MIN_OVERLAP_FRAC,
    FVG_CONTEXT_BARS,
    BOS_SWING_TOL_ATR, OB_ENABLED, OB_SWING_LENGTH, OB_SHOW_LAST,
    OB_CONTEXT_BARS,
    OB_USE_BODY, OB_REQUIRE_FVG, OB_REQUIRE_SWEEP, OB_DISPLACEMENT_MULT,
    OB_MARK_DECISIONAL,
    TS_MIN_WICK_BODY_FRAC, TS_MIN_WICK_RANGE_FRAC, TS_MAX_BETWEEN,
    TL_ENABLED, TL_PIVOT_LENGTH, TL_PIVOT_WINDOWS, TL_SLOPE_MULT, TL_MAX_LINES,
    TL_CONTEXT_BARS,
    TL_RETEST_BARS, TL_BODY_PIVOTS, TL_REQUIRE_ENGULFING,
    TL_SKIP_GAP_ANCHORS, TL_GAP_ATR_MULT, TL_TOL_ATR,
    TL_CHANNEL_PARALLEL_ATR, TL_SWEEP_ATR,
    IDM_SWING_LENGTH, IDM_SHOW_INTERNAL, IDM_MAX_PER_SIDE, IDM_ATR_PERIOD,
    IDM_TWO_CANDLE_RULE,
    IDM_REF_CANDLE_RULE, IDM_REF_MAX_BARS,
    LUAP_SMC_ENABLED, LUAP_SMC_MAX_PER_SIDE, LUAP_SMC_MAX_RANGES,
    LUAP_SMC_PART_PULLBACK, LUAP_SMC_PART_IDM, LUAP_SMC_PART_STRUCTURE,
    LUAP_SMC_PART_ORDERFLOW, LUAP_SMC_PART_ORDERBLOCK,
    LUAP_SMC_PART_ENG_LQD, LUAP_SMC_PART_EXTREME_POI,
    LUAP_SMC_PART_MAJOR_MINOR, LUAP_SMC_PART_PROTECTED_WEAK,
    LUAP_SMC_ELAPSED_SWING_MINUTES, LUAP_SMC_SWING_MIN_BARS,
    LUAP_SMC_TF_SWING_PRESETS,
    LIQ_ENABLED, LIQ_SWING_LENGTH, LIQ_EQ_TOL_ATR, LIQ_EQ_MAX_BARS,
    LIQ_MIN_TOUCHES, LIQ_MAX_PER_SIDE,
    CRT_ENABLED, CRT_MIN_RANGE_ATR, CRT_MIN_SWEEP_ATR, CRT_MIN_CLOSE_BACK_ATR,
    CRT_MAX_INSIDE_BARS, CRT_REQUIRE_DIRECTIONAL_ANCHOR,
    CRT_MAX_PER_SIDE, CRT_MAX_LIVE_PER_SIDE, CRT_ATR_PERIOD,
    AGENT_ENABLED, AGENT_MODE, AGENT_MODEL, AGENT_SYMBOL, AGENT_TIMEFRAME,
    AGENT_BARS, AGENT_POLL_S, AGENT_API_BASE, AGENT_API_KEY_ENV,
    AGENT_MAX_TOKENS, AGENT_TEMPERATURE, AGENT_HTTP_TIMEOUT_S,
    AGENT_HTTP_USER_AGENT, AGENT_STATE_DIR, AGENT_RENDER_DIR,
    STRATEGY_DIR, STRATEGY_ACTIVE,
)
from agent_service import AgentConfig, AgentService
from agentic._time import as_aware
from agentic.llm import DEFAULT_MODEL as AGENT_DEFAULT_MODEL
from agentic.store import MAX_OFFSET, MIN_BARS

# The vision agent's screenshot limit is deliberately small, but the web chart
# needs hundreds of bars for its normal timeframe windows.
MAX_CANDLE_BARS = 2000
from data.mt5_loader import InsufficientHistory, MT5DataLoader
from indicators.ts_detector import TSDetector, TSState
from indicators.crt_detector import CRTDetector
from indicators.idm_detector import IDMDetector
from indicators.luap_smc_detector import LuapSMCSuite, LuapLevelType
from indicators.liquidity_detector import LiquidityDetector
from indicators.bos_detector import BOSDetector
from indicators.fvg_detector import FVGDetector
from indicators.ob_detector import OBDetector
from indicators.trendline_detector import TLDetector
from indicators.candle_analyzer import CandleAnalyzer, LevelType, LevelState
from indicators.freshness_tracker import FreshnessTracker
from indicators.ocl_detector import OCLDetector
from indicators.qm_detector import QMDetector
from indicators.apex_detector import ApexDetector
from execution.risk_manager import RiskManager, PositionPlan, AccountMetrics, BiasDirection
from execution.order_manager import OrderManager, LivePosition

app = FastAPI(title="MSNR TradingView Engine", version="1.0.0")

# AI humanised trader (Grok + Tavily, propose-only). Mounted if available.
try:
    from ai_agent.api import router as ai_router
    app.include_router(ai_router)
except Exception as _ai_err:
    print(f"AI router not mounted: {_ai_err}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global data loader cache
loader_instances = {}


def get_loader(symbol: str) -> MT5DataLoader:
    clean_sym = symbol.upper().strip()
    if clean_sym not in loader_instances:
        loader_instances[clean_sym] = MT5DataLoader(symbol=clean_sym)
    return loader_instances[clean_sym]


# Agentic chart agent (propose-only). Built lazily and started only by the
# startup hook when AGENT_ENABLED is true. The store's own agent.enabled gate is
# the runtime switch the panel toggles — see config/settings.py's AGENT block.
_agent_service = None
_agent_service_lock = threading.Lock()


def _resolve_agent_connection(
    mode: str,
    model: str,
    api_base: str,
    api_key_env: str,
    *,
    resolver: Optional[Callable[[], Tuple[str, str, str, str]]] = None,
) -> Tuple[str, str, str, str]:
    """Merge the agent's connection settings with the shared provider (phase 6c).

    Pure and side-effect free. Returns ``(provider, model, api_base,
    api_key_env)``, where ``provider`` is ``""`` in mock mode and the resolved
    provider name otherwise (for one log line, never a key).

    In **mock** mode this is a passthrough: the three placeholders are returned
    unchanged and the shared provider is never imported or consulted. In **live**
    mode each *empty* setting inherits its value from ``resolver()`` (by default
    ``ai_agent.config.resolve_provider`` — the single shared OpenAI-compatible
    gateway the ``/api/ai`` routes already use), while each *non-empty* setting pins just that
    field, independently of the others.

    A resolution failure is a hard error in live mode. The old best-effort
    ``except`` left the connection half-built, so the transport later failed with
    a misleading relative-URL or missing-``OPENAI_API_KEY`` message that hid the
    real cause; raising a clear ``RuntimeError`` here names it instead.

    A blank ``api_key_env`` after the merge is **valid** — it means a keyless
    endpoint (a blank ``OPENAI_COMPATIBLE_API_KEY`` resolves to
    ``key_env=""``), so only ``model`` and ``api_base`` are required to be
    non-empty. A non-blank value is equally valid: it names the env var whose value
    the transport sends as ``Authorization: Bearer``.
    """
    if str(mode or "").strip().lower() != "live":
        return "", model, api_base, api_key_env
    resolve = resolver
    if resolve is None:
        # Lazy: only live mode needs the shared provider, and import time must not.
        from ai_agent.config import resolve_provider as resolve
    try:
        provider, base, mdl, key_env = resolve()
    except Exception as exc:  # noqa: BLE001 — re-raised with the real cause
        raise RuntimeError(
            "agent live mode could not resolve the shared OpenAI-compatible gateway "
            f"(ai_agent.config.resolve_provider): {type(exc).__name__}: {exc}"
        ) from exc
    model = model or mdl
    api_base = api_base or base
    api_key_env = api_key_env or key_env
    # ``model`` and ``api_base`` are always required; ``api_key_env`` may stay
    # blank, which means a **keyless** endpoint (``resolve_provider`` returns
    # ``""`` for a keyless gateway, and the transport then sends no
    # ``Authorization`` header), or name a set variable for a keyed endpoint. A
    # blank key variable is therefore a valid configuration, not an incomplete one.
    missing = [
        name
        for name, value in (
            ("AGENT_MODEL", model),
            ("AGENT_API_BASE", api_base),
        )
        if not str(value or "").strip()
    ]
    if missing:
        raise RuntimeError(
            "agent live mode has an incomplete connection after provider "
            f"resolution: {', '.join(missing)} empty (pin it, or fix the shared "
            "OPENAI_COMPATIBLE_* configuration)"
        )
    return provider, model, api_base, api_key_env


def get_agent_service() -> AgentService:
    """The process-wide agent service, built once.

    Guarded by a module lock: two concurrent first requests must not each build
    a service (which would spawn two watchdog threads over two stores).

    In **live** mode the connection settings default to empty strings, which mean
    "inherit the shared provider" — the single shared OpenAI-compatible gateway the
    ``/api/ai`` routes already use from the local ``.env``, so the agent
    needs no secret of its own. The provider is resolved lazily by
    :func:`_resolve_agent_connection`, which imports ``ai_agent.config`` inside
    that call: ``server`` imports ``ai_agent.api`` (and so ``ai_agent.config``) at
    module scope for the ``/api/ai`` routes, but this path stays off it until a
    live agent is actually built. A non-empty setting pins just that field.

    In **mock** mode nothing is resolved and the (empty) placeholders pass
    straight through; ``model`` still falls back to the default vision model so the
    panel and status never display a blank model name.
    """
    global _agent_service
    if _agent_service is None:
        with _agent_service_lock:
            if _agent_service is None:
                model, api_base, api_key_env = AGENT_MODEL, AGENT_API_BASE, AGENT_API_KEY_ENV
                if str(AGENT_MODE or "").strip().lower() == "live":
                    provider, model, api_base, api_key_env = _resolve_agent_connection(
                        AGENT_MODE, model, api_base, api_key_env
                    )
                    # One line; never the key.
                    print(
                        f"[agent] live mode: provider={provider} "
                        f"model={model} base={api_base}"
                    )
                # Mock mode resolves nothing, leaving model empty; the panel and
                # status show this, so fall back to the default for display.
                model = model or AGENT_DEFAULT_MODEL
                config = AgentConfig(
                    symbol=AGENT_SYMBOL,
                    timeframe=AGENT_TIMEFRAME,
                    bars=int(AGENT_BARS),
                    mode=AGENT_MODE,
                    model=model,
                    api_base=api_base,
                    api_key_env=api_key_env,
                    max_tokens=int(AGENT_MAX_TOKENS),
                    temperature=float(AGENT_TEMPERATURE),
                    poll_s=float(AGENT_POLL_S),
                    http_timeout_s=float(AGENT_HTTP_TIMEOUT_S),
                    http_user_agent=AGENT_HTTP_USER_AGENT,
                    state_dir=(AGENT_STATE_DIR or None),
                    out_dir=(AGENT_RENDER_DIR or None),
                    strategy_dir=STRATEGY_DIR,
                    strategy_name=STRATEGY_ACTIVE,
                )
                _agent_service = AgentService(config)
    return _agent_service


@app.on_event("startup")
def _start_agent_service():
    """Autostart the watchdog + loop when AGENT_ENABLED is true.

    Swallows every error — a missing API key or an unreachable MT5 must never
    stop the server from starting.
    """
    if not AGENT_ENABLED:
        return
    try:
        get_agent_service().start()
    except Exception as exc:  # noqa: BLE001 — startup must not fail on the agent
        print(f"Agent service not started: {exc}")


def sr_render_levels(base_levels):
    """Return every drawable S/R level, with role-flips replacing their source.

    Gap levels remain hidden zones. A broken level with an SBR/RBS successor
    is represented by that successor, which carries the source's origin into
    the render payload. Do not retire touched levels or cluster nearby prices:
    the agent needs to see the detected history and distinct nearby levels.
    """
    flipped_sources = {
        id(c.derived_from) for c in base_levels if c.derived_from is not None
    }
    kept = [
        lv for lv in base_levels
        if not lv.is_gap
        and id(lv) not in flipped_sources
    ]
    return sorted(kept, key=lambda x: (x.candle_index, x.price))


@app.get("/health")
def health():
    """Liveness probe — answers before the terminal, no MT5 in the path.

    Anything polling ``GET /health`` (monitors, scripts, the browser) gets a
    cheap 200 instead of a 404; deep health surfaces live in ``/api/account``
    and the agent panel routes.
    """
    return {"ok": True, "status": "alive"}


@app.get("/api/symbols")
def get_symbols():
    """Return all available MT5 broker symbols."""
    try:
        loader = get_loader("XAUUSD")
        symbols = loader.get_available_symbols()
        # Sort symbols with Gold and major Forex pairs first
        priority_prefixes = ["XAU", "GOLD", "BTC", "EUR", "GBP", "USD", "AUD", "NZD", "CAD", "CHF"]
        
        def sort_key(s):
            for i, p in enumerate(priority_prefixes):
                if s.upper().startswith(p):
                    return (i, s)
            return (len(priority_prefixes), s)

        sorted_syms = sorted(symbols, key=sort_key)
        return {"symbols": sorted_syms}
    except Exception as e:
        return {"symbols": ["XAUUSDm", "USDJPYm", "EURUSDm", "GBPUSDm", "BTCUSDm"]}


def _finite_float(value, default: float = 0.0) -> float:
    """Return a JSON-safe finite float: NaN/inf/None become ``default``."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    import math
    if not math.isfinite(v):
        return default
    return v


def _finite_int(value, default: int = 0) -> int:
    """Return a JSON-safe finite int: NaN/inf/None become ``default``."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    import math
    if not math.isfinite(f):
        return default
    try:
        return int(f)
    except (TypeError, ValueError, OverflowError):
        return default


@app.get("/api/candles")
def get_candles(
    symbol: str = Query("XAUUSD"),
    timeframe: str = Query("D1"),
    bars: int = Query(300, ge=MIN_BARS, le=MAX_CANDLE_BARS),
    offset: int = Query(0, ge=0, le=MAX_OFFSET),
):
    """
    Fetch OHLCV candles formatted for TradingView Lightweight Charts:
    [{time: 1787529600, open: ..., high: ..., low: ..., close: ..., volume: ...}]

    ``offset`` (bars) skips back from the newest bar before the window begins —
    the same offset the agent's ``view.offset`` uses to render a past window.
    ``offset=0`` is the latest window and is unchanged from before.

    All numeric values are sanitized so NaN/inf never reach the chart (Lightweight
    Charts throws ``Value is null`` when `setData()` receives non-finite values).
    """
    try:
        loader = get_loader(symbol)
        df = loader.fetch_timeframe(timeframe.upper(), count=bars, start=offset)

        candles = []
        for idx, row in df.iterrows():
            candles.append({
                "time": _finite_int(row["time"]),
                "open": _finite_float(row["open"]),
                "high": _finite_float(row["high"]),
                "low": _finite_float(row["low"]),
                "close": _finite_float(row["close"]),
                "volume": _finite_float(row["volume"]),
            })

        return {
            "symbol": loader.resolved_symbol,
            "timeframe": timeframe.upper(),
            "count": len(candles),
            "offset": offset,
            "candles": candles,
        }
    except InsufficientHistory as e:
        # A window the feed does not hold is the client's request to fix, not a
        # server bug: 422, not the blanket 500.
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/indicators")
def get_indicators(
    symbol: str = Query("XAUUSD"),
    timeframe: str = Query("D1"),
    bars: int = Query(300, ge=MIN_BARS, le=MAX_CANDLE_BARS),
    offset: int = Query(0, ge=0, le=MAX_OFFSET),
    show_sr: bool = Query(True),
    freshness_filter: str = Query("all"),  # 'all', 'fresh_only', 'unfresh_only'
    show_ocl: bool = Query(True),
    show_qm: bool = Query(True),
    show_apex: bool = Query(True),
    show_ts: bool = Query(True),
    show_idm: bool = Query(True),
    show_bos: bool = Query(True),
    show_fvg: bool = Query(True),
    show_ifvg: bool = Query(True),
    show_ob: bool = Query(True),
    show_tl: bool = Query(True),
    show_liq: bool = Query(True),
    show_crt: bool = Query(True),
    show_luap_smc: bool = Query(True),
):
    """
    Compute MSNR indicators on live MT5 data and return structured levels.
    DISABLED: returns empty payload while INDICATORS_ENABLED is False.
    """
    sr_on = (INDICATORS_ENABLED or SR_ENABLED) and show_sr
    qm_on = (INDICATORS_ENABLED or QM_ENABLED) and show_qm
    ocl_on = (INDICATORS_ENABLED or OCL_ENABLED) and show_ocl
    apex_on = (INDICATORS_ENABLED or APEX_ENABLED) and show_apex
    legacy_on = ocl_on or apex_on
    idm_on = IDM_ENABLED and show_idm
    bos_on = BOS_ENABLED and show_bos
    fvg_on = FVG_ENABLED and show_fvg
    ifvg_on = IFVG_ENABLED and show_ifvg
    ob_on = OB_ENABLED and show_ob
    tl_on = TL_ENABLED and show_tl
    liq_on = LIQ_ENABLED and show_liq
    crt_on = CRT_ENABLED and show_crt
    luap_smc_on = LUAP_SMC_ENABLED and show_luap_smc
    # Unified Luap logic on every timeframe: one combined IDM source
    # (reference-candle + BOS/pre-break union) under one sequential
    # multi-verification gate. BOS swing uses the per-timeframe preset
    # from the offline sweep (LUAP_SMC_TF_SWING_PRESETS in settings);
    # unlisted timeframes fall back to elapsed-time scaling (~48h in
    # bars, floored/capped by the fetched window).
    _tf_minutes = {
        "MN1": 43200, "MN": 43200, "W1": 10080, "D1": 1440,
        "H4": 240, "H2": 120, "H1": 60, "M45": 45, "M30": 30,
        "M15": 15, "M5": 5, "M3": 3, "M1": 1,
    }
    _tf_key = timeframe.upper()
    _preset_swing = LUAP_SMC_TF_SWING_PRESETS.get(_tf_key)
    if _preset_swing is not None:
        luap_bos_swing_length = max(
            3, min(int(_preset_swing), max(3, int(bars) // 4))
        )
    else:
        _elapsed_swing = max(
            1, round(LUAP_SMC_ELAPSED_SWING_MINUTES / _tf_minutes.get(_tf_key, 60))
        )
        luap_bos_swing_length = max(
            LUAP_SMC_SWING_MIN_BARS,
            min(_elapsed_swing, max(LUAP_SMC_SWING_MIN_BARS, int(bars) // 4)),
        )
    luap_idm_swing_length = 3
    if (not (TS_ENABLED and show_ts) and not crt_on and not sr_on
            and not qm_on and not legacy_on and not idm_on and not bos_on
            and not fvg_on and not ifvg_on and not ob_on and not tl_on and not liq_on
            and not luap_smc_on):
        try:
            loader = get_loader(symbol)
            sym = loader.resolved_symbol
        except Exception:
            sym = symbol
        return {
            "symbol": sym,
            "timeframe": timeframe.upper(),
            "offset": offset,
            "current_price": 0.0,
            "price_basis": "live" if offset == 0 else "window_end",
            "total_levels": 0,
            "levels": [],
            "disabled": True,
            "message": "Indicators disabled — awaiting new strategy.",
        }
    try:
        loader = get_loader(symbol)
        # Every indicator starts from the requested window. Only OB/BRKR and
        # trendlines optionally inspect additional history, ending at the same
        # offset. A missing context falls back without invalidating the chart.
        df = loader.fetch_timeframe(timeframe.upper(), count=bars, start=offset)
        
        current_price = float(df["close"].iloc[-1])
        times_unix = df["time"].values

        context_cache = {}

        def _context_frame(context_bars: int):
            context_bars = max(int(bars), int(context_bars))
            if context_bars not in context_cache:
                if context_bars == int(bars):
                    context_cache[context_bars] = df
                else:
                    try:
                        context_cache[context_bars] = loader.fetch_timeframe(
                            timeframe.upper(), count=context_bars, start=offset
                        )
                    except InsufficientHistory:
                        context_cache[context_bars] = df
            return context_cache[context_bars]

        # ATR(14), Wilder smoothing — the agent's volatility unit for stops,
        # sizing and "distance in ATR" lookups. Surfaced here so the read-only
        # feed can normalise risk without a second round-trip.
        _prev_close = df["close"].shift(1)
        _tr = pd.concat([
            df["high"] - df["low"],
            (df["high"] - _prev_close).abs(),
            (df["low"] - _prev_close).abs(),
        ], axis=1).max(axis=1)
        atr14 = float(_tr.ewm(alpha=1.0 / 14, min_periods=1, adjust=False).mean().iloc[-1])

        levels_data = []

        def _end_time(candle_idx: Optional[int]):
            """Map a detector iloc end-index to unix time (None = still active)."""
            if candle_idx is None:
                return None
            i = min(max(int(candle_idx), 0), len(times_unix) - 1)
            return int(times_unix[i])

        def _sweep_desc(ob) -> str:
            """Sweep-family tag: " (TS/classic)" / " (FS)" — the family
            and (for TS) the detector variant ride in the level desc so
            the agent can grade OB confluence without a second lookup."""
            if not ob.sweep_class:
                return ""
            tag = ob.sweep_class
            if ob.sweep_variant:
                tag += f"/{ob.sweep_variant}"
            if ob.sweep_price is not None:
                tag += f" @{ob.sweep_price:.3f}"
            return f" ({tag})"

        # 1. Base S/R, SBR, RBS (enabled via SR_ENABLED for the new strategy)
        if sr_on:
            analyzer = CandleAnalyzer(df)
            base_levels = analyzer.detect_all()
            tracker = FreshnessTracker(df)
            base_levels = tracker.update(base_levels)
            renderable = sr_render_levels(base_levels)

            for lvl in renderable:
                # Apply freshness filter
                if freshness_filter == "fresh_only" and lvl.state != LevelState.FRESH:
                    continue
                if freshness_filter == "unfresh_only" and lvl.state != LevelState.UNFRESH:
                    continue

                # A role-flip's visible story starts at the original S/R
                # formation and reaches the candle that broke it.
                source = lvl.derived_from
                t_idx = min(
                    source.candle_index if source is not None else lvl.candle_index,
                    len(times_unix) - 1,
                )
                time_val = int(times_unix[t_idx])

                # Zone life-cycle end: broken -> break bar, touched -> touch bar.
                if lvl.state == LevelState.BROKEN:
                    end_idx, end_kind = lvl.break_candle_index, "broken"
                elif lvl.state == LevelState.UNFRESH:
                    end_idx, end_kind = lvl.first_touch_index, "mitigated"
                else:
                    end_idx, end_kind = None, "active"

                levels_data.append({
                    "category": "sr",
                    "type": lvl.level_type.value.upper(),
                    "price": round(lvl.price, 3),
                    "state": lvl.state.value.upper(),
                    "time": time_val,
                    "candle_index": lvl.candle_index,
                    "break_time": int(times_unix[min(lvl.candle_index, len(times_unix) - 1)])
                    if source is not None else None,
                    "end_time": _end_time(end_idx),
                    "end_kind": end_kind,
                    "desc": f"{lvl.level_type.value.upper()} ({lvl.state.value})"
                })

        # 2. OCL (runs independently on the requested chart timeframe)
        if ocl_on:
            ocl_det = OCLDetector(df, timeframe=timeframe.upper())
            ocls = ocl_det.detect_all()
            for ocl in ocls:
                t_idx = min(ocl.candle_index_1, len(times_unix) - 1)
                levels_data.append({
                    "category": "ocl",
                    "type": ocl.ocl_type.value.upper(),
                    "price": round(ocl.price, 3),
                    "state": ocl.state.value.upper(),
                    "time": int(times_unix[t_idx]),
                    "box_high": round(ocl.box_high, 3),
                    "box_low": round(ocl.box_low, 3),
                    "end_time": _end_time(ocl.end_candle_index),
                    "end_kind": ocl.end_kind,
                    "desc": f"OCL: {ocl.ocl_type.value.upper()}"
                })

        # 3. Quasimodo (enabled via QM_ENABLED for the new strategy)
        if qm_on:
            analyzer = CandleAnalyzer(df)
            base_levels = analyzer.detect_all()
            qm_det = QMDetector(df, base_levels)
            qms = qm_det.detect_all()
            for qm in qms:
                # Ray starts at formation (origin candle = left shoulder),
                # not at the later break candle.
                t_idx = min(qm.origin_candle_index, len(times_unix) - 1)
                levels_data.append({
                    "category": "qm",
                    "type": f"{qm.qm_type.value.upper()} ({qm.direction.value.upper()})",
                    "price": round(qm.price, 3),
                    "state": qm.state.value.upper(),
                    "time": int(times_unix[t_idx]),
                    # Where the level was broken the SECOND time (the QM birth
                    # candle): the render's story arc is origin -> this bar
                    # (+5 bars right), per the operator's span rule.
                    "break_time": int(times_unix[min(qm.break_candle_index, len(times_unix) - 1)]),
                    "box_high": round(qm.box_high, 3),
                    "box_low": round(qm.box_low, 3),
                    "end_time": _end_time(qm.end_candle_index),
                    "end_kind": qm.end_kind,
                    "desc": f"QM: {qm.qm_type.value.upper()} {qm.direction.value.upper()}"
                })

        # 4. Apex & IAB (runs independently on the requested chart timeframe)
        if apex_on:
            apex_det = ApexDetector(df, timeframe=timeframe.upper())
            apexes = apex_det.detect_all()
            for apex in apexes:
                t_idx = min(apex.candle_index, len(times_unix) - 1)
                levels_data.append({
                    "category": "apex",
                    "type": str(apex.apex_type.value.upper()),
                    "price": float(round(apex.price, 3)),
                    "state": apex.state.value.upper(),
                    "is_external": bool(apex.is_external),
                    "time": int(times_unix[t_idx]),
                    "end_time": _end_time(apex.end_candle_index),
                    "end_kind": apex.end_kind,
                    "desc": f"{'EXTERNAL' if bool(apex.is_external) else 'INTERNAL'} {apex.apex_type.value.upper()}"
                })

        # 5. Turtle Soup (TS) — the full CRT variant taxonomy: the anchor
        # candle is the range, the manipulation candle sweeps one boundary
        # within TS_MAX_BETWEEN bars and its body closes back inside.
        # Variants: two_candle / classic / inside_bar /
        # multiple_inside_bar / multiple_candle. Invalidation = a LATER bar
        # body-closing through the swept boundary (terminal).
        if TS_ENABLED and show_ts:
            ts_det = TSDetector(
                df,
                min_wick_body_frac=TS_MIN_WICK_BODY_FRAC,
                min_wick_range_frac=TS_MIN_WICK_RANGE_FRAC,
                max_between=TS_MAX_BETWEEN,
            )
            ts_levels = list(ts_det.detect_all())
            for ts in ts_levels:
                t_idx = min(ts.candle_index, len(times_unix) - 1)
                s_idx = min(ts.sweep_candle_index, len(times_unix) - 1)
                invalidated = ts.state is TSState.INVALIDATED
                levels_data.append({
                    "category": "ts",
                    "type": f"{ts.ts_type.value.upper()} ({ts.direction.value.upper()})",
                    "price": round(ts.price, 3),
                    "state": "INVALIDATED" if invalidated else "FRESH",
                    "time": int(times_unix[t_idx]),
                    "start_time": int(times_unix[s_idx]),
                    "end_time": (int(times_unix[ts.invalidated_candle_index])
                                 if ts.invalidated_candle_index is not None
                                 else None),
                    "end_kind": "invalidated" if invalidated else "active",
                    "sweep_amount": round(ts.sweep_amount, 3),
                    "variant": ts.variant.value,
                    "inside_bars": ts.inside_bars,
                    "desc": (
                        f"TS: {ts.ts_type.value.upper()} {ts.direction.value.upper()}"
                        f" ({ts.variant.value}"
                        + (f" x{ts.inside_bars}"
                           if ts.inside_bars else "") + ")"
                    ),
                })

        # 5b. CRT (Candle Range Theory): an anchor candle defines the range
        # (CRH/CRL), a later candle sweeps one boundary and closes back inside,
        # and the projection targets the OPPOSITE boundary. CLASSIC = the strict
        # 3-candle A-M-D sequence; INSIDE_BAR = the accumulation nests inside
        # bars inside the anchor. The drawn ray is the swept boundary (the level
        # price); the far boundary rides along as `target`.
        if crt_on:
            crt_det = CRTDetector(
                df,
                min_range_atr=CRT_MIN_RANGE_ATR,
                min_sweep_atr=CRT_MIN_SWEEP_ATR,
                min_close_back_atr=CRT_MIN_CLOSE_BACK_ATR,
                max_inside_bars=CRT_MAX_INSIDE_BARS,
                require_directional_anchor=CRT_REQUIRE_DIRECTIONAL_ANCHOR,
                max_per_side=CRT_MAX_PER_SIDE,
                max_live_per_side=CRT_MAX_LIVE_PER_SIDE,
                atr_period=CRT_ATR_PERIOD,
            )
            last_i = len(times_unix) - 1
            for crt in crt_det.detect_all():
                a_idx = min(crt.anchor_index, last_i)
                m_idx = min(crt.manipulation_index, last_i)
                inside_bar = crt.variant.value == "inside_bar"
                label = "CRT·IB" if inside_bar else "CRT"
                levels_data.append({
                    "category": "crt",
                    "type": f"{crt.direction.value.upper()} ({crt.variant.value.upper()})",
                    "variant": crt.variant.value,
                    "price": round(crt.swept_level, 3),
                    "state": crt.state.value.upper(),
                    "time": int(times_unix[a_idx]),
                    "start_time": int(times_unix[m_idx]),
                    "end_time": _end_time(crt.end_index),
                    "end_kind": crt.end_kind,
                    "range_high": round(crt.crh, 3),
                    "range_low": round(crt.crl, 3),
                    "target": round(crt.target_level, 3),
                    "inside_bars": crt.inside_count,
                    "sweep_amount": round(crt.sweep_amount, 3),
                    "desc": (
                        f"{label} {crt.direction.value.upper()}: swept "
                        f"{crt.swept_level:.2f}, target {crt.target_level:.2f}"
                        + (f" ({crt.inside_count} inside bars)" if crt.inside_count else "")
                    )
                })

        # 6. IDM (inducement): three families, tagged by `rule`. (a) BOS-anchored:
        # the internal pullback inside a BOS impulse leg. (b) Two-candle (Luap
        # "True SMC" valid pullback): a candle takes the liquidity of the candle
        # that ended the impulse. (c) Reference-candle ("candle 1"): every candle
        # counts, gated by structure (upside break -> range low, down -> high).
        # Deduped and capped per direction. Swept ones draw formation -> sweep;
        # broken ones stay gray history.
        idm_levels = IDMDetector(
            df,
            swing_length=IDM_SWING_LENGTH,
            bos_swing_length=BOS_SWING_LENGTH,
            bos_internal_length=BOS_INTERNAL_LENGTH,
            show_internal=IDM_SHOW_INTERNAL,
            swing_tol_atr=BOS_SWING_TOL_ATR,
            max_per_side=IDM_MAX_PER_SIDE,
            atr_period=IDM_ATR_PERIOD,
            two_candle_rule=IDM_TWO_CANDLE_RULE,
            ref_candle_rule=IDM_REF_CANDLE_RULE,
            ref_candle_max_bars=IDM_REF_MAX_BARS,
        ).detect_all() if idm_on else []
        if idm_on:
            for im in idm_levels:
                t_idx = min(im.formation_index, len(times_unix) - 1)
                if im.swept and im.sweep_index is not None:
                    end_idx, end_kind = min(im.sweep_index, len(times_unix) - 1), "swept"
                elif im.broken and im.broken_index is not None:
                    end_idx, end_kind = min(im.broken_index, len(times_unix) - 1), "broken"
                else:
                    end_idx, end_kind = None, "active"
                state = ("SWEPT" if im.swept
                         else "BROKEN" if im.broken else "FRESH")
                if im.rule == "two_candle":
                    label = f"{im.idm_type.value.upper()} ({im.direction.value.upper()} 2C)"
                    origin = "valid pullback (2-candle rule)"
                elif im.rule == "ref_candle":
                    label = f"{im.idm_type.value.upper()} ({im.direction.value.upper()} RC)"
                    origin = "candle-1 range (structure-gated)"
                else:
                    label = f"{im.idm_type.value.upper()} ({im.direction.value.upper()})"
                    origin = f"{im.bos_kind or 'BOS'} break"
                levels_data.append({
                    "category": "idm",
                    "type": label,
                    "rule": im.rule,
                    "price": round(im.price, 3),
                    "state": state,
                    "time": int(times_unix[t_idx]),
                    "end_time": _end_time(end_idx),
                    "end_kind": end_kind,
                    "desc": (
                        f"IDM: {im.idm_type.value.upper()} {im.direction.value.upper()}"
                        f" after {origin}"
                    )
                })

        # 6c. Luap SMC: standalone suite (Parts 1-13), zero imports from other
        # indicator modules. Per-part flags gate individual detectors behind the
        # master LUAP_SMC_ENABLED switch.
        luap_smc_levels = LuapSMCSuite(
            df,
            max_per_side=LUAP_SMC_MAX_PER_SIDE,
            max_ranges=LUAP_SMC_MAX_RANGES,
            part_pullback=LUAP_SMC_PART_PULLBACK,
            part_idm=LUAP_SMC_PART_IDM,
            part_structure=LUAP_SMC_PART_STRUCTURE,
            part_orderflow=LUAP_SMC_PART_ORDERFLOW,
            part_orderblock=LUAP_SMC_PART_ORDERBLOCK,
            part_eng_lqd=LUAP_SMC_PART_ENG_LQD,
            part_extreme_poi=LUAP_SMC_PART_EXTREME_POI,
            part_major_minor=LUAP_SMC_PART_MAJOR_MINOR,
            part_protected_weak=LUAP_SMC_PART_PROTECTED_WEAK,
            idm_swing_length=luap_idm_swing_length,
            # Unified logic on every timeframe: combined IDM union
            # (reference-candle + BOS/pre-break families, deduped).
            idm_show_internal=False,
            idm_two_candle_rule=False,
            idm_ref_candle_rule=True,
            idm_ref_candle_only=False,
            idm_combined_union=True,
            idm_pre_break_sweep=True,
            idm_ref_max_bars=IDM_REF_MAX_BARS,
            bos_swing_length=luap_bos_swing_length,
            bos_internal_length=BOS_INTERNAL_LENGTH,
            bos_swing_tol_atr=BOS_SWING_TOL_ATR,
        ).detect_all() if luap_smc_on else []
        if luap_smc_on:
            last_i = len(times_unix) - 1
            for lvl in luap_smc_levels:
                t_idx = min(lvl.formation_index, last_i)
                end_idx = None
                end_kind = lvl.end_kind
                state = lvl.state
                if lvl.end_index is not None:
                    end_idx = min(lvl.end_index, last_i)
                tier_label = "Major" if lvl.tier == "major" else "Minor"
                if lvl.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH):
                    # Match standalone IDM family labels (2C / RC / plain IDM).
                    type_label = lvl.label or f"{lvl.level_type.value.upper()} ({lvl.direction.value.upper()})"
                elif lvl.level_type in (LuapLevelType.BOS, LuapLevelType.CHOCH):
                    # Same event annotation as the standalone BOS layer.
                    type_label = f"{lvl.label or lvl.level_type.value.upper()} ({lvl.direction.value.upper()})"
                else:
                    type_label = f"{lvl.level_type.value.upper()} ({lvl.direction.value.upper()}"
                    if lvl.sub_type:
                        type_label += f" · {lvl.sub_type}"
                    if lvl.sub_type in ("major_idm", "minor_idm"):
                        type_label += f" {tier_label} IDM"
                    type_label += ")"
                levels_data.append({
                    "category": "luap_smc",
                    "type": type_label,
                    "rule": lvl.rule,
                    "tier": lvl.tier,
                    "sub_type": lvl.sub_type,
                    "price": round(lvl.price, 3),
                    "state": state,
                    "direction": lvl.direction.value,
                    "time": int(times_unix[t_idx]),
                    "end_time": _end_time(end_idx),
                    "end_kind": end_kind,
                    "confirm_index": lvl.confirm_index,
                    "eng_lqd": bool(lvl.eng_lqd),
                    "forming_candle_indices": lvl.forming_candle_indices,
                    "box_top": lvl.box_top,
                    "box_bottom": lvl.box_bottom,
                    "label": lvl.label,
                    "desc": lvl.desc,
                    "range_id": lvl.range_id,
                })

        # 6b. Liquidity pools: equal highs (buy-side) / equal lows (sell-side).
        # A pool spans its first -> last touch; taken pools draw to the sweep.
        liq_levels = LiquidityDetector(
            df,
            swing_length=LIQ_SWING_LENGTH,
            eq_tol_atr=LIQ_EQ_TOL_ATR,
            eq_max_bars=LIQ_EQ_MAX_BARS,
            min_touches=LIQ_MIN_TOUCHES,
            max_per_side=LIQ_MAX_PER_SIDE,
        ).detect_all() if liq_on else []
        if liq_on:
            last_i = len(times_unix) - 1
            for ql in liq_levels:
                start_i = min(ql.first_index, last_i)
                if ql.taken and ql.taken_index is not None:
                    end_i, end_kind = min(ql.taken_index, last_i), "taken"
                else:
                    end_i, end_kind = min(ql.last_index, last_i), "active"
                side = ql.side.value.upper()
                levels_data.append({
                    "category": "liquidity",
                    "type": f"{ql.liq_type.value.upper()} ({side})",
                    "price": round(ql.price, 3),
                    "state": "TAKEN" if ql.taken else "FRESH",
                    "time": int(times_unix[start_i]),
                    "end_time": _end_time(end_i),
                    "end_kind": end_kind,
                    "desc": (
                        f"Liquidity: {ql.liq_type.value.upper()} "
                        f"x{ql.pool_size} {side}"
                    )
                })

        # 7. BOS/CHoCH (Mxwll-style: swing + close through, one-shot),
        # external + internal (I-BOS) layers.
        # Ray runs swing bar -> break bar, as the script draws it.
        if bos_on:
            bos_det = BOSDetector(
                df,
                swing_length=BOS_SWING_LENGTH,
                internal_length=BOS_INTERNAL_LENGTH,
                show_internal=BOS_SHOW_INTERNAL,
                swing_tol_atr=BOS_SWING_TOL_ATR,
            )
            last_idx = len(times_unix) - 1
            for bo in bos_det.detect_all():
                t_idx = min(bo.extreme_index, last_idx)
                b_idx = min(bo.break_index, last_idx)
                kind = bo.kind
                levels_data.append({
                    "category": "bos",
                    "type": f"{kind} ({bo.direction.value.upper()})",
                    "price": round(bo.price, 3),
                    "state": "FRESH",
                    "time": int(times_unix[t_idx]),
                    "end_time": int(times_unix[b_idx]),
                    "end_kind": "active",
                    "desc": f"{kind}: {bo.direction.value.upper()}"
                })

        # 8. FVG zones (LuxAlgo port), using their own wider context. Fresh
        # AND mitigated zones are shown:
        # mitigated ones ride as history (state UNFRESH, end_time = the first
        # wick into the zone, end_kind 'mitigated') so the perception dial's
        # 'all'/'default' views and the dashboard can draw the played-out
        # zones the way other families' history is drawn. Computed once and
        # shared with the IFVG block below.
        if fvg_on or ifvg_on:
            fvg_df = _context_frame(FVG_CONTEXT_BARS)
            fvg_times_unix = fvg_df["time"].values
            fvg_det = FVGDetector(fvg_df, min_atr_mult=FVG_MIN_ATR_MULT,
                                  max_gap_bars=IFVG_MAX_GAP_BARS,
                                  min_overlap_frac=IFVG_MIN_OVERLAP_FRAC)
            fvg_levels = fvg_det.detect_all()
            ifvg_levels = fvg_det.detect_ifvg(fvg_levels) if ifvg_on else []
        else:
            fvg_times_unix = times_unix
            fvg_levels = []
            ifvg_levels = []
        if fvg_on:
            last_fvg = len(fvg_times_unix) - 1
            for fv in fvg_levels:
                t_idx = min(fv.formation_index, last_fvg)
                if fv.mitigated and fv.mitigation_index is not None:
                    e_idx, state, end_kind = min(fv.mitigation_index, last_fvg), \
                        "UNFRESH", "mitigated"
                else:
                    e_idx, state, end_kind = None, "FRESH", "active"
                levels_data.append({
                    "category": "fvg",
                    "type": f"FVG ({fv.direction.value.upper()})",
                    "price": round(fv.mid, 3),
                    "state": state,
                    "time": int(fvg_times_unix[t_idx]),
                    "end_time": (int(fvg_times_unix[e_idx]) if e_idx is not None else None),
                    "end_kind": end_kind,
                    "box_top": round(fv.top, 3),
                    "box_bottom": round(fv.bottom, 3),
                    "desc": f"FVG: {fv.direction.value.upper()}"
                })

        # 9. IFVG (genuine overlap of two opposite FVGs). Only UNMITIGATED
        # (fresh) inversions are shown.
        if ifvg_on:
            for iv in ifvg_levels:
                if not iv.fresh:
                    continue  # mitigated inversions are hidden
                t_idx = min(iv.formation_index, len(fvg_times_unix) - 1)
                levels_data.append({
                    "category": "ifvg",
                    "type": f"IFVG ({iv.direction.value.upper()})",
                    "price": round(iv.mid, 3),
                    "state": "FRESH",
                    "time": int(fvg_times_unix[t_idx]),
                    "end_time": None,
                    "end_kind": "active",
                    "box_top": round(iv.top, 3),
                    "box_bottom": round(iv.bottom, 3),
                    "desc": f"IFVG: {iv.direction.value.upper()}"
                })

        # 10. OB + Breaker Blocks (LuxAlgo port). Uses its own wider context;
        # non-breakers extend to the last bar, breakers from
        # origin to flip with the flip bar carried separately for rendering.
        if ob_on:
            ob_df = _context_frame(OB_CONTEXT_BARS)
            ob_times_unix = ob_df["time"].values
            ob_det = OBDetector(ob_df, swing_length=OB_SWING_LENGTH,
                                use_body=OB_USE_BODY, show_last=OB_SHOW_LAST,
                                require_fvg=OB_REQUIRE_FVG,
                                require_sweep=OB_REQUIRE_SWEEP,
                                displacement_mult=OB_DISPLACEMENT_MULT,
                                mark_decisional=OB_MARK_DECISIONAL)
            last_idx = len(ob_times_unix) - 1
            for ob in ob_det.detect_all():
                t_idx = min(ob.formation_index, last_idx)
                payload = {
                    "category": "ob",
                    "type": f"{ob.kind} ({ob.direction.value.upper()})",
                    "price": round(ob.mid, 3),
                    "state": ob.status,
                    "time": int(ob_times_unix[t_idx]),
                    "end_time": int(ob_times_unix[last_idx]),
                    # A mitigated block is played-out history (the state's word
                    # must reach the agent's life-cycle map) — but a breaker is
                    # not dead, it flipped.
                    "end_kind": ("mitigated" if ob.status == "MITIGATED"
                                 else "active"),
                    "box_top": round(ob.top, 3),
                    "box_bottom": round(ob.bottom, 3),
                    "desc": (f"{ob.kind}: {ob.direction.value.upper()}"
                             + (f" [{ob.ob_type}]" if ob.ob_type else "")
                             + _sweep_desc(ob))
                }
                if ob.is_breaker and ob.break_index is not None:
                    payload["break_time"] = int(ob_times_unix[min(ob.break_index, last_idx)])
                levels_data.append(payload)

        # 11. Auto trendlines (point-to-point close apexes): support /
        # resistance lines, channel pairs, break-retest role flips and
        # trendline-liquidity sweeps.
        if tl_on:
            tl_df = _context_frame(TL_CONTEXT_BARS)
            tl_times_unix = tl_df["time"].values
            tl_det = TLDetector(tl_df, pivot_length=TL_PIVOT_LENGTH,
                                pivot_windows=TL_PIVOT_WINDOWS,
                                slope_mult=TL_SLOPE_MULT,
                                max_lines=TL_MAX_LINES,
                                retest_bars=TL_RETEST_BARS,
                                body_pivots=TL_BODY_PIVOTS,
                                require_engulfing=TL_REQUIRE_ENGULFING,
                                skip_gap_anchors=TL_SKIP_GAP_ANCHORS,
                                gap_atr_mult=TL_GAP_ATR_MULT,
                                tol_atr=TL_TOL_ATR,
                                channel_parallel_atr=TL_CHANNEL_PARALLEL_ATR,
                                sweep_atr=TL_SWEEP_ATR)
            tl_lines = list(tl_det.detect_all())
            last_idx = len(tl_times_unix) - 1
            for tl in tl_lines:
                s_idx = min(tl.pivot_index, last_idx)
                e_idx = min(tl.end_index, last_idx)
                role = tl.role.upper()
                typ = "TL_BRT" if tl.flipped else f"TL_{role}"
                payload = {
                    "category": "trendline",
                    "type": typ,
                    "role": tl.role,
                    "flipped": bool(tl.flipped),
                    "retest_role": tl.retest_role,
                    "channel": tl.channel_id,
                    "liquidity": bool(tl.swept),
                    "price": round(tl.pivot_price, 3),
                    "price_end": round(tl.value_at(e_idx), 3),
                    "state": ("FRESH" if tl.state.value == "active"
                              else "BROKEN"),
                    "time": int(tl_times_unix[s_idx]),
                    "anchor_2_time": int(tl_times_unix[min(tl.second_anchor_index, last_idx)])
                    if tl.second_anchor_index is not None else None,
                    "end_time": int(tl_times_unix[e_idx]),
                    "end_kind": ("retest" if tl.retested else
                                 ("broken" if tl.state.value == "broken"
                                  else "active")),
                    "slope": round(tl.slope, 5),
                    "touches": int(tl.touches),
                    "anchor": tl.anchor_kind,
                    "alchemist": tl.alchemist,
                    "desc": (f"{'BRT ' if tl.flipped else ''}TL {role} "
                             f"@{tl.pivot_price:.2f} {tl.state.value}"
                             f"{' +retest' if tl.retested else ''} "
                             f"({tl.touches} touches"
                             f"{', CH' + str(tl.channel_id) if tl.channel_id else ''}"
                             f"{', sweep' if tl.swept else ''}"
                             f", {tl.anchor_kind}"
                             f"{', ' + tl.alchemist if tl.alchemist == 'continuation' else ''}"
                             f"{', ENG' if tl.anchor_engulfing or tl.anchor_engulfed else ''})"),
                }
                if tl.break_index is not None:
                    payload["break_time"] = int(tl_times_unix[min(tl.break_index,
                                                               last_idx)])
                if tl.retest_index is not None:
                    payload["retest_time"] = int(tl_times_unix[min(tl.retest_index,
                                                                last_idx)])
                if tl.sweep_bars:
                    payload["sweep_times"] = [
                        int(tl_times_unix[min(b, last_idx)]) for b in tl.sweep_bars]
                levels_data.append(payload)

        # Sort levels by price descending
        levels_data.sort(key=lambda x: x["price"], reverse=True)

        return {
            "symbol": loader.resolved_symbol,
            "timeframe": timeframe.upper(),
            "offset": offset,
            "current_price": current_price,
            "atr": round(atr14, 3),
            "price_basis": "live" if offset == 0 else "window_end",
            "total_levels": len(levels_data),
            "levels": levels_data
        }
    except InsufficientHistory as e:
        # A window the feed does not hold (offset past the oldest bar) is a
        # fixable client error: 422, not the blanket 500.
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _sync_agent_module(enabled: bool) -> None:
    """Keep strategy/registry.py's 'agent' entry in step with the store gate.

    A failure is surfaced (logged), not swallowed: the store gate already moved,
    so a silent miss would leave the two sources of truth disagreeing invisibly.
    """
    try:
        from strategy.registry import set_enabled
        set_enabled("agent", bool(enabled))
    except Exception as exc:  # noqa: BLE001 — a registry write must not fail the request
        print(f"Agent registry sync failed (agent enabled={enabled}): {exc}")


@app.get("/api/agent/panel")
def get_agent_panel():
    """The Agent Panel's read of the store (read-only) plus service state."""
    try:
        service = get_agent_service()
        panel = service.panel()
        panel["service"] = service.status()
        return panel
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/agent/events")
async def get_agent_events(request: Request, after: int = Query(0, ge=0)):
    """Stream bounded agent activity (turns, model rounds, and tool calls)."""
    try:
        service = get_agent_service()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    last_event_id = request.headers.get("last-event-id", "")
    try:
        cursor = max(int(after), int(last_event_id or 0))
    except (TypeError, ValueError):
        cursor = int(after)

    async def stream_activity():
        nonlocal cursor
        yield ": connected\n\n"
        last_keepalive = asyncio.get_running_loop().time()
        while not await request.is_disconnected():
            events = service.activity_events_after(cursor)
            if events:
                for event in events:
                    cursor = int(event["id"])
                    data = json.dumps(event, ensure_ascii=True, separators=(",", ":"))
                    yield f"id: {cursor}\nevent: activity\ndata: {data}\n\n"
                continue
            await asyncio.sleep(0.4)
            now = asyncio.get_running_loop().time()
            if now - last_keepalive >= 15:
                yield ": keepalive\n\n"
                last_keepalive = now

    return StreamingResponse(
        stream_activity(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/agent/drawings")
def list_agent_drawings(timeframe: Optional[str] = Query(None)):
    """List active agent drawings, optionally filtered by timeframe."""
    try:
        service = get_agent_service()
        drawings = [d.to_dict() for d in service.store.open_drawings()]
        if timeframe:
            drawings = [d for d in drawings if d.get("timeframe") == timeframe]
        return {"drawings": drawings}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agent/drawings/lock")
def set_agent_drawing_lock(
    locked: bool = Query(...),
    drawing_id: Optional[str] = Query(None),
):
    """Lock one drawing, or all active agent drawings, across timeframes."""
    try:
        service = get_agent_service()
        changed = service.store.set_drawing_lock(bool(locked), drawing_id=drawing_id)
        data = {
            "drawing_id": drawing_id,
            "locked": bool(locked),
            "drawings": [drawing.to_dict() for drawing in changed],
        }
        service.emit_activity("drawing_lock_changed", data)
        return {"ok": True, **data}
    except Exception as e:
        status = 404 if getattr(e, "reason", "") == "unknown_drawing" else 500
        raise HTTPException(status_code=status, detail=str(e))


@app.post("/api/agent/drawings")
def create_agent_drawing(
    drawing_type: str = Query(""),
    timeframe: str = Query(""),
    points: str = Query(""),
    text: str = Query(""),
    style: str = Query(""),
    reason: str = Query(""),
    ttl_hours: Optional[float] = Query(None),
):
    """Create an agent drawing (agent-only path; human drawing is deferred)."""
    try:
        import json as _json
        service = get_agent_service()
        from agentic.models import Drawing
        parsed_points = _json.loads(points) if points else []
        parsed_style = _json.loads(style) if style else {}
        drawing = Drawing(
            type=drawing_type,
            timeframe=timeframe,
            points=parsed_points,
            text=text,
            style=parsed_style,
            reason=reason,
        )
        created = service.store.add_drawing(drawing, now=as_aware(service._clock()))
        service.emit_activity(
            "drawing_created",
            {"drawing": created.to_dict(), "drawing_id": created.id},
        )
        return {"ok": True, "drawing": created.to_dict()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/agent/drawings/{drawing_id}")
def remove_agent_drawing(drawing_id: str):
    """Remove an agent drawing by id."""
    try:
        service = get_agent_service()
        service.store.remove_drawing(drawing_id)
        service.emit_activity("drawing_removed", {"drawing_id": drawing_id})
        return {"ok": True, "drawing_id": drawing_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/agent/drawings")
def clear_agent_drawings():
    """Remove all agent drawings."""
    try:
        service = get_agent_service()
        count = service.store.clear_drawings()
        service.emit_activity("drawings_cleared", {"count": count})
        return {"ok": True, "removed": count}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/agent/turns")
def get_agent_turns(limit: int = Query(50, ge=1, le=500)):
    """The append-only turn log, newest first."""
    try:
        service = get_agent_service()
        return {"turns": service.turns(limit)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/agent/render")
def get_agent_render(render_id: str = Query(...)):
    """Serve a rendered PNG by id. 404 for an unknown or unsafe id."""
    try:
        service = get_agent_service()
        path = service.render_path(render_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    if not path:
        raise HTTPException(status_code=404, detail="Render not found.")
    return FileResponse(path)


@app.post("/api/agent/enable")
def enable_agent():
    """Arm the agent runtime (kill switch off). Syncs the registry entry."""
    try:
        service = get_agent_service()
        status = service.enable()
        _sync_agent_module(True)
        return {"ok": True, "status": status}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agent/disable")
def disable_agent():
    """Disarm the agent runtime (kill switch on). Syncs the registry entry."""
    try:
        service = get_agent_service()
        status = service.disable()
        _sync_agent_module(False)
        return {"ok": True, "status": status}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agent/pause")
def pause_agent():
    """Stop waking, keep state."""
    try:
        service = get_agent_service()
        service.pause()
        return {"ok": True, "status": service.status()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agent/resume")
def resume_agent():
    """Resume waking after a pause."""
    try:
        service = get_agent_service()
        service.resume()
        return {"ok": True, "status": service.status()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agent/reset-context")
def reset_agent_context():
    """Clear agent analysis memory while retaining view, runtime state and budget."""
    try:
        return get_agent_service().reset_context()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agent/run-now")
def agent_run_now(message: str = Query("")):
    """Start a ``request`` turn, no matter the gate (a human asked)."""
    try:
        service = get_agent_service()
        outcome = service.run_now(message)
        return {"ok": bool(outcome.ok), "outcome": outcome.to_dict()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agent/resume-run")
def agent_resume_run():
    """Continue the last interrupted analysis from its saved next-round checkpoint."""
    try:
        service = get_agent_service()
        outcome = service.run_now(resume=True)
        return {"ok": bool(outcome.ok), "outcome": outcome.to_dict()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agent/chat")
def agent_chat(message: str = Query(""), chart_view_id: str = Query(""), chat_scope_id: str = Query("")):
    """A free-form chat turn, streamed as Server-Sent Events.

    The body is a live progress stream — ``start``, then the loop's
    ``turn_started``/``model_call_started``/``model_response``/``tool_call``/
    ``tool_result``/``chat_render`` events as they happen, and a final
    ``done`` event carrying the full chat payload (the assistant's text
    response, tool log and render id).
    """
    try:
        service = get_agent_service()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    def sse():
        yield ": chat stream open\n\n"
        for event, data in service.chat_stream(
            message, chart_view_id=chart_view_id, scope_id=chat_scope_id,
        ):
            payload = json.dumps(data, ensure_ascii=False, default=str)
            yield f"event: {event}\ndata: {payload}\n\n"
        yield ": chat stream closed\n\n"

    return StreamingResponse(
        sse(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/agent/chat/stop")
def agent_chat_stop(chat_scope_id: str = Query("")):
    """Cooperatively stop one active dashboard chat turn."""
    service = get_agent_service()
    if not chat_scope_id:
        raise HTTPException(status_code=400, detail="chat_scope_id is required")
    if not service.cancel_chat(chat_scope_id):
        raise HTTPException(status_code=404, detail="chat turn is no longer active")
    return {"ok": True, "stopping": True}


@app.post("/api/agent/chart/action/{action_id}")
async def agent_chart_action_response(action_id: str, request: Request):
    """Accept the matching browser result for an active chat chart action."""
    from agentic.chart_control import ChartActionError, MAX_RESULT_BYTES

    origin = request.headers.get("origin", "").rstrip("/")
    expected_origin = f"{request.url.scheme}://{request.url.netloc}".rstrip("/")
    if not origin or origin != expected_origin:
        raise HTTPException(status_code=403, detail="chart action response must be same-origin")

    content_length = request.headers.get("content-length", "")
    try:
        if content_length and int(content_length) > MAX_RESULT_BYTES + 4096:
            raise HTTPException(status_code=413, detail="chart action response is too large")
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid content-length")
    raw = await request.body()
    if len(raw) > MAX_RESULT_BYTES + 4096:
        raise HTTPException(status_code=413, detail="chart action response is too large")
    try:
        response = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="chart action response must be JSON")
    if not isinstance(response, dict):
        raise HTTPException(status_code=400, detail="chart action response must be an object")
    try:
        service = get_agent_service()
        accepted = service.respond_chart_action(action_id, response)
    except ChartActionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    if not accepted:
        raise HTTPException(status_code=404, detail="chart action is no longer pending")
    return {"ok": True}


@app.get("/api/agent/chat/history")
def agent_chat_history(limit: int = Query(50, ge=1, le=200)):
    """Recent chat turns (trigger == "request"), newest first, for the chat panel.

    ``AgentService.chat_turns`` applies the operator's "clear context" marker
    (``agent.chat_cleared_at``): turns at or before it are conversation that
    was deliberately cleared and do not come back here — or in the agent's
    briefing memory.
    """
    try:
        service = get_agent_service()
        chat = service.chat_turns(limit=int(limit))
        return {"messages": chat}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/agent/chat/clear")
def agent_chat_clear():
    """Clear the chat conversation: move the store's clear marker to now.

    The turn log itself is append-only audit and is never deleted; the marker
    is what both the chat panel's history and the agent's chat memory read,
    so the conversation (UI + agent memory) starts fresh and stays cleared
    across restarts.
    """
    try:
        return get_agent_service().chat_clear()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/settings/modules")
def get_settings_modules():
    """Entry-module registry for the settings tab."""
    try:
        from strategy.registry import list_modules
        return {"modules": list_modules()}
    except Exception:
        return {"modules": []}


@app.post("/api/settings/modules/{module_id}")
def toggle_settings_module(module_id: str, enabled: bool = Query(True)):
    """Enable/disable one entry module (persists to config/).

    The 'agent' module is special-cased. The **store gate is authoritative**, so
    the runtime enable()/disable() runs FIRST; only if it succeeds is the registry
    flag persisted. If it fails the registry is left untouched and a 500 is
    returned — the store gate and the registry can never disagree.
    """
    from strategy.registry import set_enabled

    if module_id == "agent":
        try:
            service = get_agent_service()
            if enabled:
                service.enable()
            else:
                service.disable()
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    try:
        return {"ok": True, "modules": set_enabled(module_id, enabled)}
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/api/settings/families")
def get_settings_families():
    """Indicator-family knob rows for the settings tab.

    The enabled set controls what the *agent* is offered (its set_view tool
    schema, validation, chart fetches and prompt guide) — dashboard sidebar
    layers are unaffected.
    """
    try:
        from strategy.families_registry import list_families
        return {"families": list_families()}
    except Exception:
        return {"families": []}


@app.post("/api/settings/families/{family_id}")
def toggle_settings_family(family_id: str, enabled: bool = Query(True)):
    try:
        from strategy.families_registry import set_enabled
        return {"ok": True, "families": set_enabled(family_id, enabled)}
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/settings/drawing-tools")
def get_settings_drawing_tools():
    try:
        from strategy.drawing_tools_registry import list_drawing_tools
        return {"tools": list_drawing_tools()}
    except Exception:
        return {"tools": []}


@app.post("/api/settings/drawing-tools/{tool_id}")
def toggle_settings_drawing_tool(tool_id: str, enabled: bool = Query(True)):
    try:
        from strategy.drawing_tools_registry import set_drawing_tool_enabled
        return {"ok": True, "tools": set_drawing_tool_enabled(tool_id, enabled)}
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/account")
def get_account_status():
    """Fetch live MT5 account metrics."""
    try:
        risk_mgr = RiskManager()
        metrics = risk_mgr.get_account_metrics()
        return {
            "balance": round(metrics.balance, 2),
            "equity": round(metrics.equity, 2),
            "margin": round(metrics.margin, 2),
            "free_margin": round(metrics.free_margin, 2),
            "currency": metrics.currency,
            "leverage": metrics.leverage
        }
    except Exception as e:
        return {"balance": 10000.0, "equity": 10000.0, "margin": 0.0, "free_margin": 10000.0, "currency": "USD", "leverage": 100}


@app.get("/api/positions")
def get_live_positions():
    """Fetch active open positions and pending orders from MT5."""
    try:
        order_mgr = OrderManager()
        positions = order_mgr.get_open_positions()
        orders = order_mgr.get_pending_orders()

        return {
            "positions": [
                {
                    "ticket": p.ticket,
                    "symbol": p.symbol,
                    "type": p.order_type,
                    "lots": p.volume,
                    "open_price": p.open_price,
                    "current_price": p.current_price,
                    "sl": p.sl,
                    "tp": p.tp,
                    "profit": round(p.profit, 2),
                    "time": p.time_open
                }
                for p in positions
            ],
            "pending_orders": [
                {
                    "ticket": o.ticket,
                    "symbol": o.symbol,
                    "type": o.order_type,
                    "lots": o.volume,
                    "open_price": o.open_price,
                    "sl": o.sl,
                    "tp": o.tp,
                    "time": o.time_open
                }
                for o in orders
            ]
        }
    except Exception as e:
        return {"positions": [], "pending_orders": []}


@app.post("/api/orders/place")
def place_order(
    symbol: str = Query("XAUUSDm"),
    direction: str = Query("BULLISH"),
    entry: float = Query(...),
    sl: float = Query(...),
    tp: float = Query(...),
    lots: float = Query(0.01),
    obstacle: Optional[float] = Query(None, description="Intermediate 80% partial level (Video 11)"),
):
    """Place a live limit order into MT5 terminal (tracks obstacle for 80%+BE management)."""
    try:
        order_mgr = OrderManager()
        is_buy = direction.upper() == "BULLISH"
        plan = PositionPlan(
            symbol=symbol,
            direction=BiasDirection.BULLISH if is_buy else BiasDirection.BEARISH,
            raw_entry=entry,
            buffered_entry=entry,
            stop_loss=sl,
            sl_points=abs(entry - sl) / 0.01,
            take_profit=tp,
            obstacle_tp=obstacle,
            risk_amount_usd=0.0,
            lot_size=lots
        )
        res = order_mgr.place_limit_order(plan)
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/orders/close")
def close_order(ticket: int = Query(...)):
    """Close an active position."""
    try:
        order_mgr = OrderManager()
        success = order_mgr.close_position(ticket)
        return {"success": success, "ticket": ticket}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/orders/cancel")
def cancel_order(ticket: int = Query(...)):
    """Cancel a pending limit order."""
    try:
        order_mgr = OrderManager()
        success = order_mgr.cancel_order(ticket)
        return {"success": success, "ticket": ticket}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/orders/partial-close")
def partial_close_order(
    ticket: int = Query(...),
    fraction: float = Query(0.8, ge=0.05, le=1.0),
):
    """Close a fraction (default 80%) of a position, leaving a runner (Video 11)."""
    try:
        order_mgr = OrderManager()
        return order_mgr.partial_close(ticket, fraction)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/orders/breakeven")
def breakeven_order(ticket: int = Query(...)):
    """Move a position's SL to breakeven after the obstacle partial (Video 11)."""
    try:
        order_mgr = OrderManager()
        success = order_mgr.move_sl_to_breakeven(ticket)
        return {"success": success, "ticket": ticket}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/orders/manage-obstacles")
def manage_obstacles():
    """
    Run the Video 11 obstacle sequence over all tracked positions:
    positions at their obstacle get 80% partial + SL to breakeven.
    """
    try:
        order_mgr = OrderManager()
        return {"results": order_mgr.manage_position_obstacles()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/backtest/trades")
def get_backtest_trades(journal: str = Query("")):
    """Serve a detection-journal CSV for the viewer.

    journal: relpath under backtest/ (see /api/backtest/journals).
    Empty = newest journal_Sep28-Oct02*.csv (the live book).
    """
    import csv as _csv
    import glob as _glob
    base = os.path.dirname(__file__)
    bt = os.path.join(base, "backtest")
    if journal:
        p = os.path.normpath(os.path.join(bt, journal))
        if (not p.startswith(bt + os.sep) or not p.endswith(".csv")
                or not os.path.isfile(p)):
            raise HTTPException(status_code=404, detail="Journal not found.")
        journal_path = p
    else:
        paths = sorted(_glob.glob(os.path.join(bt, "journal_Sep28-Oct02*.csv")))
        if not paths:
            raise HTTPException(status_code=404, detail="Journal CSV not found.")
        journal_path = paths[-1]
    trades, stats = _read_journal_csv(journal_path)
    return {"trades": trades, "stats": stats,
            "journal": os.path.relpath(journal_path, bt)}


@app.get("/api/backtest/journals")
def list_backtest_journals():
    """List every loadable journal: live book, archive, experiment scans."""
    import glob as _glob
    bt = os.path.join(os.path.dirname(__file__), "backtest")
    pats = ("journal_*.csv", "archive/journal_*.csv", "qm_scan/*.csv",
            "sweep_scan/*.csv", "side_scan/*.csv")
    found = sorted({p for pat in pats
                    for p in _glob.glob(os.path.join(bt, pat))})
    journals = []
    for path in found:
        try:
            trades, stats = _read_journal_csv(path)
        except Exception:
            continue
        rel = os.path.relpath(path, bt).replace(os.sep, "/")
        journals.append({"id": rel, "label": _journal_label(rel),
                         "total": stats["total"], "tp": stats["tp"],
                         "losses": stats["losses"],
                         "total_R": stats["total_R"]})
    journals.sort(key=lambda j: (not j["id"].startswith("journal_"),
                                  j["id"]))
    default = next((j["id"] for j in reversed(journals)
                    if j["id"].startswith("journal_Sep28")), None)
    if default is None:
        default = next((j["id"] for j in journals
                        if j["id"].startswith("journal_")), None)
    if default is None and journals:
        default = journals[0]["id"]
    return {"journals": journals, "default": default}


def _journal_label(rel: str) -> str:
    name = rel.rsplit("/", 1)[-1]
    known = {
        "journal_AI_pilot.csv": "AI pilot: 3 approved setups",
        "journal_Sep28-Oct02_v7.csv": "v7 · LIVE (B: win8+unique)",
        "journal_Sep28-Oct02_v6.csv": "v6 · break-side rule",
        "journal_Sep28-Oct02_v5.csv": "v5 · unique setups",
        "journal_Sep28-Oct02_v4.csv": "v4 · relaxed wicks",
        "journal_Sep28-Oct02_v3.csv": "v3 · structural SL",
        "journal_Sep28-Oct02_v2.csv": "v2 · fixed SL",
        "journal_Sep28-Oct02.csv": "v1 · first journal",
        "sweep_005.csv": "sweep 0.05",
        "sweep_010.csv": "sweep 0.10",
        "sweep_015.csv": "sweep 0.15",
        "sweep_020.csv": "sweep 0.20",
        "side_fixed.csv": "break-side check",
        "qm_win8.csv": "A · window ±8",
        "qm_win8_confl.csv": "A+D · window8+confluence",
        "qm_win8_unique.csv": "B · window8+unique",
        "qm_recent.csv": "C · most-recent pick",
        "qm_confluence.csv": "D · confluence pick",
        "qm_legs2.csv": "E · leg-anchored",
        "qm_legs2_unique.csv": "E2 · legs+unique",
        "qm_merge_tie.csv": "F · tie-abstain",
        "qm_merge_min1.csv": "G · tie+min-score",
        "qm_win12.csv": "window ±12",
        "qm_win16.csv": "window ±16",
        "qm_win20.csv": "window ±20",
        "qm_win25.csv": "window ±25",
        "journal_LUAP_Sep28-Oct02_v1.csv": "LUAP v1 · SMC entries",
    }
    if name in known:
        return known[name]
    stem = name[:-4] if name.endswith(".csv") else name
    if "/" in rel:
        return f"{rel.split('/')[0]}: {stem}"
    return stem


def _read_journal_csv(journal: str):
    import csv as _csv
    trades = []
    with open(journal, "r", encoding="utf-8") as fh:
        reader = _csv.DictReader(fh)
        if not reader.fieldnames or "signal_date" not in reader.fieldnames \
                or "entry" not in reader.fieldnames:
            raise ValueError("Not a journal CSV.")
        for row in reader:
            try:
                trades.append({
                    "signal_date": row.get("signal_date", ""),
                    "fill_date": row.get("fill_date", ""),
                    "exit_date": row.get("exit_date", ""),
                    "direction": (row.get("direction", "") or "").upper(),
                    "entry": float(row.get("entry") or 0),
                    "sl": float(row.get("sl") or 0),
                    "tp": float(row.get("tp") or 0),
                    "outcome": row.get("outcome", ""),
                    "R": float(row.get("R") or 0),
                    "confidence": row.get("confidence", ""),
                    "ts_side": row.get("ts_side", ""),
                    "ts_price": row.get("ts_price", ""),
                    "break_kind": row.get("break_kind", ""),
                    "qm_entry_level": row.get("qm_entry_level", ""),
                    "liq_kind": row.get("liq_kind", ""),
                    "liq_price": row.get("liq_price", ""),
                    "confluence": row.get("confluence", ""),
                    "fallback": row.get("fallback", ""),
                    "chain": row.get("chain", ""),
                })
            except (ValueError, TypeError):
                continue
    wins = sum(1 for t in trades if t["outcome"] == "TP")
    losses = sum(1 for t in trades if t["outcome"] == "SL")
    expired = sum(1 for t in trades if t["outcome"] == "expired")
    stats = {"total": len(trades), "tp": wins, "losses": losses,
             "expired": expired,
             "total_R": round(sum(t["R"] for t in trades), 2)}
    return trades, stats


@app.get("/agenticdashboard")
def read_agentic_dashboard():
    """Agentic drawing dashboard page."""
    path = os.path.join(static_dir, "agenticdashboard.html")
    if os.path.exists(path):
        return FileResponse(path)
    raise HTTPException(status_code=404, detail="Agentic dashboard not found.")


@app.get("/backtest")
def read_backtest():
    backtest_path = os.path.join(os.path.dirname(__file__), "web", "backtest.html")
    if os.path.exists(backtest_path):
        return FileResponse(backtest_path)
    raise HTTPException(status_code=404, detail="Backtest viewer not found.")


# Mount web directory
static_dir = os.path.join(os.path.dirname(__file__), "web")
os.makedirs(static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/")
def read_root():
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {"message": "MSNR Engine Running. Please create web/index.html"}
