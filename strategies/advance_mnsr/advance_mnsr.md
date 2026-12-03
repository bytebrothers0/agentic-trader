# ADVANCE MSNR — Consolidated Playbook (Agent-Optimized)

Source: `strategy_notes/advance mnsr1/` (12 video transcripts), consolidated into a single deterministic playbook for the Alchemist MSNR agent.

Instrument: XAUUSD (Gold). Pure price action. No indicators.

---

## 1. Core Principle

All key levels are marked on the **close** of candles — never wicks for the primary level. Wicks are tolerance bands / stop-loss references only.

Two opposite-colored candles form a Support/Resistance level. Two same-colored candles form an OCL.

- **Support**: bearish candle followed by bullish candle → level = close of the bearish candle (the "V" dip bottom).
- **Resistance**: bullish candle followed by bearish candle → level = close of the bullish candle (the inverted "V" peak).
- **OCL**: two consecutive same-colored candles → level = close of the **first** candle.

Gaps: ignore gaps. Always draw at the close of the body candle.

---

## 2. Role Reversal — RBS / SBR

When a support or resistance level is broken by a body close:

- **SBR** (Support Becomes Resistance): support broken → price retracing up to it expects rejection to the downside (sell).
- **RBS** (Resistance Becomes Support): resistance broken → price retracing down to it expects rejection to the upside (buy).

Role reversal itself is a trigger — no need to wait for SMC inducements.

---

## 3. Quasimodo (QM) / Left Shoulder

A QM forms when an SBR or RBS level **fails** (gets broken again):

- **Failed SBR → QM**: support broken → becomes SBR → price retraces to SBR but breaks **above** it instead of rejecting → that SBR is now a QM.
- **Failed RBS → QM**: resistance broken → becomes RBS → price retraces to RBS but breaks **below** it instead of rejecting → that RBS is now a QM.

QM trades as a strong support/resistance on the retest. Also known as "Left Shoulder."

---

## 4. OCL Types

Two consecutive same-colored candles → OCL at close of the **first** candle. Valid types:

| Type | Definition |
|------|-----------|
| **sOCL** (Support OCL) | OCL formed immediately after a Support is created; two consecutive bullish candles moving up from support |
| **rOCL** (Resistance OCL) | OCL formed immediately after a Resistance is created; two consecutive bearish candles moving down from resistance |
| **1 LAB OCL** | Standalone OCL where the very next key level (above for bearish OCL, below for bullish OCL) is **another OCL**, not a Support/Resistance |
| **LS OCL** (Left Side OCL) | OCL broken twice (acts as Support then breaks, acts as Resistance then breaks again) → third approach acts as extremely strong level |

Engulfing OCLs are **not traded**.

---

## 5. Apex & Line Chart (HTF only)

Switch to Line Chart on HTF (Monthly, Weekly, Daily) to remove noise.

- **Apex**: external swing high/low that led to a breakout of previous structure. Internal swings (small pullbacks inside a leg, no breakout) are weak — do not trade them as S/R.
- **iAB** (Internal Apex Break): internal swing point that actually leads to a breakout of an external Apex → valid strong S/R level.

OCL/Apex identification is **not done on H4 or lower**. HTF only: Monthly, Weekly, Daily.

QM types based on Apex:

- **abQM**: Apex Resistance/Support broken → SBR/RBS → broken again → abQM
- **iabQM**: iAB level broken twice → QM
- **ftQM**: first time a key level becomes QM — highly probable
- **stQM**: second time QM — less reliable

---

## 6. Storyline — Directional Bias

Formula: `X Rejects X and Y Breakout`

- **X** = Higher Timeframe (Monthly, Weekly, Daily)
- **Y** = Lower Timeframe (Weekly, Daily, 4H respectively)

**Bullish Storyline**: X rejects X support (wicks into support, closes above) → Y breaks out above Y resistance.

**Bearish Storyline**: X rejects X resistance → Y breaks down below Y support.

**Crucial rule**: The initial HTF rejection **must** happen on a **FRESH** key level. Unfresh rejection = invalid storyline.

### Alternative storyline: `X Rejects X and X Breakout`

Same timeframe rejects and breaks out. Example: Daily rejects Daily support, then Daily breaks out of Daily resistance. Use an OCL formed by the breakout on that same timeframe as FTFL.

---

## 7. Fresh vs Unfresh (Mitigation)

- **Fresh**: level not touched since creation (no subsequent candle wick into or close through).
- **Unfresh**: first touch by price (even a small wick) mitigates the level.
- **Becomes fresh again**: when a body close breaks through it → role change (unfresh Support becomes SBR) → fresh in new role.

First retest of a fresh level = professional trade. Second retest = weaker. Third = warning. Chopped through repeatedly = dead.

---

