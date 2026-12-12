"""
MSNR Trading Bot — Central Configuration
All strategy constants, instrument specs, and MT5 settings.
"""

import MetaTrader5 as mt5

# =============================================================================
# MT5 CONNECTION
# =============================================================================
MT5_PATH = r"C:\Program Files\MetaTrader 5\terminal64.exe"
MT5_TIMEOUT = 10_000  # ms

# =============================================================================
# INSTRUMENTS (Start with XAUUSD, expand later)
# =============================================================================
INSTRUMENTS = [""]

INSTRUMENT_SPECS = {
    "": {
        "pip_value": 0.01,        # 1 pip = 0.01 price units for XAUUSD
        "point_value": 0.01,      # MT5 point = 0.01
        # Fixed SL = 300 points = 3.00 price units (~30 pips). Risk-management
        # default for HTF cascade entries (FTFL/STFL boxes are several dollars
        # tall). Video 9's 5.5-7 pip example is the tight 1H-equilibrium
        # confirmation case, where the box-derived SL is naturally tighter;
        # the fixed 300pt cap keeps HTF entries from risking more than 1%.
        "sl_points": 300,
        # Video 10 spread buffer: 0.5-1.0 pip (5-10 points) above buy entries
        # (below sell entries) so the broker tags the limit in on spread.
        "spread_buffer_pts": 10,
        "min_lot": 0.01,
        "lot_step": 0.01,
        "contract_size": 100,     # 100 oz per lot
        "digits": 2,
    }
}

# =============================================================================
# RISK MANAGEMENT
# =============================================================================
RISK_PERCENT = 1.0          # Risk 1% of account per trade
FULL_RISK_FACTOR = 1.0      # A+ setup: 100% of risk
REDUCED_RISK_FACTOR = 0.2   # Weak setup: 20% of risk
QM_RISK_FACTOR = 0.2        # QM-only entry: 20% of risk
SPLIT_ENTRY_MAIN = 0.7      # 70% at equilibrium (Model B/C)
SPLIT_ENTRY_SECONDARY = 0.3 # 30% at body level (Model B/C)

# =============================================================================
# TIMEFRAMES
# NOTE: "M1" is MT5 1-minute (TIMEFRAME_M1), NOT Monthly. Use "MN1"/"MN" for Monthly.
# =============================================================================
TIMEFRAME_MAP = {
    "MN1": mt5.TIMEFRAME_MN1,  # Standard MT5 Monthly key
    "MN":  mt5.TIMEFRAME_MN1,  # Alias for Monthly
    "W1":  mt5.TIMEFRAME_W1,
    "D1":  mt5.TIMEFRAME_D1,
    "H4":  mt5.TIMEFRAME_H4,
    "H2":  mt5.TIMEFRAME_H2,   # 2-hour
    "H1":  mt5.TIMEFRAME_H1,
    "M15": mt5.TIMEFRAME_M15,  # 15-minute (TTFL refinement for H4-based entries)
    "M30": mt5.TIMEFRAME_M30,  # 30-minute (native)
    "M45": "SYNTH_M45",        # 45-minute: MT5 has no M45 — the loader
                               # resamples 3xM15 (hour-grid :00/:45/:30...).
                               # Any str value here means "synthesized".
    "M5":  mt5.TIMEFRAME_M5,   # 5-minute
    "M3":  mt5.TIMEFRAME_M3,   # 3-minute
    "M1":  mt5.TIMEFRAME_M1,   # 1-minute (standard MT5 meaning)
}

# =============================================================================
# INDICATOR PARAMETERS
# =============================================================================
# Number of candles to look back for swing detection
SWING_LOOKBACK = 5

# Freshness: tolerance in price units for wick-touch detection
FRESHNESS_TOUCH_TOLERANCE = 0.0  # Exact touch counts as unfresh

