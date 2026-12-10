# System Design â€” Luap SMC Indicator Suite (Standalone, Parts 1-13)

**Project:** agentic-trader  
**Author:** Bob (Software Architect)  
**Source:** `docs/prd.md` (Alice's PRD â€” incl. Section 9 dealing-range scope refinement AND Section 10 detection-order refinement) + `strategy_notes/luap smc/*.md` Parts 1-13 + `reference.md`  
**Status:** Draft â€” for review  
**Language:** English  
**Stack:** FastAPI backend + vanilla JS frontend (TradingView Lightweight Charts). No React/MUI/Tailwind/Vite/new build toolchain.

---

## 1. Implementation approach

### 1.1 Difficulty analysis

The Luap SMC indicator must be a **full separate build** based on the Luap strategy files (Parts 1-13). The hard constraints are:

- **Zero logic reuse:** `indicators/luap_smc_detector.py` must have ZERO imports from `idm_detector.py`, `bos_detector.py`, `ob_detector.py`, `liquidity_detector.py`, or any other existing indicator module. Every detection rule must be written fresh from the Luap Parts 1-13 markdown.
- **Fidelity to Luap rules:** valid pullback (Part 1), inside-bar exclusion (Part 1), IDM shifting on new extreme without taking current IDM (Part 3), BOS confirmed only after IDM sweep (Part 2), CHoCH on protected-level body-close break (Part 2), OrderFlow boxes = entire last opposite move before BOS (Part 4), OrderBlock = single valid OB candle with FVG gap + liquidity-grab wick (Parts 5-6), Eng LQD zone between IDM and Extreme POI (Parts 7/10), Extreme POI hierarchy OF â†’ OB â†’ wick (Part 11), Major vs Minor IDM (Part 12), Protected vs Weak highs/lows + single-leg trap (Part 13).
- **Recent complete sequence (PRD Section 10):** choose the newest true swept-liquidity event that links causally to a later BOS/CHoCH and valid range. A newer unfinished sweep cannot suppress an earlier complete sequence.
- **Per-part detectors:** Nine dedicated detector classes, one per logical Luap concept, all composing into a single `LuapSMCSuite` that returns a unified level list.
- **Operational parity:** same enable/disable flag (`LUAP_SMC_ENABLED`, gated independently of `INDICATORS_ENABLED`), same `/api/indicators?show_luap_smc=â€¦` query-param convention, same per-category level payload shape, same Lightweight Charts rendering path as existing indicators.
- **No new stack:** vanilla JS only; no React/MUI/Tailwind/Vite.

### 1.2 Selected approach (recent linked sequence)

Build a self-contained `indicators/luap_smc_detector.py` with per-part detectors and a sequence assembler. The assembler:

1. Detects recent IDM/liquidity sweeps (wick through the level and close back inside).
2. Tests candidates newest first for a later body-close BOS/CHoCH causally linked to that sweep. Temporal or price proximity alone is not a link.
3. Continues from the linked break to confirmed swing points and a valid active dealing range.
4. Selects the newest complete sequence. A newer unfinished sweep cannot hide an earlier complete sequence.
5. Pairs only opposite-side Protected boundaries with causal provenance. If no valid chain/range exists, return no range and a diagnostic; never fabricate boundaries.
6. Computes secondary POIs only within selected ranges, up to `LUAP_SMC_MAX_RANGES = 2`.

The suite preserves event identity and causal references across detectors. Physical `swing_side` (`high`/`low`) is independent of leg `direction` (`bullish`/`bearish`). It returns levels and explicit range geometry for rendering.

- Uses Python stdlib and pandas only; no imports from other indicator modules.
- Is invoked by `server.py` behind `show_luap_smc`, returning category `luap_smc`.
- Is rendered by `web/app.js` with IDM/BOS/CHoCH lines, POI zones, swing labels, and bounded dealing-range rectangles.

### 3.2 Recent linked-sequence pipeline (`LuapRecentAnchorDetector`)

**Step A — Swept-liquidity candidates:** detect wick-through plus close-back-inside sweeps; preserve IDM ID, sweep ID, and formation/sweep indices. Order recent candidates first.

**Step B — Causal structure link:** find a later body-close BOS/CHoCH whose source IDM/sweep and structural level relationship match. A proximity-only match is invalid. Continue searching past newer incomplete candidates.

**Step C — Swing provenance:** continue from the linked break into confirmed swing points. Part 13 marks the precise causal swing Protected; qualifying failed/targeted points may be Weak. Preserve `swing_side` separately from `direction` (for example, bullish break target may be a high while the protected HL is a low).

**Step D — Range construction:** pair the Part 13 causal Protected HL/LH with the opposite-side confirmed BOS target swing (HH/LL) from Part 2, when their event provenance belongs to the selected sequence. Derive lower/upper price using physical side. The notes define the causal Protected point and target swing, but not a policy for pairing arbitrary Protected points; do not invent one. If either linked boundary is unavailable, emit no range and explain why.

**Step E — Range contents:** include only IDM, linked BOS/CHoCH, boundary swings, and supported secondary elements belonging to selected ranges.
### 3.3 `LuapSMCLevel` dataclass â€” field contract

| Field | Type | Meaning |
|-------|------|---------|
| `level_type` | `LuapLevelType` | One of `idm_low`, `idm_high`, `bos`, `choch`, `orderflow`, `orderblock`, `eng_lqd`, `extreme_poi`, `protected`, `weak` |
| `direction` | `LuapDirection` | `bullish` / `bearish` leg direction |
| `price` | `float` | Level price (rounded to 3) |
| `time` | `int` | Unix time of formation bar |
| `formation_index` | `int` | iloc of the formation bar |
| `confirm_index` | `Optional[int]` | iloc of the confirmation/sweep/break bar |
| `end_index` | `Optional[int]` | iloc where the level life-cycle ends |
| `end_kind` | `str` | `"active"`, `"swept"`, `"broken"`, `"mitigated"` |
| `state` | `str` | `"ACTIVE"`, `"SWEPT"`, `"BROKEN"` |
| `tier` | `str` | `"major"` / `"minor"` (Part 12) |
| `sub_type` | `str` | `"major_idm"`, `"minor_idm"`, `"eng_lqd"`, `"extreme_poi"`, `"orderflow"`, `"orderblock"`, `"bos"`, `"choch"`, `"protected"`, `"weak"` |
| `rule` | `str` | Luap part number, e.g. `"luap_part_1"`, `"luap_part_3"`, â€¦ `"luap_part_13"` |
| `eng_lqd` | `bool` | Engineering Liquidity flag (Parts 7/10) |
| `forming_candle_indices` | `List[int]` | Bar indices involved in formation/resolution |
| `box_top` | `Optional[float]` | For zone types (orderflow, orderblock, eng_lqd, extreme_poi): zone top |
| `box_bottom` | `Optional[float]` | For zone types: zone bottom |
| `label` | `str` | Short chart tag, e.g. `"Major IDM"`, `"BOS"`, `"Eng LQD"` |
| `desc` | `str` | Human-readable description |
| `range_id` | `Optional[str]` | Selected dealing range identity; null when not in a selected valid range. |
| `event_id` / `source_event_id` | `Optional[str]` | Stable event identity and causal predecessor (sweep → break → swing). |
| `source_idm_index` / `sweep_index` / `source_break_index` | `Optional[int]` | Causal IDM, actual sweep, and BOS/CHoCH indices. |
| `swing_side` | `Optional[str]` | Physical `high`/`low`, distinct from bullish/bearish leg direction. |
| `event_id` / `source_event_id` | `Optional[str]` | Stable identity and causal predecessor ID. |


### 3.4 Per-part detector interfaces

Each detector class follows the same pattern:

```python
class XxxDetector:
    def __init__(self, df: pd.DataFrame, **kwargs) -> None: ...
    def detect(self) -> List[LuapSMCLevel]: ...
```

- `LuapPullbackDetector.detect()` â€” Part 1: scans for HH/LL target candles, excludes inside bars, emits `idm_low`/`idm_high` levels with `rule="luap_part_1"`.
- `LuapIDMDetector.detect()` â€” Part 3: takes pullbacks from `LuapPullbackDetector`, marks the first valid pullback extreme as IDM, shifts IDM on new extreme without taking current IDM, emits with `rule="luap_part_3"`.
- `LuapStructureDetector.detect()` â€” Part 2: confirms swing HH/LL only after IDM sweep; detects BOS (body-close break of confirmed swing) and CHoCH (body-close break of protected swing), emits `bos`/`choch` with `rule="luap_part_2"`.
- `LuapOrderFlowDetector.detect()` â€” Part 4: finds the entire last opposite move before each BOS, emits `orderflow` boxes with `rule="luap_part_4"`, checks mitigation.
- `LuapOrderBlockDetector.detect()` â€” Parts 5-6: finds the last opposite candle before the move within each OrderFlow, validates FVG gap + liquidity-grab wick, emits `orderblock` with `rule="luap_part_5"`/`"luap_part_6"`, marks mitigated.
- `LuapEngLQDDetector.detect()` â€” Parts 7/10: finds valid pullbacks between IDM and Extreme POI, emits `eng_lqd` zones with `rule="luap_part_7"`/`"luap_part_10"`, sets `eng_lqd=True`.
- `LuapExtremePOIDetector.detect()` â€” Part 11: builds OF â†’ OB â†’ wick hierarchy at the extreme, emits `extreme_poi` zones with `rule="luap_part_11"`, mitigation state.
- `LuapMajorMinorIDMDetector.detect()` â€” Part 12: tags each IDM as `major` (after BOS) or `minor` (before BOS), sets `tier`.
- `LuapProtectedWeakDetector.detect()` â€” Part 13: labels swing points as `protected` (caused BOS) or `weak` (failed), detects single-leg traps, emits `rule="luap_part_13"`.
- `LuapRecentAnchorDetector.detect_all()` — Section 10: selects the newest complete swept-liquidity -> causal BOS/CHoCH -> valid range sequence, preserving swing side and provenance; incomplete newer candidates do not suppress it.

### 3.5 API contract changes

`GET /api/indicators` gains query param:

| Param | Type | Default | Meaning |
|-------|------|---------|---------|
| `show_luap_smc` | `bool` | `True` (when `LUAP_SMC_ENABLED`) | include Luap SMC levels |

When `INDICATORS_ENABLED` is False the existing disabled payload is returned unchanged. When all `show_*` flags (including `show_luap_smc`) are false, the empty/disabled payload is returned.

Each Luap SMC level payload:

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
| `range_id` | `str\|null` | selected dealing range id |
| `event_id` / `source_event_id` | `str\|null` | stable identity and causal predecessor |
| `source_idm_index` / `sweep_index` / `source_break_index` | `int\|null` | linked IDM/sweep/break indices |
| `swing_side` | `"high"\|"low"\|null` | physical swing side; separate from leg direction |

Range payload: `ranges[]` contains `range_id`, numeric `low`/`high`, `start_time`/`end_time`, low/high boundary event IDs, source sweep ID, and source BOS/CHoCH ID. `analysis_status` and `analysis_reason` explain an empty result without manufacturing chart objects. Frontend uses this geometry to draw a bounded rectangle and groups linked levels by `range_id`. Existing categories are unchanged.

### 3.6 Config additions (`config/settings.py`)

```python
# Luap SMC indicator â€” standalone suite built from strategy_notes/luap smc/*.md
# Parts 1-13. Zero imports from existing indicator modules; all detection logic
# written fresh from the Luap strategy markdown.
# Newest complete swept-liquidity -> causal BOS/CHoCH -> range sequence per PRD Section 10.
LUAP_SMC_ENABLED = True          # master switch, independent of INDICATORS_ENABLED
LUAP_SMC_MAX_PER_SIDE = 8        # cap swept/broken history per direction (newest kept)
LUAP_SMC_MAX_RANGES = 2          # keep up to two most recent valid dealing ranges
# Per-part toggles (grouped under the master switch)
LUAP_SMC_PART_PULLBACK = True    # Part 1
LUAP_SMC_PART_IDM = True         # Part 3
LUAP_SMC_PART_STRUCTURE = True   # Part 2
LUAP_SMC_PART_ORDERFLOW = True   # Part 4
LUAP_SMC_PART_ORDERBLOCK = True  # Parts 5-6
LUAP_SMC_PART_ENG_LQD = True     # Parts 7/10
LUAP_SMC_PART_EXTREME_POI = True # Part 11
LUAP_SMC_PART_MAJOR_MINOR = True # Part 12
LUAP_SMC_PART_PROTECTED_WEAK = True # Part 13
```

### 3.7 No-imports audit approach

- `indicators/luap_smc_detector.py` must contain **zero** `import`/`from` statements referencing `indicators.idm_detector`, `indicators.bos_detector`, `indicators.ob_detector`, `indicators.liquidity_detector`, or any other `indicators.*` module.
- Allowed imports: `from __future__ import annotations`, `typing` (`List`, `Optional`, `Tuple`, `Dict`), `dataclasses` (`dataclass`, `field`), `enum` (`Enum`), `pandas as pd`.
- Audit method: grep the file for `from indicators.` and `import indicators` â€” must return zero matches. This is acceptance criterion AC-7.

---

## 4. Program call flow

See `docs/system_design-sequence-diagram.mermaid` for the full flow: request -> recent sweep candidates -> causal BOS/CHoCH link -> Part 13 swing provenance -> linked Protected/target range -> supported POIs -> API geometry/status -> chart rendering.

## 5. Anything UNCLEAR

1. **Per-part toggle granularity:** Should each Luap Part (1-13) have its own frontend toggle, or grouped into logical categories (Structure = Parts 1-3, POI = Parts 4-6, Entry = Parts 7-10, Labels = Parts 11-13)? Assumption: grouped per-part flags exist in config but frontend exposes a master switch plus per-group toggles initially; individual part toggles can be added later.
2. **Eng LQD / Extreme POI dependency:** Parts 7/10/11 conceptually depend on OrderFlow/OrderBlock detection. Since all logic is standalone, Eng LQD and Extreme POI are computed within `luap_smc_detector.py` using its own OF/OB scans (no cross-module imports). They are drawn regardless of whether the corresponding OF/OB parts are individually toggled off â€” the master switch gates the whole suite.
3. **Default switch state:** `LUAP_SMC_ENABLED = True` (default true) per user instruction. Frontend master switch mirrors this as `true`.
4. **Timeframe binding:** The user notes drawings are timeframe-bound. MVP is single-timeframe (current chart TF); no HTF parameter added to the API in v1. Parts 14-15 (top-down analysis) explicitly out of scope.
5. **reference.md content:** `reference.md` in `strategy_notes/luap smc/` is a LuxAlgo/Pine Script "AETHER FLOW SYSTEM" (by Fatich.id), not Luap-authored. Not used for v1 rules; Luap rules come from Parts 1-13 only.
6. **Range boundary policy:** Part 13 identifies the causal Protected HL/LH that led to the break; Part 2 identifies the confirmed target swing (HH/LL). The active range pairs those linked opposite-side points, using physical high/low provenance. The strategy notes do not specify a general algorithm for pairing arbitrary Protected swings, so no broader pairing is inferred.
7. **Causal provenance and range rendering:** levels preserve event/source IDs and sweep/break indices. `swing_side` is physical high/low, independent of bullish/bearish direction. `range_id` groups levels and explicit range geometry for chart drawing.