## 8. FTFL / STFL / TTFL — Top-Down Entry Refinement

| Level | Timeframe | Purpose |
|-------|-----------|---------|
| **FTFL** | Weekly → Daily | Where the market is coming to (box zone) |
| **STFL** | Daily → 4H → 1H | Where the market buys/sells from (inside FTFL box) |
| **TTFL** | 4H → 1H → 30M/15M | Refinement for tight SL / big TP |

**FTFL top-priority levels**: Support, Resistance, QM (A+ setups). RBS/SBR are weaker — ignore for FTFL main structural entries.

**FTFL freshness rule**: must be fresh (unmitigated). Mitigated levels → skip or reduce risk significantly.

**Box marking rules** (applies to all FTFL/STFL/TTFL zones):

- **Support/Resistance/QM box**: formed by candle 1 and candle 2 → box covers both candles' wicks (highest wick = box height), extends one step to the right (covers next candle's wick space).
- **OCL box**: candle 1 and candle 2 form OCL → box marks candle 2's wick height (wick high of candle 1 + wick low of candle 2 for bullish; wick low of candle 1 + wick high of candle 2 for bearish), extends one step left and one step right (covers part of candle 1 body, candle 2 wick, empty/candle 3 space).

### FTFL in continuation (no new storyline)

Check the Previous Candle (PC) on FT:

- **No key level broken** → FTFL = **1-Lap OCL**: box from PC body close to tip of PC wick, extended one step right into current candle space.
- **Key level broken** → that level becomes QM → QM becomes FTFL (prioritize AB QM + ft QM).

### STFL inside FTFL box

Drop one timeframe. Look for fresh Support, Resistance, or QM **completely inside** the FTFL box. If outside the box → not A+ setup → skip or reduce risk.

### TTFL refinement

Drop again. Look for Support, Resistance, or QM inside STFL box. If none exists → use **Equilibrium** (50% midpoint of STFL box as entry).

---

## 9. D1 W4 Entry Model (Daily/1H and Weekly/4H)

**D1 Entry Model** (Daily key level mitigated by 1H):

1. 1H mitigates a Daily key level.
2. Mitigation must happen with **one 1H wick or exactly one single 1H candle** breaking the level. Multiple candles breaking = invalid.
3. Following mitigation: valid 1H breakout.
4. Entry: 1H Support/Resistance equilibrium (strongest, ~100%) or 1H QM equilibrium (~50%, size 20% of risk).

**W4 Entry Model** (Weekly key level mitigated by 4H):

1. 4H mitigates a Weekly key level.
2. Mitigation with one 4H wick or one single 4H candle. Multiple candles = invalid.
3. Valid 4H breakout.
4. Entry: 4H S/R → drop to 1H STFL inside → 1H equilibrium entry. Or 4H QM → drop to 1H STFL → 1H equilibrium.

**Critical rule**: The structural point (high or low) that gets broken must be formed **before** the market mitigates the HTF key level. Valid: swing high formed → market mitigates HTF support → rallies to break swing high. Invalid: market mitigates HTF support → then creates swing high → pulls back → breaks it.

**TP targets**:
- Pullback trades (counter to storyline): exit at closest key level of originating timeframe (Daily for D1, Weekly for W4).
- Confirmation trades (with storyline): run to recent swing high/low.

**Missed entries**: if market misses entry and runs to TP → do nothing. No chasing.

---

## 10. Confirmation Entries (Lower Timeframe)

Formula: `1H Rejects 1H and 1H Breakout` or `4H Rejects 4H and 4H/1H Breakout`.

**Valid only if** initial rejection happens on an HTF key level (Daily, Weekly, Monthly) that is Support, Resistance, RBS, SBR, or QM.

Process:
1. Identify HTF key level.
2. Drop to 1H/4H → wait for rejection of HTF level.
3. Wait for breakout (1H breaks 1H resistance for buys, or 1H support for sells).
4. New fresh S/R formed after breakout → draw box from body to wick tip.
5. Entry inside box: **Body entry** (safer, high momentum) or **Equilibrium entry** (50% midpoint, tighter SL ~5.5–7 pips, bigger RR).
6. Best practice: split risk — one entry at body, one at equilibrium.

**Continuation rule**: confirmation entry for continuation must align with current HTF storyline.

---

## 11. Obstacles & TP Management

An **obstacle** = any key structural point (swing high/low, Apex, RBS/SBR) between entry and TP.

- Look for obstacles **only on the setup timeframe** (Weekly setup → Weekly obstacles only, not Daily/4H).
- When price reaches a valid obstacle: take partial profits (e.g., close 80%), move SL to breakeven, or close entirely if obstacle is extremely strong.
- **TP placement**: set final TP exactly at the first major obstacle on HTF.

---