# Minimum candles to fetch per timeframe
CANDLE_FETCH_COUNT = {
    "MN1": 24,   # 2 years of monthly
    "MN":  24,
    "W1":  104,  # 2 years of weekly
    "D1":  365,  # 1 year of daily
    "H4":  500,  # ~83 days of 4H
    "H2":  500,  # ~41 days of 2H
    "H1":  500,  # ~20 days of 1H
    "M15": 500,  # ~5 days of 15m
    "M30": 600,  # ~12 days of 30m
    "M45": 500,  # ~15 days of 45m (synthesized from M15)
    "M5":  500,  # ~40 hours of 5m
    "M3":  500,  # ~25 hours of 3m
    "M1":  500,  # ~8 hours of 1m
}

# =============================================================================
# STRATEGY MASTER SWITCH — old entry models removed (fresh start).
# When False, server /api/indicators returns empty disabled payloads and
# the dashboard hides strategy UI.
# Candles / account / positions / orders keep working (infra only).
# =============================================================================
INDICATORS_ENABLED = False

# New custom logic lives behind its own flags so it works while the
# old MSNR stack stays off.
TS_ENABLED = True

# S/R + QM are part of the new strategy — enabled. OCL/Apex stay off.
SR_ENABLED = True
QM_ENABLED = True

# Open Close Levels + Apex/IAB swings — enabled.
OCL_ENABLED = True
APEX_ENABLED = True

# IDM (inducement, SMC) — enabled. BOS-anchored: the internal pullback (minor
# fractal swing) inside an impulse leg that broke structure. SWING_LENGTH is
# the minor fractal window; MAX_PER_SIDE caps the swept/broken *history* kept
# per direction (newest first) — live IDMs are always kept, since an untaken
# inducement is the only one that is still a target.
IDM_ENABLED = True
IDM_SWING_LENGTH = 2
IDM_SHOW_INTERNAL = True
IDM_MAX_PER_SIDE = 8
IDM_ATR_PERIOD = 14
# Luap "True SMC" valid-pullback rule (Part 1 + Part 3): a pullback only counts
# once a candle takes the liquidity of the candle that ended the impulse. Emits
# a second IDM family (rule="two_candle") alongside the BOS-anchored one.
IDM_TWO_CANDLE_RULE = True
# Luap reference-candle ("candle 1") rule: EVERY candle's range counts, gated by
# the leg it belongs to — upside break -> IDM at the range low, downside break
# -> IDM at the range high (rule="ref_candle"). REF_MAX_BARS bounds the hunt for
# the continuation.
IDM_REF_CANDLE_RULE = True
IDM_REF_MAX_BARS = 500

# Luap SMC indicator — dedicated "Luap SMC" dashboard category. It shares the
# standalone IDM and external BOS/CHoCH engines so chart levels match exactly;
# Luap keeps its own range and supporting-part annotations.
LUAP_SMC_ENABLED = True          # master switch, gated like IDM_ENABLED
LUAP_SMC_MAX_PER_SIDE = 8        # cap swept/broken history per direction (newest kept)
LUAP_SMC_MAX_RANGES = 2          # keep only the two most recent dealing ranges
# Unified Luap logic on every timeframe: the IDM source is the union of
# the reference-candle family and the BOS-anchored/pre-break family, and
# the sequential multi-verification gate (dealing range -> IDM mitigation
# -> BOS/CHOCH breakout) is identical everywhere. BOS swing presets below
# come from an offline sweep per timeframe (dashboard bars, scoring =
# canonical cross-TF swing hits, event count, IDM/event scatter ratio);
# timeframes not listed fall back to elapsed-time scaling (~48h in bars,
# floored at 12 and capped at bars/4).
LUAP_SMC_ELAPSED_SWING_MINUTES = 2880
LUAP_SMC_SWING_MIN_BARS = 12
LUAP_SMC_TF_SWING_PRESETS = {
    "MN1": 12, "W1": 5, "D1": 8, "H4": 12, "H2": 24, "H1": 48,
    "M45": 64, "M30": 50, "M15": 75, "M5": 100, "M3": 35, "M1": 50,
}

