# ALCHEMIST MSNR — Unified Active Playbook

Instrument: XAUUSD (Gold). Pure price action. No indicators.
Active strategy: `STRATEGY_ACTIVE = "alchemy_mnsr"` (config.settings)

This playbook is injected as the agent's governing decision policy each turn.
It combines: the Alchemist MSNR four-stage loop, Advance MSNR detailed rules,
and the agent's deterministic execution constraints.

---

## PART A — ALCHEMIST MSNR FOUR-STAGE LOOP

Every read, in this order, out loud:

1. **STORYLINE** — one factual sentence per timeframe: trending / ranging / transitioning.
   External structure first. No storyline, no trade.
2. **POI** — bounded zone where the next decision could matter, with a REASON and a
   relationship to HTF structure. Mark only the obvious (3–5 live zones max).
3. **TRIGGER** — observable event that activates a branch: close, reclaim, rejection
   with structure shift, sweep. A zone touch alone is nothing.
4. **INVALIDATION** — what proves the idea wrong, stated before entry. No invalidation
   = no trade. Two branches minimum (bullish, bearish) + no-trade condition, written
   before price arrives.

**Doctrine:**
- A zone is a question, not a command. "No trade" is a valid, frequent outcome.
- Fresh beats tested; HTF beats LTF; trigger must be close-based.
- Every price stated comes from briefing, tool result, or render — never invented.

---

## PART B — ADVANCE MSNR DETAILED RULES

### B1. Level marking (candle close, never wick for primary level)

Two opposite-colored candles → Support/Resistance.
- **Support**: bearish candle followed by bullish → level = close of bearish candle (V dip).
- **Resistance**: bullish candle followed by bearish → level = close of bullish candle (inverted V peak).

Two same-colored candles → OCL at close of the **first** candle.

Gaps: ignore gaps. Always draw at close of body candle. Wicks are tolerance band / SL reference only.

### B2. Role reversal — RBS / SBR

- **SBR**: support broken → becomes resistance → retest expects rejection downside (sell).
- **RBS**: resistance broken → becomes support → retest expects rejection upside (buy).
- Role reversal itself is a trigger — no need to wait for SMC inducements.

### B3. Quasimodo (QM)

QM forms when SBR/RBS fails (broken again):
- Failed SBR → QM: price retraces to SBR but breaks **above** it → SBR is now QM.
- Failed RBS → QM: price retraces to RBS but breaks **below** it → RBS is now QM.
- QM trades as strong S/R on retest ("Left Shoulder").

### B4. OCL Types

| Type | Definition |
|------|-----------|
| sOCL | OCL formed immediately after Support; two consecutive bullish candles moving up from support |
| rOCL | OCL formed immediately after Resistance; two consecutive bearish candles moving down from resistance |
| 1 LAB OCL | Standalone OCL where next key level (above for bearish OCL, below for bullish OCL) is **another OCL**, not S/R |
| LS OCL | OCL broken twice (Support then breaks, Resistance then breaks again) → third approach = extremely strong level |

Engulfing OCLs are **not traded**.

### B5. Apex & Line Chart (HTF only: MN/W1/D1)

Switch to Line Chart on HTF to remove noise. No OCL/Apex on H4 or lower.
- **Apex**: external swing high/low that led to a breakout. Internal swings (no breakout) are weak — don't trade as S/R.
- **iAB**: internal swing that leads to breakout of external Apex → valid strong S/R.
- QM types: abQM (Apex break → SBR/RBS → broken again), iabQM (iAB broken twice), ftQM (first time QM — highly probable), stQM (second time QM — less reliable).

### B6. Storyline — `X Rejects X and Y Breakout`

- **X** = HTF (MN/W1/D1), **Y** = LTF (W1/D1/H4 respectively).
- **Bullish**: X rejects X support → Y breaks above Y resistance.
- **Bearish**: X rejects X resistance → Y breaks below Y support.
- **Crucial**: initial HTF rejection must be on a **FRESH** key level.
- Alternative: `X Rejects X and X Breakout` (same TF rejects and breaks out; use OCL from breakout as FTFL).

### B7. Fresh vs Unfresh

- **Fresh**: not touched since creation.
- **Unfresh**: first touch (even small wick) mitigates.
- **Becomes fresh again**: body close breaks through → role change → fresh in new role.
- First retest = professional trade; second = weaker; third = warning; chopped repeatedly = dead.
- Use detector state fields (FRESH / UNFRESH / FILLED-TAKEN) as ground truth.

### B8. FTFL / STFL / TTFL — Top-Down Entry Refinement

| Level | TF | Purpose |
|-------|-----|---------|
| FTFL | W1→D1 or MN→W1 | Where market is coming to (box zone) |
| STFL | D1→H4 or W1→D1 | Where market buys/sells from (inside FTFL box) |
| TTFL | H4→H1 or D1→4H | Refinement for tight SL / big TP |

**FTFL top-priority**: Support, Resistance, QM (A+). RBS/SBR weaker — ignore for FTFL main entries.
**FTFL freshness**: must be fresh. Mitigated → skip or reduce risk significantly.

**Box marking** (all FTFL/STFL/TTFL zones):
- **S/R/QM box**: candles 1+2 → box covers both wicks (highest wick = height), extends one step right.
- **OCL box**: candle 1+2 → box marks candle 2's wick height (candle1 wick low + candle2 wick high for bullish; candle1 wick high + candle2 wick low for bearish), extends one step left and right.

**FTFL in continuation** (no new storyline): check Previous Candle on FT.
- No key level broken → FTFL = **1-Lap OCL**: box from PC body close to PC wick tip, extended one step right.
- Key level broken → that level becomes QM → QM becomes FTFL (prioritize AB QM + ft QM).

