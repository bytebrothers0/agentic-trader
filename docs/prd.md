# PRD — Luap SMC Indicator Suite (Standalone, Parts 1-13)

**Language:** English  
**Programming Language / Stack:** Python (FastAPI backend), vanilla JavaScript frontend, TradingView Lightweight Charts — existing dashboard stack (NOT React/MUI/Tailwind/Vite)  
**Project Name:** agentic-trader  
**Document:** `docs/prd.md`  
**Owner:** Alice (Product Manager)  
**Status:** Draft — for review  

---

## 1. Restated Original Requirements

> "we want the luap smc indicator to be a full separate build on its own based on the strategy files, do not port any indicator logic from anywhere, example the current orderblock indicator might have a different orderblock definition and detection logic from luap's strategy, so yeah you know what i mean right, a full indicator suite based on luap files, from part 1 to part 15, what needs to be drawn on the chart make sure its there, except for top down analysis, because the indicator drawings is timeframe bound, but on that timeframe make it show the luap smc strategy, eg pois on that timeframe, the bos/coch, the inducment take and many more, you get what i mean go !!"

**Interpretation:** Build a brand-new, standalone "Luap SMC" indicator suite that renders directly on the main dashboard chart. All detection logic must be written fresh from the strategy markdown files in `strategy_notes/luap smc/` (Parts 1-13 + `reference.md`). No detection logic may be imported, ported, or adapted from existing indicator modules (`idm_detector.py`, `bos_detector.py`, `ob_detector.py`, `liquidity_detector.py`, etc.). Parts 14-15 (Top-Down Analysis) are explicitly OUT OF SCOPE. On a single selected timeframe, the indicator must draw: POIs (OrderFlow boxes, OrderBlock rectangles, Eng LQD zones, Extreme POI zones), BOS/CHoCH lines, IDM levels with Major/Minor tiering, sweep vs break states, and protected/weak high/low labels.

---

## 2. Language & Project Info

| Field | Value |
|-------|-------|
| Language | English |
| Programming Language | Python (backend), JavaScript (frontend) |
| Framework | FastAPI + vanilla JS; TradingView Lightweight Charts |
| Project Name | agentic-trader |
| Complexity | M (medium) |
| Original Requirement | Standalone Luap SMC indicator suite from `strategy_notes/luap smc/` Parts 1-13; no porting of existing indicator logic; Parts 14-15 out of scope |

---

## 3. Goal / Problem Statement

Traders following the Luap SMC strategy (Parts 1-13) need a visual indicator suite that plots exactly what the strategy defines — valid pullbacks, IDM levels, BOS/CHoCH structure, inducement (IDM), OrderFlow boxes, OrderBlock rectangles, Engineering Liquidity zones, Extreme POI zones, sweep vs break states, Major vs Minor IDM tiering, and protected vs weak high/low labels — on a single timeframe.

The existing dashboard indicators (`idm_detector.py`, `bos_detector.py`, `ob_detector.py`, etc.) implement different definitions of these concepts. Reusing them would produce incorrect levels that do not match the Luap strategy. The solution must therefore be a completely separate, standalone build written purely from the Luap strategy markdown files, with its own detection logic, its own API surface, and its own frontend rendering — integrated into the existing FastAPI + vanilla JS dashboard without introducing React/MUI/Tailwind or any new build toolchain.

---

## 4. Scope

### In Scope (Parts 1-13)

| Part | Concept | What gets DRAWN on the chart |
|------|---------|------------------------------|
| Part 1 | Valid Pullback Identification | Target candle (HH in uptrend / LL in downtrend); inside-bar exclusion marker; pullback confirmation line |
| Part 2 | Market Structure Mapping | One BOS/CHoCH event per active-leg IDM mitigation; wick or body breaks count. |
| Part 3 | Inducement (IDM) | IDM horizontal level (first valid pullback extreme); IDM-shifting annotation when a new extreme is made without taking IDM |
| Part 4 | OrderFlows (OF) | Large rectangle covering the entire last opposite move before structural break |
| Part 5 | OrderBlocks (OB) | Small rectangle on the valid OB candle (last opposite candle before the move) |
| Part 6 | Valid Orderblock Identification | OB rectangle with liquidity-grab wick highlight + FVG gap marker; mitigated OB shown as faded |
| Part 7 | Engineering Liquidity (Eng LQD) | Eng LQD zone between IDM and Extreme POI; sweep-of-Eng-LQD-into-Extreme flag |
| Part 8 | IDM Sweep Entry Module | Sweep marker (wick through IDM + close back inside) vs break marker (body close through IDM); entry-trigger candle highlight |
| Part 9 | Decisional POI Mitigation | Decisional POI label on the unmitigated OB/OF responsible for the most recent BOS |
| Part 10 | Eng LQD Sweep Entry Module | Eng LQD sweep trigger into Extreme POI; rejection/displacement marker at Extreme |
| Part 11 | Extreme POI Mitigation | Extreme POI zone hierarchy: OrderFlow (primary), OrderBlock (secondary), wick shadow (refinement); mitigation state |
| Part 12 | Major vs Minor IDM | IDM level tier label ("Major IDM" vs "Minor IDM"); visual distinction (thickness/color) |
| Part 13 | Protected vs Weak highs/lows | "Protected" label on swing points that caused BOS; "Weak" label on failed extremes; single-leg trap annotation |