# Luap SMC — per-part toggle flags, all gated behind LUAP_SMC_ENABLED.
LUAP_SMC_PART_PULLBACK = True    # Part 1  — valid pullback identification
LUAP_SMC_PART_IDM = True         # Part 3  — inducement (IDM) + shift-on-extreme
LUAP_SMC_PART_STRUCTURE = True   # Part 2  — market structure (BOS / CHoCH)
LUAP_SMC_PART_ORDERFLOW = True   # Part 4  — OrderFlow boxes
LUAP_SMC_PART_ORDERBLOCK = True  # Parts 5-6 — OrderBlocks (FVG gap + liquidity-grab wick)
LUAP_SMC_PART_ENG_LQD = True     # Parts 7/10 — Engineering Liquidity zones
LUAP_SMC_PART_EXTREME_POI = True # Part 11 — Extreme POI hierarchy (OF → OB → wick)
LUAP_SMC_PART_MAJOR_MINOR = True # Part 12 — Major vs Minor IDM tiering
LUAP_SMC_PART_PROTECTED_WEAK = True # Part 13 — Protected vs Weak highs/lows + single-leg

# Liquidity pools (SMC) — enabled. Equal highs (buy-side) / equal lows
# (sell-side) stop clusters. Pools need >= LIQ_MIN_TOUCHES touches within
# LIQ_EQ_TOL_ATR x ATR and LIQ_EQ_MAX_BARS bars; single swings are excluded.
LIQ_ENABLED = True
LIQ_SWING_LENGTH = 5
LIQ_EQ_TOL_ATR = 0.15
LIQ_EQ_MAX_BARS = 60
LIQ_MIN_TOUCHES = 2
LIQ_MAX_PER_SIDE = 3

# BOS (break of structure, Mxwll-style port) — enabled.
# Swing sensitivity in bars (script's Externals options: 10/25/50,
# Internals options: 3/5/8). Internals draw as I-BOS / I-CHOCH.
# Internal 3 = fastest confirmation at the live edge.
BOS_ENABLED = True
BOS_SWING_LENGTH = 25
BOS_INTERNAL_LENGTH = 3
BOS_SHOW_INTERNAL = True
# Same-level tolerance for swing confirmation (fraction of ATR(14)):
# taps within this band still confirm the swing.
BOS_SWING_TOL_ATR = 0.05

# FVG + IFVG (LuxAlgo detectFVG port + overlap inversion) — enabled.
# MIN_ATR_MULT drops sub-visual slivers (zone height < mult x ATR(14)).
# IFVG_MAX_GAP_BARS: first FVG must be this recent to invert.
# IFVG_MIN_OVERLAP_FRAC: overlap must cover this fraction of the smaller zone.
FVG_ENABLED = True
IFVG_ENABLED = True
FVG_MIN_ATR_MULT = 0.1
IFVG_MAX_GAP_BARS = 50
IFVG_MIN_OVERLAP_FRAC = 0.5
# FVG and IFVG detection can use zones formed just before the visible window;
# the chart itself remains limited to the requested bar count.
FVG_CONTEXT_BARS = 300

# OB + Breaker Blocks (LuxAlgo port + Luap status) — enabled.
# Swing lookback, last N zones per side, body-based zones option.
# Valid-OB gates (web Alchemist math): origin-candle liquidity sweep OR
# displacement break; same-side FVG overlap is entry confluence, not a
# validity gate (OB_REQUIRE_FVG=False). Zones near IDM tagged Decisional.
OB_ENABLED = True
OB_SWING_LENGTH = 10
OB_SHOW_LAST = 3
# OB/breaker detection gets extra history so blocks formed just before the
# visible chart window can still be recognized. Chart candles stay unchanged.
OB_CONTEXT_BARS = 300
OB_USE_BODY = False
OB_REQUIRE_FVG = False
OB_REQUIRE_SWEEP = True
OB_DISPLACEMENT_MULT = 1.5
OB_MARK_DECISIONAL = True

