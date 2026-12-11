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

The Luap SMC indicator is the dashboard-specific strategy layer based on the Luap notes. The current market-structure requirements below supersede earlier body-close and range-box assumptions in this draft:

- **Structure isolation:** Luap may reuse standalone swing candidates, but its BOS/CHoCH events are accepted only after the latest valid IDM in the active leg is mitigated. Luap-specific wick-break handling must not change standalone BOS behavior.
- **Fidelity to Luap rules:** valid pullback (Part 1), inside-bar exclusion (Part 1), IDM shifting on new extreme without taking current IDM (Part 3), BOS/CHoCH accepted only after active-leg IDM mitigation; wick or body breaks count for Luap, OrderFlow boxes = entire last opposite move before BOS (Part 4), OrderBlock = single valid OB candle with FVG gap + liquidity-grab wick (Parts 5-6), Eng LQD zone between IDM and Extreme POI (Parts 7/10), Extreme POI hierarchy OF â†’ OB â†’ wick (Part 11), Major vs Minor IDM (Part 12), Protected vs Weak highs/lows + single-leg trap (Part 13).
- **Per-part detectors:** Nine dedicated detector classes, one per logical Luap concept, all composing into a single `LuapSMCSuite` that returns a unified level list.
- **Operational parity:** same enable/disable flag (`LUAP_SMC_ENABLED`, gated independently of `INDICATORS_ENABLED`), same `/api/indicators?show_luap_smc=â€¦` query-param convention, same per-category level payload shape, same Lightweight Charts rendering path as existing indicators.
- **No new stack:** vanilla JS only; no React/MUI/Tailwind/Vite.

### 1.2 Selected approach (IDM-gated structure events)

Build a self-contained `indicators/luap_smc_detector.py` with per-part detectors and a sequence assembler. The structure pipeline:

1. Detects valid IDM candidates and keeps the newest unmitigated pullback in the active leg.
2. Uses external swing candidates from the standalone BOS engine without changing its behavior.
3. Accepts a Luap BOS/CHoCH only after the active leg IDM is strictly breached by wick or body.
4. Consumes that mitigation after one structure event; additional pivots/range candidates cannot duplicate the event. A new IDM formed after the event must be mitigated before another event is accepted.
5. Uses accepted structure events to advance internal leg/dealing-range state; no dealing-range rectangle is rendered.
6. Displays only POI (OB/OF), IDM `x`, and external BOS/COCH chart annotations. The 50% retracement filter is not part of this refinement.

The suite uses accepted structure events to advance its internal leg/dealing-range state. The chart API returns supported levels, but does not draw dealing-range rectangles or separate swing-point labels.

- Uses Python and pandas; Luap consumes candidate swings from the unchanged standalone BOS engine and applies its own IDM mitigation gate.
- Is invoked by `server.py` behind `show_luap_smc`, returning category `luap_smc`.
- Is rendered by `web/app.js` with IDM `x`, POI zones, and external BOS/COCH lines; swing labels and range rectangles are hidden.

### 3.2 IDM-gated structure pipeline (`LuapStructureDetector`)

1. Detect valid IDM levels and use the newest valid pullback in each active leg; a newer unmitigated pullback replaces the older IDM.
2. Obtain external swing candidates from `BOSDetector` with Luap's wick-break setting. This does not modify standalone indicator behavior.
3. Before accepting a candidate, select the newest eligible IDM formed after the prior accepted structure event. Require a strict wick breach before the candidate break; a body close beyond the level also qualifies.
4. Match a continuation BOS to the current leg direction and a CHoCH to an IDM from the bias being reversed.
5. Consume each IDM mitigation after one accepted BOS/CHoCH. Reject further candidates until a new valid IDM forms and is mitigated.
6. Use accepted structure events to advance the internal dealing-range state. The chart displays no range rectangle or standalone swing labels.