### Out of Scope

- **Part 14: Top-Down Analysis Workflow** — HTF/LTF multi-timeframe synchronization is explicitly excluded by the user ("the indicator drawings is timeframe bound").
- **Part 15: Real Chart Case Study** — live demonstration workflow, excluded for the same reason.
- No importing or porting of detection logic from `idm_detector.py`, `bos_detector.py`, `ob_detector.py`, `liquidity_detector.py`, or any other existing indicator module.
- No React, MUI, Tailwind, Vite, or new build toolchain.

---

## 5. Product Definition

### 5.1 Product Goals (3 orthogonal)

1. **Luap fidelity** — Every drawn element (POI, BOS/CHoCH line, IDM level, OrderFlow box, OrderBlock rectangle, Eng LQD zone, Extreme POI zone, sweep/break state, Major/Minor tier, protected/weak label) must match the exact IF/THEN rules in Luap Parts 1-13, written fresh from the strategy markdown files.
2. **Zero-logic-reuse / standalone** — No detection logic may be imported, ported, or adapted from any existing indicator module. The suite has its own detector, its own API endpoint/param, and its own frontend rendering path.
3. **Dashboard integration parity** — The suite must plug into the existing FastAPI + vanilla JS dashboard using the same enable/disable toggle pattern, query-param convention (`show_*`), per-category level payload, and Lightweight Charts ray/box/label rendering as existing indicators — without introducing a new UI framework or build step.

### 5.2 User Stories (P0/P1/P2)

| ID | As a [role] | I want [feature] | So that [benefit] | Priority |
|----|-------------|------------------|-------------------|----------|
| US-1 | Dashboard trader | A master "Luap SMC" toggle in the indicator settings drawer plus per-part toggles (pullback/IDM, BOS/CHoCH, OrderFlow, OrderBlock, Eng LQD, Extreme POI, Major/Minor tier, protected/weak labels) | I can enable the whole suite or individual drawn elements like every other indicator | P0 |
| US-2 | Dashboard trader | IDM levels drawn as horizontal rays, colour-coded by direction (bullish=green, bearish=red) and state (active=solid, swept=dashed/faded, broken=thin gray), with tier labels "Major IDM"/"Minor IDM" | I can see inducement levels, whether they were swept or broken, and their probability tier at a glance | P0 |
| US-3 | Dashboard trader | The active leg IDM must be wick/body mitigated before one BOS/CHoCH event is accepted; standalone BOS behavior stays unchanged. | I can read structure without duplicate break labels | P0 |
| US-4 | Dashboard trader | OrderFlow rectangles (full last opposite move before BOS) and OrderBlock rectangles (single valid OB candle with FVG gap + liquidity-grab wick) | I can see the institutional "container" zone and the precise entry candle | P0 |
| US-5 | Dashboard trader | Eng LQD zones (between IDM and Extreme POI) and Extreme POI zones (OF → OB → wick refinement hierarchy) with mitigation state | I can identify the highest-probability setup (Eng LQD sweep into Extreme) and know when the extreme is mitigated | P1 |
| US-6 | Dashboard trader | Protected vs Weak high/low labels plus single-leg trap annotation on swing points | I know where stops are truly located and which levels are likely to be swept | P1 |
| US-7 | System operator | Configure the suite via `config/settings.py` flags (`LUAP_SMC_ENABLED`, `LUAP_SMC_MAX_PER_SIDE`, per-part toggles) imported by the FastAPI backend | I can enable/disable the suite without code changes or frontend rebuilds | P2 |
| US-8 | Dashboard trader | The Luap SMC category exposed via the existing `/api/indicators?show_luap_smc=…` query param alongside other `show_*` flags | I control payload size and which categories load, consistent with existing indicators | P1 |

