# Tasks — Luap SMC Anchor-First Detection Pipeline (Parts 1-13)

**Project:** agentic-trader  
**Author:** Eve (Project Planner)  
**Status:** Draft — for review  
**Source:** `docs/prd.md` (Alice, incl. Section 9 dealing-range refinement AND Section 10 detection-order refinement), `docs/system_design.md` (Bob, incl. anchor-first pipeline `LuapRecentAnchorDetector` Steps A-D, `LuapSMCRangeFilter`, mermaid diagrams), `indicators/luap_smc_detector.py`, `server.py`, `web/app.js`  
**Complexity:** M (medium) — pipeline PRD → Design → Tasks → Coding → Testing applies  
**Owner of implementation:** Alex (Software Engineer)  
**Owner of QA:** Edward (QA Engineer)

---

## 1. Required Packages

No new third-party packages are required. The anchor-first refinement reuses existing dependencies only:

| Package | Role | Already installed? |
|---------|------|---------------------|
| `pandas` | OHLCV dataframe access in `indicators/luap_smc_detector.py` | Yes (existing deps) |
| Python stdlib (`typing`, `dataclasses`, `enum`, `__future__`) | Dataclasses, enums, type hints in detector | Yes (stdlib) |

**Constraint:** `indicators/luap_smc_detector.py` must continue to import **only** `from __future__ import annotations`, `typing`, `dataclasses`, `enum`, and `pandas as pd`. It must have **zero** imports from `indicators.idm_detector`, `indicators.bos_detector`, `indicators.ob_detector`, `indicators.liquidity_detector`, or any other `indicators.*` module.

No `pip install`, `pnpm install`, or new build toolchain is needed. Frontend remains vanilla JS + TradingView Lightweight Charts.

---

## 2. Logic Analysis — Per-File Changes

The files below match the system design's "File list" exactly (Section 2 of `docs/system_design.md`). `docs/prd.md`, `docs/system_design.md`, and the mermaid diagrams are reference only.

### 2.1 `config/settings.py` — MODIFY

**Current state:** Defines `LUAP_SMC_ENABLED = True`, `LUAP_SMC_MAX_PER_SIDE = 8`, `LUAP_SMC_MAX_RANGES = 2`, and per-part toggle flags.

**What to change:** No structural change needed — `LUAP_SMC_MAX_RANGES = 2` is already present per the system design (§3.6). Verify the flag exists and is imported by `server.py`.

- `LUAP_SMC_MAX_RANGES = 2` — keep only the two most recent dealing ranges
- `LUAP_SMC_ENABLED = True` — master switch, independent of `INDICATORS_ENABLED`
- Per-part toggle flags: `LUAP_SMC_PART_PULLBACK`, `LUAP_SMC_PART_IDM`, `LUAP_SMC_PART_STRUCTURE`, `LUAP_SMC_PART_ORDERFLOW`, `LUAP_SMC_PART_ORDERBLOCK`, `LUAP_SMC_PART_ENG_LQD`, `LUAP_SMC_PART_EXTREME_POI`, `LUAP_SMC_PART_MAJOR_MINOR`, `LUAP_SMC_PART_PROTECTED_WEAK`

**Imports:** None new. Reads existing flags.

**Dependency:** Foundation file. Must be done before server wiring and detector construction.

---

### 2.2 `indicators/luap_smc_detector.py` — REWRITE (anchor-first pipeline)

**Current state:** Contains nine standalone per-part detectors + `LuapSMCSuite` orchestrator + `LuapSMCRangeFilter`. `LuapSMCLevel` already has `range_id: Optional[str] = None`. `LuapSMCSuite.detect_all()` runs detectors sequentially (Part 1 → 3 → 2 → 4 → 5-6 → 11 → 7/10 → 12 → 13), then merges, dedupes, runs `LuapSMCRangeFilter` as a post-hoc range cap, then caps per side. No `LuapRecentAnchorDetector` exists.

