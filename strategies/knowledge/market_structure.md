# Market Structure Mapping — Luap SMC + MSNR

Use this file to map trend and structural breaks. It defines chart reading, not trade entries. Follow the owner's Luap notes for pullback and IDM rules; use the MSNR close-line view to see and anchor the structure. Do not add ICT/SMC rules that are not written here.

## The short version

1. Read the close line from old to new. Mark clear swing peaks and valleys; use the chart's turning-point dots as exact close anchors.
2. Treat a new high/low as **temporary** until the first valid pullback's IDM is swept.
3. After that sweep confirms the swing, a completed close beyond the confirmed swing in the trend direction is **BOS**.
4. A completed close through the protected swing against the trend is **CHoCH**: the old trend is under threat, but a new trend is not confirmed until its own swing sequence forms.
5. If the swing sequence is mixed or not confirmed, report **range / unclear**. Do not force a bullish or bearish label.

## Apex & iAB (Advance MSNR — HTF line chart only)

- **Apex**: external swing high/low on the line chart that led to a breakout of previous structure.
  - Apex Support = external swing low. Apex Resistance = external swing high.
  - Identify by looking for a swing point that led to a breakout of previous structure.
- **iAB (Internal Apex Break)**: internal swing point that actually leads to a breakout of an external Apex → valid strong S/R level.
- **Rule**: Apex/iAB identification is HTF only (Monthly, Weekly, Daily). Do not use OCL/Apex on H4 or lower.
- Internal swings (small pullbacks inside a leg, no breakout) are weak — do not trade them as S/R.
- **QM types based on Apex**: abQM (Apex Resistance/Support broken → SBR/RBS → broken again), iabQM (iAB level broken twice → QM), ftQM (first time a key level becomes QM — highly probable), stQM (second time QM — less reliable).

## Chart rules

- **Line chart = structure view.** It plots closes, so use it to see A-shaped swing highs, V-shaped swing lows, and whether a close crossed a structure level. A wick outside a level does not appear as a close-line break.
- **Candlesticks = pullback detail.** Use candles when the rule needs candle colour, a candle's high/low, an inside bar, or an IDM wick sweep. Do not use wick extremes as close-line swing prices.
- Use a confirmed turning-point dot and its mapped candle index/close as the exact structural anchor. In line mode, draw with `dot_index`; use `candle_index` for candle lookup. Refresh the map after any view change.
- Read the chart left-to-right in time. In this app, index 0 is newest, so chronological checks move from larger indexes toward smaller indexes.
- Only completed candles confirm a breakout or swing. Ignore the still-forming candle at index 0 for confirmation.
- A close through means the candle **closes beyond** the level. A wick that passes through and closes back on the original side is not BOS/CHoCH.

## Swing labels and direction

- **HH:** a confirmed swing high above the prior confirmed swing high.
- **HL:** a confirmed swing low above the prior confirmed swing low.
- **LL:** a confirmed swing low below the prior confirmed swing low.
- **LH:** a confirmed swing high below the prior confirmed swing high.
- **Bullish structure:** confirmed HHs and HLs are advancing. The latest protected swing is the HL whose defense supported the latest bullish BOS.
- **Bearish structure:** confirmed LLs and LHs are advancing. The latest protected swing is the LH whose defense supported the latest bearish BOS.
- **Range / transition:** the latest confirmed highs and lows do not make a consistent sequence, or the swing/IDM confirmation is incomplete. State what is known and leave direction unconfirmed.

Do not label every small zigzag as an external swing. Prefer the clear, confirmed turning points that define the current leg and its protected boundary. Smaller pullbacks can be internal structure/IDM; keep them separate from the main range.

## Valid pullback and IDM

Use the candle chart for this check. A move against the trend is not automatically a valid pullback.

### Bullish leg

1. Find the candle that made the current highest high in the leg. Its low is the pullback test line.
2. A later candle must break that target candle's low (wick or body) for a valid pullback. If price instead breaks the target candle's high first and makes a new high, move the target to that new high candle and restart the check.
3. Ignore an inside bar whose whole range stays within its mother candle. The mother candle remains the target.
4. Mark the first valid pullback low as the current **IDM**.

### Bearish leg

Mirror the rules: find the candle that made the current lowest low; its high is the test line. A later candle must break that high for a valid pullback. If price breaks the target candle's low first, set a new target at that lower-low candle and restart. Ignore inside bars. Mark the first valid pullback high as IDM.

### IDM shifts and confirms a swing