# Auto trendlines (LuxAlgo "Trendlines with Breaks" semantics) — enabled.
# Pivot fractal window, ATR slope multiplier, recent lines kept per side,
# forward window for break-retest scan.
TL_ENABLED = True
TL_PIVOT_LENGTH = 14
# Trendline pivots and break/retest state use extra history; rendered candles
# stay at the requested visible width.
TL_CONTEXT_BARS = 300
# Multi-scale apex windows: a close swing counts as an apex if it is the
# extreme of ANY of these symmetric windows, and the results are merged.
# Window 5 catches the local swings a channel is built from; window 14 keeps
# the major swings. (A 3-bar window is deliberately avoided: it produces
# short, steep noise segments that crowd out the meaningful lines.)
TL_PIVOT_WINDOWS = (5, 14)
TL_SLOPE_MULT = 1.0
TL_MAX_LINES = 8
TL_RETEST_BARS = 30
# Touch/collinearity tolerance for the point-to-point trendline (fraction
# of ATR(14)). A 3rd apex or validation touch within this band respects the
# line; the line itself is drawn through the close-price apexes.
TL_TOL_ATR = 0.25
# Channel slope-match tolerance (ATR fraction over 10 bars): two lines whose
# slopes differ by less than this form a channel pair.
TL_CHANNEL_PARALLEL_ATR = 0.2
# Wick penetration past the line (ATR fraction) that counts as a liquidity
# sweep (stop-hunt) rather than an ordinary touch.
TL_SWEEP_ATR = 0.5
# Body pivots anchor at CLOSE fractals (line-chart
# A/V apexes on the candle bodies — engulfing/engulfed swing points),
# wick pivots at high/low fractals. A bar that is both yields two anchors.
# REQUIRE_ENGULFING=False keeps any swing point (engulfing only grades
# continuation vs standard); True restricts anchors to engulfing/engulfed
# bars.
TL_BODY_PIVOTS = True
TL_REQUIRE_ENGULFING = False
# Web rule: trendlines never anchor at gap bars (cannot connect GAP SNR).
# Gap = |open - prev close| beyond TL_GAP_ATR_MULT x local ATR.
TL_SKIP_GAP_ANCHORS = True
TL_GAP_ATR_MULT = 0.1

# TS indicator display: the swept extreme must be a VISIBLE wick on
# candle1, not a body edge (a candle closing at its high has no upper
# wick to sweep). Both gates must pass on the swept side:
#   wick >= TS_MIN_WICK_BODY_FRAC * body  (protrudes past the body)
#   wick >= TS_MIN_WICK_RANGE_FRAC * range (visible against whole candle)
# Body frac 0.10 (was 0.25): a small-but-visible wick on a big impulse
# body counts (Oct02 10:00: 1.76 wick on 12.42 body = 14%); dust
# (0.1 on 5.0 = 2%) still fails, range leg backstops tiny bodies.
# Range frac 0.05 (was 0.10): Oct02 06:30 wick (0.98 of 11.16 range =
# 8.8%) is visibly a wick, not a body edge. Measured Sep28-Oct02:
# 0.10 -> 170 TS, 0.05 -> 188, 0.00 -> 192 (dust already dead elsewhere).
TS_MIN_WICK_BODY_FRAC = 0.10
TS_MIN_WICK_RANGE_FRAC = 0.05
# Anchor -> sweep window (bars). The variant taxonomy requires the range
# candle and the manipulation candle within this many bars of each other;
# inside-bar accumulation and multi-candle windows live inside it.
TS_MAX_BETWEEN = 5

# CRT (Candle Range Theory) — enabled. One candle defines the range (CRH/CRL);
# a later candle sweeps one boundary and closes back inside; the projection is
# toward the opposite boundary. Two variants: CLASSIC (strict 3-candle A-M-D)
# and INSIDE_BAR (the accumulation nests inside bars inside the anchor, which
# the community rates higher-probability — more liquidity banked at the level).
# The ATR gates are intentionally off (0.0): every candle is a candidate anchor
# and a sweep counts on price alone — the per-side caps below bound chart volume.
# Re-enable min_range_atr/min_sweep_atr (>0) if micro-ranges ever need gating.
CRT_ENABLED = True
CRT_MIN_RANGE_ATR = 0.0
CRT_MIN_SWEEP_ATR = 0.0
CRT_MIN_CLOSE_BACK_ATR = 0.0
# Longer runs than this are a range, not a compression: that anchor is skipped.
CRT_MAX_INSIDE_BARS = 6
# Opt-in: require a directional anchor (bullish CRT -> bearish range candle).
# Off by default — sources disagree on the anchor's required colour, and the
# sweep plus close-back-inside is the definition.
CRT_REQUIRE_DIRECTIONAL_ANCHOR = False
# Newest resolved (distributed/invalidated) setups kept per direction; live
# ones are always kept, bounded by CRT_MAX_LIVE_PER_SIDE.
CRT_MAX_PER_SIDE = 6
CRT_MAX_LIVE_PER_SIDE = 20
CRT_ATR_PERIOD = 14