**What to change:**

1. **`LuapSMCLevel` dataclass** — `range_id: Optional[str] = None` field already present. It is now assigned starting at the anchor IDM (Step A) by `LuapRecentAnchorDetector`, then refined/confirmed by `LuapSMCRangeFilter`.

2. **New class `LuapRecentAnchorDetector`** — orchestrates the anchor-first pipeline (PRD Section 10, Steps A-D):
   - `__init__(df: pd.DataFrame, **kwargs)`
   - `detect_all() -> List[LuapSMCLevel]`
   - **Step A — Anchor:** scan backward from the latest candle; find the most recent mitigated (swept) IDM (wick through IDM + close back inside previous range → state `swept`). Assign `range_id` starting here. No historical IDMs from past events are used as starting points.
   - **Step B — Trace forward to BOS:** from the anchor IDM, find the BOS it caused: the body-close confirmed BOS/CHoCH line prior to the swing point that the IDM sweep led into.
   - **Step C — Identify swing points:** from the BOS, identify Protected/Weak swing high/low boundaries (Part 13) that bound the dealing range.
   - **Step D — Secondary elements within the range:** compute OrderFlow (Part 4), OrderBlock (Parts 5-6), Eng LQD (Parts 7/10), Extreme POI (Part 11) only for elements falling inside the bounded dealing range.
   - Composes the nine per-part detectors in anchor-first order (not the old sequential order).

3. **`LuapSMCRangeFilter`** — kept as post-anchor range filter stage:
   - `__init__(df, max_ranges=2)`
   - `filter(levels) -> List[LuapSMCLevel]`
   - `_build_ranges(protected_swings) -> List[DealingRange]`
   - `_keep_recent_ranges(ranges, n) -> List[DealingRange]`
   - `_levels_in_range(levels, drange) -> List[LuapSMCLevel]`
   - `_annotate_range_id(levels, ranges) -> None`
   - Keeps only the `max_ranges` (2) most recent dealing ranges; annotates `range_id`; drops out-of-range levels.

4. **`LuapSMCSuite.detect_all()`** — now flows: detection → merge → de-dupe → `LuapRecentAnchorDetector.detect_all()` (anchor-first Steps A-D) → `LuapSMCRangeFilter.filter()` (max 2 ranges) → `_cap_per_side` → return.

5. **Dealing range definition:** bounded by confirmed Protected swing points from Part 13 (`LuapProtectedWeakDetector`). A dealing range spans from `min(low_index, high_index)` to `max(low_index, high_index)` in bar-index space.

6. **Per range, keep:** anchored IDM sweep (most-recent mitigated IDM), BOS prior to swing, swing point boundary (Protected/Weak), dealing range boundaries, Eng LQD (IDM variation — retained).

7. **Drop:** old/past IDMs outside the anchor chain, historical BOS/CHoCH not caused by the anchor, old swing labels outside bounded ranges, any level outside a kept dealing range, more than 2 dealing ranges.

**Imports allowed:** `from __future__ import annotations`, `typing` (`List`, `Optional`, `Tuple`, `Dict`), `dataclasses` (`dataclass`, `field`), `enum` (`Enum`), `pandas as pd`.

**Imports forbidden (zero tolerance):** `from indicators.`, `import indicators`, `import idm_detector`, `from idm_detector`, `import bos_detector`, `from bos_detector`, `import ob_detector`, `from ob_detector`, `import liquidity_detector`, `from liquidity_detector`.

**Dependency:** Depends on `config/settings.py` (`LUAP_SMC_MAX_RANGES`, `LUAP_SMC_MAX_PER_SIDE`, per-part flags). All detectors + suite are self-contained; no cross-imports between detector classes.

---

### 2.3 `server.py` — MODIFY (no new API endpoint)