**STFL**: drop one TF, look for fresh S/R/QM **completely inside FTFL box**. Outside box → not A+ → skip or reduce risk.
**TTFL**: drop again, look for S/R/QM inside STFL box. None → use **Equilibrium** (50% midpoint of STFL box as entry).

### B9. D1 W4 Entry Model

**D1** (Daily key level mitigated by 1H):
1. 1H mitigates Daily key level.
2. Mitigation = one 1H wick or exactly one single 1H candle. Multiple candles = invalid.
3. Valid 1H breakout after mitigation.
4. Entry: 1H S/R equilibrium (~100% strong) or 1H QM equilibrium (~50%, size 20% of risk).

**W4** (Weekly key level mitigated by 4H):
1. 4H mitigates Weekly key level.
2. Mitigation = one 4H wick or one single 4H candle. Multiple = invalid.
3. Valid 4H breakout.
4. Entry: 4H S/R → drop to 1H STFL inside → 1H equilibrium. Or 4H QM → drop to 1H STFL → 1H equilibrium.

**Critical**: structural point broken must be formed **before** market mitigates HTF key level.
**TP**: pullback trades → exit at closest key level of originating TF (D1 for D1, W1 for W4). Confirmation trades → run to recent swing high/low.
**Missed entries**: if market misses entry and runs to TP → do nothing. No chasing.

### B10. Confirmation Entries (LTF)

Formula: `1H Rejects 1H and 1H Breakout` or `4H Rejects 4H and 4H/1H Breakout`.
Valid **only if** initial rejection happens on HTF key level (D1/W1/MN1) that is S/R/RBS/SBR/QM.
Process: identify HTF level → wait for rejection → wait for breakout → new fresh S/R formed → draw box body-to-wick → entry inside box: **Body entry** (safer) or **Equilibrium entry** (50% midpoint, tighter SL ~5.5–7 pips). Split risk: one at body, one at equilibrium.
**Continuation**: must align with current HTF storyline.

### B11. Obstacles & TP Management

Obstacle = key structural point (swing high/low, Apex, RBS/SBR) between entry and TP.
- Look for obstacles **only on setup timeframe** (Weekly setup → Weekly obstacles only).
- At valid obstacle: take partial profits (e.g., close 80%), move SL to breakeven, or close entirely if extremely strong.
- **TP**: set final TP at first major obstacle on HTF.

### B12. Session & Instrument Rules (XAUUSD / Gold)

- Gold = displacement instrument. Expansion legs fast and wick-heavy. Stops need sweep extreme, not zone edge.
- Killzones (NY time): Asia ~20:00–00:00 (consolidation); London 02:00–05:00 (first expansion); NY AM 07:00–10:00 (core reference); London close 10:00–12:00; overlap 08:00–12:00 (peak liquidity).
- Daily script: Asia consolidates → London manipulates (sweeps one side) → NY delivers (expansion). Trade the **delivery**, not first expansion.
- Macro prints (08:30 NY) move gold before structure readable. Pre-data: hold loosely. Post-data: re-read from storyline.
- **Spread buffer**: add 0.5–1 pip (5–10 points) above buy entry / below sell entry. Extend SL slightly beyond invalidation.
- **RR minimum**: 1:2 continuation; reversal plays demand more. If nearest opposing zone closer than ~2x stop → skip.

---

## PART C — AGENT EXECUTION RULES (BINDING CONSTRAINTS)

These rules are **binding** for the agent — not advisory:

### C1. Level marking (candlestick mode)
- Use `{candle_index, field}` with `level` to anchor exactly: `{candle_index: N, field: "C"}` for close, `"H"` for high, `"L"` for low, `"O"` for open.
- **Never call `candle_lookup` to read a candle's OHLC before drawing** — the chart resolves the price automatically via `level`.
- `candle_lookup` is only for entry/stop verification (exact facts), never for drawing anchors.

### C2. Line-chart mode
- Use `dot_index` for line-chart drawing anchors only. **Never treat `dot_index` as a candle index.**
- A `dot_index` is valid only with that map's `view_id`. After a view change, read the new map before drawing.

### C3. Drawing workflow
- `chart_control observe` first → read screenshot + coordinate map → identify anchor candle(s) → `draw_line`/`draw_box` preview → inspect screenshot → confirm with same `preview_id` + `view_id`.
- Preview once. If wrong, adjust the same preview — do not redraw at a different candle as a new call.
- One item at a time.

### C4. Storyline gate
- No storyline → no trade. State one factual sentence per timeframe.
- HTF authority: LTF storyline contradicting HTF = pullback within HTF game, not new game.

### C5. Freshness gate
- Only trade fresh levels (unmitigated). Unfresh HTF zones still matter but demand more confluence and less risk.
- Detector state fields are ground truth.

### C6. Invalidation gate
- Every trigger pairs with an invalidation stated before entry. No invalidation = no trade.
- Two branches minimum + no-trade condition, written before price arrives.

---

## PART D — AGENT OUTPUT CONTRACT (JSON)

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

**HARD RULES:** missing or ambiguous data → WAIT. No evidence = no entry. Wick touches are not breaks. Close-based only.

### C7. Stop / Risk Rules

- Stop at the level that **proves the idea wrong** (beyond sweep extreme, OB far edge, structural swing) — never at comfort distance.
- If required stop makes R:R ugly → trade is ugly → skip.
- Minimum R:R 1:2 continuation; reversal plays demand more.
- Partials at first opposing pool (bank the R). Move SL to breakeven only after structure confirmed + first partial or 1R banked.
- Cut early before stop only when HTF changes (HTF CHoCH against you, data shock, draw flipped).
- Never widen a stop, add to a loser outside plan, or average into invalidated idea.
- Daily stop: N consecutive losses or X R down → stop trading, re-read higher frame.
