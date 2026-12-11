# Part 2: True SMC Market Structure Mapping - Luap

## Scope

This note records the current Luap structure rules used by the dashboard, aligned with the detailed Part 2 course specification and the user's later wick-break clarification. It describes the mapping logic; the chart remains single-timeframe and does not draw a dealing-range box or swing-point labels.

## Terms

- **Active leg:** The current directional structure sequence, bounded internally by the latest valid structure event and its relevant IDM.
- **IDM (`x`):** The extreme of the most recently formed valid pullback in the active leg: pullback low in a bullish leg, pullback high in a bearish leg. Part 1 defines valid pullback candles; Part 3 defines IDM shifting and mitigation.
- **Mitigation / takeout:** A strict wick breach of the IDM price. A candle body close beyond the level also counts because its range crosses the level. Candle color and close-back-inside are not required.
- **Temporary swing:** The leg extreme whose confirmation depends on the active IDM being mitigated.
- **Protected swing:** The opposite boundary maintained by structure mapping and used to recognize a directional change.

## Required Event Order

### Bullish BOS

1. A valid bullish-leg pullback establishes the active IDM low (`x`). A newer valid pullback replaces an older, unmitigated IDM.
2. Price trades strictly below that IDM low by wick or body. That mitigation confirms the leg's relevant swing high.
3. Price later breaks above the confirmed swing high by wick or body. Emit one bullish **BOS**.
4. Consume the IDM mitigation for this structure event. Another pivot or range boundary break cannot emit another BOS from the same IDM takeout. A new valid IDM must form and be mitigated before another structure event is eligible.

### Bearish BOS

1. A valid bearish-leg pullback establishes the active IDM high (`x`). A newer valid pullback replaces an older, unmitigated IDM.
2. Price trades strictly above that IDM high by wick or body. That mitigation confirms the leg's relevant swing low.
3. Price later breaks below the confirmed swing low by wick or body. Emit one bearish **BOS**.
4. Consume the IDM mitigation. Another pivot or range boundary break cannot emit another BOS from the same IDM takeout.

### CHoCH

A **CHoCH** is the opposite-direction break of the protected swing. It also requires a newly formed, valid IDM in the leg being reversed and a prior wick-or-body mitigation of that IDM. Emit one CHoCH for that mitigation, flip the active directional state, and start a new leg. Later pivots cannot repeat the CHoCH until a new IDM is formed and mitigated.

## Swing and Range State

The detector can use swing candidates from the standalone BOS engine, but Luap only accepts an external candidate after the active leg's latest IDM has been mitigated. Accepted BOS/CHoCH events advance the internal dealing-range state and set the boundary for the next leg. The standalone BOS indicator keeps its own close-based behavior and is not changed by Luap's wick rule.

The 50% retracement filter is excluded from this implementation refinement. IDM formation, latest-IDM replacement, and mitigation are the required gate for this mapping change.

## Chart Output

The Luap chart displays only:

- POI zones: `OB` or `OF`
- Inducement markers: `x`
- Structure breaks: `BOS` or `COCH`

Do not draw a dealing-range rectangle or separate swing-point labels. BOS and CHoCH lines use the standalone annotation style and remain external; internal `I-BOS` / `I-COCH` output is hidden.

## Implementation Notes

- All market structure changes are driven by completed OHLC bars in the detector's historical series.
- Every IDM is evaluated using wick highs/lows, so a body close through the level is naturally included.
- A consumed IDM cannot authorize a second structure event. The next accepted event must link to an IDM confirmed after the previous event and mitigated before the candidate break.
- Equal-level behavior follows the strict break convention: `low < IDM_LOW` and `high > IDM_HIGH`.