**Current state:** Already imports `LuapSMCSuite` from `indicators.luap_smc_detector`, already has `show_luap_smc: bool = Query(True)` param, `luap_smc_on = LUAP_SMC_ENABLED and show_luap_smc` guard, and maps `LuapSMCLevel` fields to API payload dict. Already passes `max_ranges` to `LuapSMCSuite`. Already maps `range_id` into the API level dict.

**What to change:** Verify that `max_ranges=LUAP_SMC_MAX_RANGES` is passed when instantiating `LuapSMCSuite(df, max_per_side=..., max_ranges=...)`. Verify `range_id` is mapped into the API level dict (for debugging; frontend does not use it for rendering v1). No new API endpoint or query param needed — existing `show_luap_smc` carries the already anchor-first + range-filtered levels.

**Dependency:** Depends on `config/settings.py` (flags + `LUAP_SMC_ENABLED` + `LUAP_SMC_MAX_RANGES`), `indicators/luap_smc_detector.py` (`LuapSMCSuite`, `LuapRecentAnchorDetector`).

---

### 2.4 `web/app.js` — MODIFY (verify only; no new rendering logic needed)

**Current state:** Already has `LUAP_SMC_ENABLED` constant, `state.indicators.luap_smc`, `show_luap_smc` fetch param, `wantLUAP_SMC` in `anyIndicatorOn`, `toggleLUAP_SMC` change listener, `badge-luap-smc` in `renderLevelsTable`, and `renderVisualRaysAndMarkers` branch for `luap_smc` per sub_type.

**What to change:**
- Verify the existing per-sub-type rendering in `renderVisualRaysAndMarkers` handles the anchor-first filtered list correctly (all returned levels are already inside the two most recent dealing ranges, server-side).
- No new rendering logic needed — levels arrive pre-filtered from the backend.
- Confirm `levelTag` returns `"L-SMC"` for `luap_smc`.
- Confirm `badge-luap-smc` applied in `renderLevelsTable`.
- Confirm `show_luap_smc` fetch param present.
- Confirm `toggleLUAP_SMC` change listener guards on `LUAP_SMC_ENABLED`.

**Dependency:** Depends on `server.py` (API response shape — already anchor-first + range-filtered server-side).

---

### 2.5 `web/index.html`, `web/agenticdashboard.html`, `web/style.css` — NO CHANGE

**Current state:** Already have Luap SMC toggle card/badge (`badge-luap-smc`), toggle checkbox, and description text.

**What to change:** None. The toggle/badge/UI already exists; since filtering happens server-side (anchor-first + range cap), the frontend renders whatever levels the API returns (already limited to two most recent dealing ranges, anchored on the most recent mitigated IDM).

**Dependency:** None beyond `web/app.js` wiring (already present).

---

### 2.6 `docs/prd.md`, `docs/system_design.md`, mermaid diagrams — REFERENCE ONLY

No changes. These are inputs to this task list.

---

## 3. Prioritized Task List

Ordered by dependency, reflecting the anchor-first pipeline order (Anchor → BOS → Swing → Secondary elements → Range filter → API → Frontend). All tasks owned by Alex (Software Engineer). Effort in t-shirt size.