### 5.3 Competitive Analysis

| Product | Pros | Cons |
|---------|------|------|
| TradingView community SMC indicators (Pine Script) | Rich visual set; widely used | Pine Script only; not tied to our backend data model; no Luap-specific two-candle pullback or IDM-shift-on-extreme logic |
| LuxAlgo SMC / OB suite | Polished OB/FVG rendering | Proprietary, expensive, closed logic; different OB definition from Luap; no Major/Minor IDM split |
| Inner Circle Trader (ICT) concepts (manual) | Industry-reference SMC semantics | Manual, not automated; no dashboard integration |
| Existing `idm_detector.py` / `bos_detector.py` / `ob_detector.py` | Already integrated with our FastAPI + Lightweight Charts dashboard | **Cannot be reused** — different definitions from Luap (user constraint: no porting); no OrderFlow box, Eng LQD, or Extreme POI hierarchy |
| **Our Target Product** (Luap SMC standalone suite) | Native to our FastAPI + vanilla JS stack; encodes all Luap Parts 1-13 exactly; standalone detection; Major/Minor tiering; Eng LQD + Extreme POI hierarchy | New code to maintain; adds toggles to settings |

### 5.4 Competitive Quadrant Chart

```mermaid
quadrantChart
    title Luap SMC Indicator Suite vs Alternatives
    x-axis Low Luap Structural Fidelity --> High Luap Structural Fidelity
    y-axis Low Integration Effort --> High Integration Effort
    "TradingView community SMC": [0.6, 0.2]
    "LuxAlgo SMC/OB suite": [0.3, 0.1]
    "Manual ICT concepts": [0.9, 0.9]
    "Existing idm/bos/ob detectors": [0.4, 0.8]
    "Our Target Product (Luap SMC standalone)": [0.95, 0.6]
```

---

## 6. Technical Specifications

### 6.1 Requirements Analysis

The Luap SMC indicator suite spans backend detection, configuration, API exposure, and frontend rendering. All detection logic is written fresh from `strategy_notes/luap smc/` Parts 1-13. The following table maps each Luap Part to its detection requirement and chart drawing:

| Luap Part | Concept | Detection logic (fresh, standalone) | Chart drawing |
|-----------|---------|-------------------------------------|---------------|
| Part 1 | Valid Pullback Identification | Target-candle HH/LL tracking; inside-bar exclusion; pullback confirmed when subsequent candle's wick OR body breaks target's opposite extreme; target shifts on new HH/LL | Target candle marker; inside-bar skip marker; pullback confirmation line |
| Part 2 | Market Structure Mapping | One BOS/CHoCH event per active-leg IDM mitigation; wick or body breaks count. |
| Part 3 | Inducement (IDM) | First valid pullback extreme = IDM; IDM shifts to newer pullback when new extreme made without taking current IDM | IDM horizontal level; IDM-shift annotation |
| Part 4 | OrderFlows (OF) | Entire last opposite move (series of same-colored candles) before structural break | Large OF rectangle from first-candle extreme to last-candle extreme |
| Part 5 | OrderBlocks (OB) | Last opposite candle before the impulsive move | Small OB rectangle on that candle |
| Part 6 | Valid Orderblock Identification | Liquidity-grab wick filter; FVG gap filter; mitigation/refinement (next unmitigated candle) | OB rectangle with wick highlight + FVG gap marker; faded if mitigated |
| Part 7 | Engineering Liquidity (Eng LQD) | Valid pullback between IDM and Extreme POI | Eng LQD zone between IDM and Extreme POI |
| Part 8 | IDM Sweep Entry Module | Sweep = wick through IDM + close back inside previous range; Break = body close through IDM | Sweep marker vs break marker; entry-trigger candle highlight |
| Part 9 | Decisional POI Mitigation | Unmitigated OB/OF responsible for most recent BOS; requires IDM sweep before it | "Decisional POI" label on the zone |
| Part 10 | Eng LQD Sweep Entry Module | Wick through Eng LQD into Extreme POI; rejection/displacement from Extreme | Eng LQD sweep trigger; displacement marker at Extreme |
| Part 11 | Extreme POI Mitigation | Hierarchy: Extreme OF (unmitigated) → Extreme OB (unmitigated) → unmitigated wick shadow | Extreme POI zone with mitigation-state styling |
| Part 12 | Major vs Minor IDM | Major = pullback formed AFTER a BOS; Minor = formed BEFORE a BOS | "Major IDM" / "Minor IDM" tier label + visual distinction |
| Part 13 | Protected vs Weak highs/lows | Protected = swing point that caused a BOS; Weak = failed extreme; Single-leg = move that never breaks a previous candle's extreme | "Protected" / "Weak" labels; single-leg trap annotation |