# =============================================================================
# AGENT (agentic chart agent) — propose-only, perception-first
# =============================================================================
# IMPORTANT: two different switches, and they are not the same thing.
#   * AGENT_ENABLED (below) is the AUTOSTART switch. When True the server's
#     FastAPI startup hook boots the watchdog + agent loop for AGENT_SYMBOL. When
#     False the process never begins watching on its own.
#   * The store's ``agent.enabled`` (persisted per symbol under
#     agentic/state/<symbol>.json) is the RUNTIME gate. It is what the Agent
#     Panel / Settings tab toggles at runtime via POST /api/agent/enable|disable
#     and POST /api/settings/modules/agent. The panel writes both the store gate
#     and this registry's entry so the two can never disagree.
# A restart autostarts only when BOTH are true: AGENT_ENABLED lets the process
# begin, the store gate lets it keep watching.
#
# AGENT_MODE = "mock" runs the full loop against a scripted agent and spends
# nothing; "live" calls a vision model over the OpenAI-compatible chat API.
# The shipped default is **live**, targeting the shared OpenAI-compatible gateway
# in `.env`. Flip to "mock" for a zero-spend, provider-free run.
#
# AGENT_MODEL / AGENT_API_BASE / AGENT_API_KEY_ENV default to empty strings and
# inherit OPENAI_COMPATIBLE_MODEL_ID / OPENAI_COMPATIBLE_BASE_URL /
# OPENAI_COMPATIBLE_API_KEY. A non-empty value pins only that field. Mock mode
# does not resolve the gateway and remains provider-free.
#
# AGENT_HTTP_USER_AGENT is sent on every live request. Do not remove it: urllib's
# default "Python-urllib/3.x" is rejected at the edge by Cloudflare with HTTP 403
# / error code 1010 *before* authentication, so live mode fails for every turn
# unless the request carries an explicit User-Agent. The literal below must match
# agent_service.DEFAULT_USER_AGENT (the dataclass default and the fallback for a
# blank setting); keep the two in step.
#
# AGENT_STATE_DIR / AGENT_RENDER_DIR default (empty string) to agentic/state and
# agentic/renders inside the package; both are gitignored runtime output. Set
# them to move the agent's durable state (per-symbol JSON) or its rendered PNGs
# elsewhere (e.g. a mounted volume). AGENT_HTTP_TIMEOUT_S is the per-request read
# timeout for the live transport; the 180-second default lets a quiet model call
# reach its no-response retry threshold before the bounded transport backoff.
AGENT_ENABLED = False          # autostart the watchdog+loop at server start
AGENT_MODE = "live"            # "mock" (scripted agent, zero spend) | "live" (vision model)
AGENT_MODEL = ""               # "" = inherit OPENAI_COMPATIBLE_MODEL_ID
AGENT_SYMBOL = "XAUUSDm"
AGENT_TIMEFRAME = "M15"
#: A *screenshot*: 180 candles is the default view and MAX_BARS (180) the hard
#: ceiling — past price action is reached with `offset`, never by widening the
#: window beyond what the agent can actually parse.
AGENT_BARS = 180
AGENT_POLL_S = 15.0            # watchdog poll cadence
AGENT_API_BASE = ""            # "" = inherit OPENAI_COMPATIBLE_BASE_URL
AGENT_API_KEY_ENV = ""         # "" = inherit OPENAI_COMPATIBLE_API_KEY
AGENT_MAX_TOKENS = 65536        # per-call output cap; keep bounded separately from model context length
AGENT_TEMPERATURE = 0.0
#: The agent's leash, adjustable anytime. All are re-read from this module on
#: every turn, so an edit (or a restart) applies to the NEXT turn without any
#: other wiring — the loop never captures the value once.
#:   AGENT_MAX_TOOL_CALLS      — executed tool calls allowed in one turn (default 400).
#:   AGENT_MAX_TOOL_ROUNDS     — model round-trips allowed in one turn (default 100).
#:   AGENT_MAX_RENDERS_PER_TURN — total chart renders in one turn, INCLUDING the
#:                               turn's initial perception render. A further
#:                               render call is refused with "render_cap"; the
#:                               model is told why and proceeds on what it has.
AGENT_MAX_TOOL_CALLS = 400
AGENT_MAX_TOOL_ROUNDS = 100
AGENT_MAX_RENDERS_PER_TURN = 25
#: The turn-rate throttle (the store leash): how often a turn may even START.
#: These fire BEFORE any model call — a refusal shows on the panel as
#: "leash:min_turn_interval" / "leash:max_turns_per_hour" / "leash:max_turns_per_day"
#: with zero tool calls/proposals, because the turn never ran. All are re-read
#: live from this module on every start attempt:
#:   AGENT_MIN_TURN_INTERVAL_S — min seconds between two turns (0 = disabled).
#:   AGENT_MAX_TURNS_PER_HOUR  — turns allowed in any rolling hour.
#:   AGENT_MAX_TURNS_PER_DAY   — turns allowed per calendar day.
AGENT_MIN_TURN_INTERVAL_S = 60
AGENT_MAX_TURNS_PER_HOUR = 30
AGENT_MAX_TURNS_PER_DAY = 240
AGENT_HTTP_TIMEOUT_S = 180.0   # retry a live model call after 3 minutes without socket activity
AGENT_HTTP_USER_AGENT = "trading-bot-agent/1.0"  # must match agent_service.DEFAULT_USER_AGENT (Cloudflare 1010 blocks urllib's default)
AGENT_STATE_DIR = ""           # "" -> agentic/state (gitignored default)
AGENT_RENDER_DIR = ""          # "" -> agentic/renders (gitignored default)