The 50% retracement filter is excluded from this refinement. Internal `I-BOS` / `I-COCH` tags remain hidden.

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
- `LuapStructureDetector.detect()` ? Part 2: accepts external structure candidates only after the latest active-leg IDM is mitigated; counts wick/body breaks and consumes each mitigation after one BOS/CHoCH.
- `LuapOrderFlowDetector.detect()` â€” Part 4: finds the entire last opposite move before each BOS, emits `orderflow` boxes with `rule="luap_part_4"`, checks mitigation.
- `LuapOrderBlockDetector.detect()` â€” Parts 5-6: finds the last opposite candle before the move within each OrderFlow, validates FVG gap + liquidity-grab wick, emits `orderblock` with `rule="luap_part_5"`/`"luap_part_6"`, marks mitigated.
- `LuapEngLQDDetector.detect()` â€” Parts 7/10: finds valid pullbacks between IDM and Extreme POI, emits `eng_lqd` zones with `rule="luap_part_7"`/`"luap_part_10"`, sets `eng_lqd=True`.
- `LuapExtremePOIDetector.detect()` â€” Part 11: builds OF â†’ OB â†’ wick hierarchy at the extreme, emits `extreme_poi` zones with `rule="luap_part_11"`, mitigation state.
- `LuapMajorMinorIDMDetector.detect()` â€” Part 12: tags each IDM as `major` (after BOS) or `minor` (before BOS), sets `tier`.
- `LuapProtectedWeakDetector.detect()` â€” Part 13: labels swing points as `protected` (caused BOS) or `weak` (failed), detects single-leg traps, emits `rule="luap_part_13"`.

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

The API returns Luap levels with their event indices. Any internal dealing-range state is used for sequencing only; the frontend does not render a range rectangle.

### 3.6 Config additions (`config/settings.py`)

```python
# Luap SMC indicator â€” standalone suite built from strategy_notes/luap smc/*.md
# Luap structure candidates require one active-leg IDM mitigation per event.
# Wick and body breaks count in Luap; standalone BOS behavior is unchanged.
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

### 3.7 Structure isolation and visible output

- Luap reuses the standalone BOS engine only to propose external swing-break candidates. Luap applies its own IDM mitigation requirement and one-event-per-mitigation lifecycle.
- Keep `indicators/bos_detector.py` standalone behavior unchanged.
- The dashboard shows only POI (`OB`/`OF`), IDM (`x`), and external BOS/COCH annotations. Do not show dealing-range rectangles, swing-point labels, or internal structure tags.
- The 50% retracement filter is not part of this update.

---

## 4. Program call flow

See `docs/system_design-sequence-diagram.mermaid` for the full flow: request -> valid IDMs -> latest IDM wick/body mitigation -> one external BOS/CHoCH event -> updated internal leg state -> supported POIs -> API levels -> chart rendering.

## 5. Anything UNCLEAR

1. **Per-part toggle granularity:** Should each Luap Part (1-13) have its own frontend toggle, or grouped into logical categories (Structure = Parts 1-3, POI = Parts 4-6, Entry = Parts 7-10, Labels = Parts 11-13)? Assumption: grouped per-part flags exist in config but frontend exposes a master switch plus per-group toggles initially; individual part toggles can be added later.
2. **Eng LQD / Extreme POI dependency:** Parts 7/10/11 conceptually depend on OrderFlow/OrderBlock detection. Since all logic is standalone, Eng LQD and Extreme POI are computed within `luap_smc_detector.py` using its own OF/OB scans (no cross-module imports). They are drawn regardless of whether the corresponding OF/OB parts are individually toggled off â€” the master switch gates the whole suite.
3. **Default switch state:** `LUAP_SMC_ENABLED = True` (default true) per user instruction. Frontend master switch mirrors this as `true`.
4. **Timeframe binding:** The user notes drawings are timeframe-bound. MVP is single-timeframe (current chart TF); no HTF parameter added to the API in v1. Parts 14-15 (top-down analysis) explicitly out of scope.
5. **reference.md content:** `reference.md` in `strategy_notes/luap smc/` is a LuxAlgo/Pine Script "AETHER FLOW SYSTEM" (by Fatich.id), not Luap-authored. Not used for v1 rules; Luap rules come from Parts 1-13 only.
6. **Range boundary policy:** Part 13 identifies the causal Protected HL/LH that led to the break; Part 2 identifies the confirmed target swing (HH/LL). The active range pairs those linked opposite-side points, using physical high/low provenance. The strategy notes do not specify a general algorithm for pairing arbitrary Protected swings, so no broader pairing is inferred.
7. **Structure state and visible chart:** accepted BOS/CHoCH events advance the internal leg. The frontend shows only POI (`OB`/`OF`), IDM `x`, and external BOS/COCH lines; it draws no dealing-range box or swing-point labels.