### 6.2 Requirements Pool (P0/P1/P2)

| ID | Requirement | Priority | Must/Should/May | Mapped Luap Part(s) |
|----|-------------|----------|-----------------|---------------------|
| FR-01 | New detector module `indicators/luap_smc_detector.py` with all detection logic written fresh from Parts 1-13; zero imports from `idm_detector.py`, `bos_detector.py`, `ob_detector.py`, `liquidity_detector.py` | P0 | Must | Parts 1-13 |
| FR-02 | `config/settings.py`: `LUAP_SMC_ENABLED` (default False), `LUAP_SMC_MAX_PER_SIDE`, per-part toggle flags | P0 | Must | — |
| FR-03 | `server.py`: import `LUAP_SMC_ENABLED`; add `show_luap_smc` query param to `GET /api/indicators`; return levels under category `"luap_smc"` | P0 | Must | — |
| FR-04 | Each level payload: `category`, `type` (idm_low/idm_high/bos/choch/of/ob/eng_lqd/extreme_poi), `rule` = `"luap_part_N"`, `tier` (major/minor), `state` (active/swept/broken), `direction` (bullish/bearish), `price`, `formation_index`, `confirm_index`, `forming_candle_indices`, `end_time`, `end_kind` | P0 | Must | Parts 1-13 |
| FR-05 | Wick or body crossing an active IDM counts as mitigation for Luap structure mapping. UI lifecycle state may still distinguish swept and broken | P0 | Must | Part 3 |
| FR-06 | IDM shifts to newer pullback extreme when a new HH/LL is made without taking the current IDM | P0 | Must | Parts 1, 3 |
| FR-07 | Inside bars are non-events and ignored (no level formed on an inside bar) | P0 | Must | Part 1 |
| FR-08 | Major IDM = formed after a BOS; Minor IDM = formed before a BOS; visual distinction required | P1 | Should | Part 12 |
| FR-09 | OrderFlow rectangles drawn as boxes covering the full last opposite move before BOS | P0 | Must | Part 4 |
| FR-10 | OrderBlock rectangles drawn on single valid OB candle with FVG gap + liquidity-grab wick; mitigated OB faded | P0 | Must | Parts 5, 6 |
| FR-11 | Eng LQD zone drawn between IDM and Extreme POI | P1 | Should | Part 7 |
| FR-12 | Extreme POI zone drawn with OF → OB → wick refinement hierarchy and mitigation state | P1 | Should | Part 11 |
| FR-13 | Luap BOS candidates require active-leg IDM mitigation by wick or body; consume the mitigation after one BOS | P0 | Must | Part 2 |
| FR-14 | CHoCH breaks the protected swing by wick or body after the reversed-leg IDM is mitigated; consume the mitigation once | P0 | Must | Part 2 |
| FR-15 | Protected vs Weak high/low labels + single-leg trap annotation | P1 | Should | Part 13 |
| FR-16 | Frontend: `state.indicators.luap_smc` master toggle + per-part toggles; `LUAP_SMC_ENABLED` mirrored in `web/app.js` | P0 | Must | — |
| FR-17 | Frontend: render Luap SMC levels on Lightweight Charts — rays for IDM/BOS/CHoCH, boxes for OF/OB/Eng LQD/Extreme POI, colour-coded by direction/state/tier | P0 | Must | Parts 1-13 |
| FR-18 | Frontend: respect existing `show_*` query-param pattern; when all indicators off return disabled payload | P1 | Should | — |
| FR-19 | Backend: respect `INDICATORS_ENABLED` master switch — when False return empty disabled payload | P0 | Must | — |
| NF-01 | No imports/porting from existing indicator modules; all detection logic standalone | P0 | Must | Design constraint |
| NF-02 | Stack: FastAPI backend + vanilla JS frontend; no React/MUI/Tailwind/Vite/new bundler | P0 | Must | Design constraint |
| NF-03 | All code comments in English | P0 | Must | Design constraint |
| NF-04 | Detection latency within existing `/api/indicators` performance envelope | P1 | Should | — |
| NF-05 | Config flags follow existing naming convention (`*_ENABLED`, `*_SWING_LENGTH`, etc.) | P1 | Should | — |