# AGENT EXECUTION — propose_trade places REAL MT5 orders
#
# When AGENT_EXECUTE_TRADES is on, every fresh proposal the agent emits (bias,
# entry, SL, TP) is dispatched to the terminal as a pending order with that
# SL/TP attached — the broker-owned exit is the agent's exit. Orders are
# pending stop or limit (or stop-limit, see AGENT_ORDER_STYLE) chosen by which
# side of the market the entry sits on: a bullish entry above the ask is a
# BUY_STOP, otherwise a BUY_LIMIT; mirrored for sells.
#
# Volume is the FIXED lot in AGENT_FIXED_LOT — never risk-percent sizing. All
# of these are re-read on every sync, so an edit applies from the next turn on:
#   AGENT_EXECUTE_TRADES  — the master switch ( False = propose-only)
#   AGENT_FIXED_LOT       — the volume placed on every agent order
#   AGENT_ORDER_MAGIC     — the MT5 magic marking agent-originated orders
#   AGENT_ORDER_STYLE     — "auto" (limit/stop by market side) | "stop_limit"
#   AGENT_MAX_OPEN_ORDERS — cap on the agent's unsettled pending orders
AGENT_EXECUTE_TRADES = True
AGENT_FIXED_LOT = 0.01
AGENT_ORDER_MAGIC = 999777
AGENT_ORDER_STYLE = "auto"
AGENT_MAX_OPEN_ORDERS = 2

# The agent's strategy: one markdown playbook per strategy, whole-file injected
# into the system prompt (see agentic/strategy.py). Changing STRATEGY_ACTIVE
# takes effect on the next service boot — a turn never mixes strategies.
STRATEGY_DIR = "strategies"    # repo-relative (absolute also accepted)
STRATEGY_ACTIVE = "alchemy_mnsr"   # the .md (no extension) the agent runs

# =============================================================================
# LOGGING
# =============================================================================
LOG_DIR = "logs"
TRADE_LOG_FILE = "logs/trade_log.csv"
SIGNAL_LOG_FILE = "logs/signal_log.csv"