## 12. Session & Instrument Rules (XAUUSD / Gold)

- Gold is a **displacement instrument**: expansion legs are fast and wick-heavy. Stops need sweep extreme, not zone edge — normal probing is violent.
- **Killzones** (NY time): Asia ~20:00–00:00 (consolidation, widest spreads); London 02:00–05:00 (first expansion); NY AM 07:00–10:00 (core reference window, ~09:50 macro); London close 10:00–12:00; overlap 08:00–12:00 (peak liquidity).
- **Daily script**: Asia consolidates → London manipulates (sweeps one side) → NY delivers (expansion in true direction). Trade the **delivery**, not the first expansion.
- Macro prints (08:30 NY CPI/NFP/FOMC) move gold before structure is readable. Pre-data: hold plans loosely. Post-data: re-read from storyline stage.
- **Spread buffer**: add 0.5–1 pip (5–10 points) above buy entry / below sell entry to ensure tagging. Extend SL slightly beyond invalidation to avoid spread-outs.
- **RR minimum**: 1:2 for continuation; reversal plays demand more. If nearest opposing zone is closer than ~2x stop distance → skip.

---

## 13. Agent Execution Rules (Deterministic Constraints)

These rules are **binding** for the agent — not advisory:

### A. Level marking (candlestick mode)
- Use `{candle_index, field}` with `level` to anchor exactly: `{candle_index: N, field: "C"}` for close, `"H"` for high, `"L"` for low, `"O"` for open.
- **Never call `candle_lookup` to read a candle's OHLC before drawing** — the chart resolves the price automatically via `level`.
- `candle_lookup` is only for entry/stop verification (exact facts), never for drawing anchors.

### B. Line-chart mode
- Use `dot_index` for line-chart drawing anchors only. **Never treat `dot_index` as a candle index.**
- A `dot_index` is valid only with that map's `view_id`. After a view change, read the new map before drawing.

### C. Drawing workflow
- `chart_control observe` first → read screenshot + coordinate map → identify anchor candle(s) → `draw_line`/`draw_box` preview → inspect screenshot → confirm with same `preview_id` + `view_id`.
- Preview once. If wrong, adjust the same preview — do not redraw at a different candle as a new call.
- One item at a time.

### D. Storyline gate
- No storyline → no trade. State one factual sentence per timeframe (trending / ranging / transitioning).
- HTF authority: LTF storyline contradicting HTF = pullback within HTF game, not a new game.

### E. Freshness gate
- Only trade fresh levels (unmitigated). Unfresh HTF zones still matter but demand more confluence and less risk.
- Use detector state fields (FRESH / UNFRESH / FILLED-TAKEN) as ground truth.

### F. Invalidation gate
- Every trigger pairs with an invalidation stated before entry. No invalidation = no trade.
- Two branches minimum (bullish, bearish) + no-trade condition, written before price arrives.

---

## 14. Agent Output Contract (JSON)

When proposing a trade, emit:

```json
{
  "instrument": "XAUUSDm",
  "bias": "BULL|BEAR|NONE",
  "state": "CONTINUE|INVALIDATED|HALT|WAIT",
  "storyline": "one sentence per timeframe",
  "active_level": {"type": "A|V|SBR|RBS|QM|OCL", "price": 0, "fresh": true},
  "ftfl": {"tf": "D1|W1|MN1", "level_type": "S|R|QM|OCL", "price": 0, "fresh": true},
  "stfl": {"tf": "H4|H1", "level_type": "S|R|QM", "price": 0, "inside_ftfl_box": true},
  "ttfl": {"tf": "H1|M30|M15", "level_type": "S|R|QM|EQ", "price": 0, "is_equilibrium": false},
  "evidence": "NONE|REJECTION|CONFIRMED|QM",
  "invalidation_price": 0,
  "target": 0,
  "rr": 0,
  "session": "ASIA|LONDON|NY",
  "spread_buffer_pips": 0,
  "obstacle_level": 0,
  "risk_units": 0
}
```

HARD RULES: missing or ambiguous data → WAIT. No evidence = no entry. Wick touches are not breaks. Close-based only.

---

## 15. Stop / Risk Rules

- Stop at the level that **proves the idea wrong** (beyond sweep extreme, OB far edge, structural swing) — never at a comfort distance.
- If required stop makes R:R ugly → trade is ugly → skip.
- Minimum R:R 1:2 for continuation; reversal plays demand more.
- Partials at first opposing pool (bank the R). Move SL to breakeven only after structure confirmed + first partial or 1R banked.
- Cut early before stop only when HTF changes (HTF CHoCH against you, data shock, draw flipped).
- Never widen a stop, add to a loser outside plan, or average into an invalidated idea.
- Daily stop: N consecutive losses or X R down → stop trading, re-read higher frame.