- If price makes a new trend extreme before taking the current IDM, shift IDM to the latest valid pullback in that leg.
- When price sweeps the current IDM (a wick is enough for the sweep), the prior temporary extreme becomes a **confirmed swing**. A sweep confirms the swing; it is not itself BOS.
- After a bullish BOS, a valid pullback formed after that BOS is **major IDM** under the supplied Luap notes. A valid pullback formed before BOS is **minor IDM**. In a complex range, note the highest/lowest relevant major IDM as a candidate target, but do not claim a probability or guaranteed reversal.

## BOS and CHoCH

### BOS — continuation break

- In confirmed bullish structure, BOS is a completed close above the latest confirmed HH.
- In confirmed bearish structure, BOS is a completed close below the latest confirmed LL.
- Mark the swing level that was crossed and the closing candle that confirmed the break. A wick through without a close beyond is only a sweep/test, not BOS.
- Keep the prior protected swing as the boundary for the active leg. Update it only when the next structure sequence confirms; do not move it to every minor dip or peak.

### CHoCH — break against the current structure

- In bullish structure, a completed close below the latest protected HL is bearish CHoCH.
- In bearish structure, a completed close above the latest protected LH is bullish CHoCH.
- CHoCH is an early warning that the prior direction may be changing. Do not call the new trend confirmed from CHoCH alone. Wait for the opposite-direction structure to form and confirm.
- A wick through the protected swing that closes back on the original side is not CHoCH.

## Simple shape guide

```text
Bullish continuation:      Bearish continuation:
       HH                         LH
      /  \                       /  \
  HL /    \ HH               LL /    \ LL
     BOS = close above HH        BOS = close below LL

Bullish CHoCH: close below protected HL
Bearish CHoCH: close above protected LH
```

The line chart helps show the sequence and close crossing. Use candle OHLC only for the specific pullback/IDM facts that require highs, lows, or candle ranges.

## Practical mapping sequence

1. Observe the requested timeframe and inspect the close-line screenshot.
2. Mark only clear confirmed A/V turning points; distinguish main swings from smaller internal pullbacks.
3. Read confirmed swing highs/lows from old to new. Classify the sequence as bullish, bearish, range, or transition.
4. For the latest leg, use candlesticks to identify its valid pullback and current IDM. Apply inside-bar and IDM-shift rules.
5. Confirm a temporary extreme only after its current IDM is swept.
6. Check whether a completed close crossed the confirmed swing in trend direction (BOS) or the protected swing against trend (CHoCH).
7. Report the timeframe, direction/state, relevant swing labels, IDM state, and the exact close/level that confirmed a break. If a required swing or close is not visible, say **unconfirmed** and inspect more chart context; do not guess.

## Keep these concepts separate

- **Swing formation, IDM sweep, and BOS are different events.** Do not call the sweep a BOS.
- **BOS is continuation; CHoCH is a break against the current structure.** Neither label is a trade entry by itself.
- **A line-chart apex is a close-based swing.** It does not prove a candle wick was swept or that a candle-range pullback is valid; use the candle chart for those checks.
- **A close through S/R and a structural BOS are not always the same event.** Call it BOS only when the crossed level is the relevant confirmed structural swing.
- Do not infer bias, entry, target, stop, or risk size from this file alone.

## Source basis and limits

The working pullback, inside-bar, IDM-shift, IDM-sweep, BOS, CHoCH, and major/minor IDM rules are condensed from the supplied Luap notes: `Part_1_Valid_Pullback_Identification.md`, `Part_2_Market_Structure_Mapping.md`, `Part_3_All_about_Inducement.md`, and `Part_12_Major_vs_Minor_IDM.md`. The probability percentages in Part 12 are intentionally omitted; the notes do not provide independent evidence for them.

The close-line / A-V / close-break framing is cross-checked against public MSNR descriptions. These are secondary sources or community implementations, not an authoritative publication of the original course: [MSNR Pro guide](https://msnr.pro/guide.html), [LuxAlgo MSNR overview](https://www.luxalgo.com/library/concept/malaysian-snr/), [TrendTitan MSNR overview](https://trendtitanacademy.com/strategies/malaysian-snr-storyline), and [community MSNR storyline indicator](https://github.com/mdavidjeremiah/Malaysian-SnR-Storyline-TradingView-Indicator). They agree on close-based A/V levels and close-through swing breaks, but exact swing filters, timeframes, and setup rules vary. This file adopts the supplied Luap rules where available and uses MSNR sources only to guide the chart-reading lens. It does not claim these rules predict profitable outcomes.