### 6.3 UI Design Draft

The indicator reuses the existing dashboard layout (no new pages, modals, or build steps):

- **Settings drawer** (`web/agenticdashboard.html` → `modulesList`): add a "Luap SMC" module group with a master toggle and per-part checkboxes (Pullback/IDM, BOS/CHoCH, OrderFlow, OrderBlock, Eng LQD, Extreme POI, Major/Minor tier, Protected/Weak labels), grouped near IDM/BOS.
- **Master switch** (`web/app.js`): `const LUAP_SMC_ENABLED = false;` mirrored from `config/settings.py`; `state.indicators.luap_smc` boolean.
- **Chart rendering** (Lightweight Charts pane):
  - IDM levels: horizontal ray from `formation_index` to right edge (or to `sweep_index`/`broken_index` if resolved). Bullish = green family, Bearish = red family. Active = solid; Swept = dashed/faded; Broken = thin gray dotted. Major = thicker + label "Major IDM"; Minor = thinner + label "Minor IDM".
  - BOS lines: external lines rendered only after active-leg IDM mitigation; Luap counts wick breaks.
  - CHoCH lines: external protected-swing breaks after active-leg IDM mitigation; Luap counts wick breaks.
  - OrderFlow boxes: rectangle from first-candle extreme to last-candle extreme of the last opposite move before BOS.
  - OrderBlock boxes: small rectangle on the valid OB candle; FVG gap marker; liquidity-grab wick highlight; faded if mitigated.
  - Eng LQD zones: zone box between IDM and Extreme POI.
  - Extreme POI zones: zone with OF → OB → wick hierarchy styling; mitigation state.
  - Labels/tooltips: tier (Major/Minor), rule (`luap_part_N`), state, price, confirmation bar index, and drawn-element type.
- **Levels table**: badge class `badge-luap-smc`; state maps to existing `tag-fresh`/`tag-unfresh`/`tag-broken` classes.

No new UI framework, no new build step, no React/MUI/Tailwind.

### 6.4 Open Questions

1. **Per-part toggle granularity:** Should each Luap Part (1-13) have its own frontend toggle, or should they be grouped into logical categories (e.g. "Structure" = Parts 1-3, "POI" = Parts 4-6, "Entry" = Parts 7-10, "Labels" = Parts 11-13)?
2. **Extreme POI / Eng LQD dependency:** Parts 7/10/11 reference Engineering Liquidity and Extreme POI, which conceptually depend on OrderFlow and OrderBlock detection. Since all logic is standalone, should Eng LQD/Extreme POI be computed within `luap_smc_detector.py` using its own OF/OB scans, or should they only be drawn when the corresponding OF/OB parts are also enabled?
3. **Default enabled state:** `LUAP_SMC_ENABLED` defaults to False in `config/settings.py`. Should the frontend master switch also default to False, or True once the backend flag is flipped?
4. **Timeframe binding:** The user notes drawings are timeframe-bound. Should the API accept an optional timeframe parameter for the detection, or always use the current chart timeframe?
5. **reference.md content:** `reference.md` in `strategy_notes/luap smc/` is a LuxAlgo/Pine Script "AETHER FLOW SYSTEM" (by Fatich.id), not Luap-authored. It contains generic SMC/FVG/OB inputs but no Luap-specific colour scheme or label text. Confirm it is not used for v1 rules.

---

## 7. Success Criteria / Acceptance Criteria

