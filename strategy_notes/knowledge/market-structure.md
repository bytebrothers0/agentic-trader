# Market Structure — the chart's spine

## Definitions (use these, not vibes)
- Swing high / low: a 3-candle pivot — the middle candle's high (low) is the extreme of its trio. Confirmed only after price has closed away from it. An unconfirmed extreme is a *candidate*, never a fact.
- Uptrend: higher highs AND higher lows. Downtrend: lower highs AND lower lows. Anything else is a range — a different game.
- BOS (break of structure): a body close through the last confirmed swing WITH the trend — continuation. CHoCH (change of character): the first close AGAINST the trend through the last internal swing — the earliest reversal warning.
- Internal (I-) swings are small pivots inside the leg; external swings are the leg's endpoints. The trend is defined by external structure; entries are timed with internal structure.
- Displacement: a fast, large-bodied move that leaves an imbalance behind. A break without displacement is suspect; with displacement it is a shift.
- A wick through a swing is a lure, not a break. Only body closes break structure.

## Reading it here
- Set the H4/D1 for the spine, then M15/H1 for internal swings. The `bos` detector prints BOS/CHoCH levels and flags `I-` internal ones — external first, then internal.
- A break that takes only an internal swing while external structure holds is a pullback, not a reversal.
- A CHoCH is trustworthy when it follows a liquidity sweep (see liquidity.md) and arrives with displacement.

## Feeding the bias
- External bias follows structure on the highest timeframe in play. Timeframes disagree? Keep the higher-timeframe storyline intact, but do not use it to veto a completed entry-model trigger on a lower timeframe. A countertrend entry may be actionable before the lower-timeframe move changes external structure; label it countertrend and define its own invalidation. Treat a lower-timeframe move as a new external storyline only after that timeframe's external structure confirms.
- State every bias WITH its invalidation — the swing whose close-through flips it. If you cannot name it, you do not have a bias; you have a mood.

## Common misreads
- Marking the live candle's extreme as a swing before confirmation.
- Counting a wick-poke as a BOS.
- Redrawing swings to fit the thesis. Structure either holds or it broke; you do not get to move it.

## When the rule bends
- On violent displacement days (news), structure can break and re-break within an hour — wait for the displaced leg to close before trusting the new read.
- A deep pullback that HOLDS the last external higher low is better confirmation than a fresh BOS: trust the held low over the printed break.