| ID | Task | File(s) | Depends on | Effort | Acceptance Criteria |
|----|------|---------|------------|--------|---------------------|
| **a** | Verify `LUAP_SMC_MAX_RANGES = 2` in config | `config/settings.py` | — | XS | `LUAP_SMC_MAX_RANGES = 2` defined; `LUAP_SMC_ENABLED`, `LUAP_SMC_MAX_PER_SIDE` unchanged |
| **b** | Implement `LuapRecentAnchorDetector` (Steps A-D anchor-first pipeline) | `indicators/luap_smc_detector.py` | a | L | Step A anchors on most recent mitigated IDM scanning backward from latest candle; Step B traces forward to BOS; Step C identifies Protected/Weak swing boundaries; Step D computes secondary elements only inside bounded ranges; `range_id` assigned starting at anchor; zero cross-imports |
| **c** | Verify/keep `LuapSMCRangeFilter` as post-anchor stage (max 2 ranges, range_id) | `indicators/luap_smc_detector.py` | b | S | `_keep_recent_ranges` keeps exactly 2 most recent; `_annotate_range_id` sets `range_id` on in-range levels; out-of-range levels dropped |
| **d** | Wire `LuapRecentAnchorDetector` into `LuapSMCSuite.detect_all()` | `indicators/luap_smc_detector.py` | b, c | S | `detect_all()` flow: detect → merge → dedupe → `LuapRecentAnchorDetector.detect_all()` → `LuapSMCRangeFilter.filter()` → `_cap_per_side` → return; max 2 dealing ranges in output |
| **e** | `server.py` wiring: pass `max_ranges`, map `range_id` | `server.py` | d | XS | `max_ranges=LUAP_SMC_MAX_RANGES` passed to `LuapSMCSuite`; `range_id` mapped into API level dict; `show_luap_smc` param unchanged |
| **f** | Frontend verify (`web/app.js`) | `web/app.js` | e | XS | Rendering handles anchor-first filtered levels; `show_luap_smc` fetch param present; `toggleLUAP_SMC` guards on `LUAP_SMC_ENABLED`; `badge-luap-smc` applied |
| **g** | Unit/integration tests for anchor-first pipeline | `tests/` | d | M | Detection starts from most recent mitigated IDM (not oldest); `range_id` ordering correct; max 2 ranges; old IDMs outside anchor chain dropped; Eng LQD retained inside active range |
| **h** | `py_compile` + zero-imports audit re-verification | `indicators/luap_smc_detector.py` | b, c, d | XS | `py_compile` passes; grep for `from indicators.` / `import indicators` returns empty; `range_id` field present; `LuapRecentAnchorDetector` class present |

**Execution order:** a → b → c → d → e → f → g → h

---

## 4. Full API Spec

`GET /api/indicators` — existing endpoint, no new route.

**Query param:**

| Param | Type | Default | Meaning |
|-------|------|---------|---------|
| `show_luap_smc` | `bool` | `True` (when `LUAP_SMC_ENABLED`) | include Luap SMC levels |

**Response:** Existing categories unchanged. When `show_luap_smc=true` and `LUAP_SMC_ENABLED=true`, the response includes category `"luap_smc"` with levels already anchor-first filtered (most recent mitigated IDM chain) and range-capped (max 2 dealing ranges).

**Each Luap SMC level payload:**

| Key | Type | Notes |
|-----|------|-------|
| `category` | `str` | `"luap_smc"` |
| `type` | `str` | e.g. `"IDM_LOW (bullish)"`, `"BOS (bullish)"`, `"ORDERFLOW"` |
| `rule` | `str` | `"luap_part_N"` |
| `tier` | `str` | `"major"` / `"minor"` |
| `sub_type` | `str` | `"major_idm"` / `"minor_idm"` / `"eng_lqd"` / `"extreme_poi"` / `"orderflow"` / `"orderblock"` / `"bos"` / `"choch"` / `"protected"` / `"weak"` |
| `price` | `float` | rounded to 3 |
| `state` | `str` | `"ACTIVE"` / `"SWEPT"` / `"BROKEN"` |
| `direction` | `str` | `"bullish"` / `"bearish"` |
| `time` | `int` | unix time of formation bar |
| `end_time` | `int\|null` | sweep/break/mitigation bar time or null |
| `end_kind` | `str` | `"active"` / `"swept"` / `"broken"` / `"mitigated"` |
| `confirm_index` | `int\|null` | confirmation bar index |
| `eng_lqd` | `bool` | Engineering Liquidity flag |
| `forming_candle_indices` | `List[int]` | bar indices involved |
| `box_top` / `box_bottom` | `float\|null` | zone bounds for zone types |
| `desc` | `str` | human-readable label |
| `range_id` | `str\|null` | dealing range id the level belongs to |