| # | Criterion | How Verified |
|---|-----------|--------------|
| AC-1 | `config/settings.py` defines `LUAP_SMC_ENABLED` (default False) and it is imported in `server.py` | Read settings.py; confirm import + usage in `get_indicators` |
| AC-2 | `GET /api/indicators?show_luap_smc=true` returns levels with `"category": "luap_smc"` when enabled; empty/disabled payload otherwise | Call endpoint; inspect JSON |
| AC-3 | Each returned level has `rule` starting with `"luap_part_"`, `tier` in (`major`, `minor`), `state` in (`active`, `swept`, `broken`), `price`, `direction`, `formation_index`, `confirm_index`, `forming_candle_indices` | Inspect response schema |
| AC-4 | IDM mitigation is any strict wick breach; a body close through also counts. Both can authorize the later structure break. | Synthetic OHLCV for wick-through and body-through cases |
| AC-5 | IDM shifts to newer pullback extreme on new HH/LL without taking current IDM | Synthetic data test: two pullbacks, new extreme, confirm older IDM dropped |
| AC-6 | Inside bars are ignored (no level formed on an inside bar) | Synthetic data test with inside-bar sequence |
| AC-7 | Luap may reuse external swing candidates, but its BOS/CHoCH output requires a valid, mitigated IDM; the standalone BOS indicator remains unchanged. | Compare Luap output and standalone output on the same OHLCV |
| AC-8 | Frontend `state.indicators.luap_smc` toggle exists; master switch `LUAP_SMC_ENABLED` reflected; per-part toggles present | Inspect `web/app.js` and `web/agenticdashboard.html` |
| AC-9 | Luap chart output shows only POI zones (OB/OF), IDM `x` markers, and external BOS/COCH lines. No dealing-range box or separate swing-point labels. | Visual check in the dashboard |
| AC-10 | Existing indicators (IDM, BOS, OB, etc.) continue to work unchanged | Regression: `/api/indicators` without `show_luap_smc` returns existing categories unchanged |
| AC-11 | No React/MUI/Tailwind/Vite introduced; build remains `python server.py` (FastAPI) | Confirm no new `package.json` dependencies or build steps |
| AC-12 | All code comments in English | Code review of new detector + frontend changes |

---

## 9. Current Market-Structure Mapping Refinement

This section supersedes earlier requirements in this PRD that called for visible dealing-range boxes, swing-point labels, body-close-only structure breaks, or multiple structure events from one IDM mitigation.

### 9.1 Structure Event Sequence

- The latest valid, unmitigated pullback in the active leg is the active IDM (`x`).
- A strict wick breach of the IDM counts as mitigation. A candle body close beyond the IDM also counts; a close back inside is not required.
- Once the active IDM is mitigated, the relevant swing extreme is confirmed. A later wick or body break of that structure level can emit one BOS in the active direction.
- A CHoCH is the opposite-direction break of the protected structure level. It also requires a newly formed IDM for the leg being reversed and mitigation of that IDM before the CHoCH break.
- One IDM mitigation authorizes at most one BOS or CHoCH. Further pivot/range candidates are ignored until a new valid IDM forms and is mitigated. The newest valid pullback replaces an older, unmitigated IDM.
- A structure break advances the internal leg/dealing-range state. Dealing-range geometry is not drawn.
- The 50% retracement filter is excluded from the current implementation refinement.
- Luap uses wick breaks for BOS/CHoCH; the standalone BOS indicator retains its existing behavior.

### 9.2 Visible Chart Output

Only these annotations are displayed:

1. POI zones: `OB` or `OF`.
2. Inducement: `x`.
3. External structure breaks: `BOS` or `COCH`.

Do not draw a dealing-range rectangle, separate swing-point labels, or internal `I-BOS` / `I-COCH` tags.

### 9.3 Acceptance Criteria

| ID | Criterion | How Verified |
|----|-----------|--------------|
| AC-13 | A BOS or CHoCH is absent when no valid active-leg IDM has been mitigated before its break. | Synthetic data and browser chart inspection |
| AC-14 | Wick-through and body-through IDM mitigation both qualify. | Synthetic OHLCV with the candle closing on either side of the level |
| AC-15 | One IDM mitigation cannot emit multiple BOS/CHoCH events, even if separate swing and range candidates break afterward. | Synthetic data with two candidate breaks and one mitigation |
| AC-16 | A newer unmitigated valid IDM blocks an older IDM's mitigation from authorizing a break. | Synthetic data with an old swept IDM and a newer active IDM |
| AC-17 | A later event requires a newly formed IDM after the prior BOS/CHoCH, followed by its mitigation. | Synthetic multi-leg data |
| AC-18 | Standalone BOS behavior is unchanged while Luap counts wick breaks. | Compare standalone and Luap output |
| AC-19 | The chart shows only POI (`OB`/`OF`), IDM (`x`), and external `BOS`/`COCH` annotations. | Browser inspection |
| AC-20 | No 50% retracement gate is applied. | Boundary cases with shallow retracement |

### 9.4 Constraints

- FastAPI and vanilla JavaScript only.
- Single-timeframe operation: use the currently selected chart timeframe.
- Do not change standalone IDM/BOS indicator behavior as part of Luap-specific mapping.
- No visible dealing-range boxes or swing-point labels.
- Code comments remain in English.