Existing categories unchanged — regression guard.

---

## 5. Shared Knowledge

- **Anchor on most recent mitigated IDM:** Detection starts by scanning backward from the latest candle to find the most recent mitigated (swept) IDM. This is the anchor; `range_id` assignment starts here. No historical IDMs from past events are used as starting points.
- **Pipeline order (Steps A-D):** Anchor (most recent mitigated IDM) → Trace forward to BOS → Identify Protected/Weak swing boundaries → Secondary elements (OrderFlow/OrderBlock/Eng LQD/Extreme POI) only within bounded ranges.
- **Max 2 dealing ranges:** `LuapSMCRangeFilter` keeps only the two most recent dealing ranges by `max_index` descending. If fewer than 2 ranges exist, the available ones are kept (non-empty).
- **`range_id` on every kept level:** Every level that survives filtering carries a `range_id` tying it to a kept dealing range. Dropped levels have `range_id = None`.
- **Eng LQD retained:** Eng LQD is an IDM variation but is explicitly retained inside the active dealing range (per user requirement).
- **Per range survivors:** anchored IDM sweep, BOS prior to swing, swing boundary (Protected/Weak), dealing range boundaries, Eng LQD.
- **Dropped:** old/past IDMs outside the anchor chain, historical BOS/CHoCH not caused by the anchor, old swing labels outside bounded ranges, any level outside a kept dealing range, more than 2 dealing ranges.
- **No-imports constraint unchanged:** `indicators/luap_smc_detector.py` must have ZERO imports from `idm_detector.py`, `bos_detector.py`, `ob_detector.py`, `liquidity_detector.py`, or any `indicators.*` module. Allowed imports: `from __future__ import annotations`, `typing`, `dataclasses`, `enum`, `pandas as pd`.
- **All comments in English.**
- **Frontend receives pre-filtered levels:** All filtering (anchor-first + range cap) happens server-side. The frontend renders whatever levels the API returns — no client-side range logic needed.

---

## 6. Anything UNCLEAR

1. **`LuapRecentAnchorDetector` not in class diagram:** The system design's class diagram (`docs/system_design-class-diagram.mermaid`) does not list `LuapRecentAnchorDetector` as a class, but sections 3.2 and 3.4 describe it as orchestrating Steps A-D. Assumption: it is implemented as a class in `indicators/luap_smc_detector.py` even if not drawn in the class diagram.

2. **Step A "mitigated IDM" definition:** Step A scans for the most recent IDM whose sweep condition is met (wick through IDM + close back inside previous range → state `swept`). The current detector marks IDM state as `"ACTIVE"` initially; the sweep/broken state is determined later. Assumption: Step A identifies IDMs where price wick-through + close-back-inside occurred after formation, using close-based comparison.

3. **Step B "BOS caused by anchor IDM":** The BOS must be the body-close confirmed break immediately following the IDM sweep within the same dealing range context. Assumption: `LuapStructureDetector` output (BOS events) is filtered to find the BOS occurring after the anchor IDM's sweep index.

4. **Step C swing point pairing:** Dealing ranges are bounded by consecutive opposite-side Protected swings (low-high or high-low). Assumption: Part 13 emits at least two Protected swings (one low, one high) within the lookback window; if fewer exist, no range is kept (intentional — no noise outside a confirmed range).

5. **`range_id` on API payload:** `range_id` is mapped into the API level dict for debugging but the frontend does not use it for rendering v1 — it renders all returned levels (already filtered server-side). This may be revisited for per-range styling later.

6. **Anchor vs range filter interaction:** `LuapRecentAnchorDetector` already limits output to the most recent mitigated IDM chain; `LuapSMCRangeFilter` then caps at max 2 ranges and annotates `range_id`. Assumption: the anchor detector's output is already within 1-2 ranges, so the range filter is a safety cap rather than the primary filter.
