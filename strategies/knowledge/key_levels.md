# Key Levels — Alchemist MSNR


## S and R

- **S (support):** bearish candle, then bullish candle. Draw at the bearish candle's close.
- **R (resistance):** bullish candle, then bearish candle. Draw at the bullish candle's close.
- On the line chart, a clear V-shaped bottom is S and a clear A-shaped top is R. Use the apex close as the exact level.
- Ignore any gap between the candles. Do not use a wick as the level price.

## SBR and RBS

- **SBR:** a completed candle closes below S. The same line changes from support to resistance.
- **RBS:** a completed candle closes above R. The same line changes from resistance to support.

## QM

First find an A-top or V-bottom S/R apex. Its close is the level. To check it, put the crosshair on the apex's exact index and close, then scan the newer price path toward the newest completed candle (index 1). Do not stop after the first nearby swing or recovery. A-top: find a completed close above the level, then a later completed close back below it. V-bottom: find a completed close below the level, then a later completed close back above it. Candle indexes count backward, so scan from the apex toward smaller indexes. Ignore the still-forming candle at index 0. Stop only after both moves are confirmed, or after reaching index 1 without finding them. Do not call an apex an absolute high/low or reject it before completing this scan. If the screenshot does not make a crossing clear, check consecutive candle-index lookup slices of at most 20 candles until the whole path to index 1 is covered. If both moves are visible, mark the original apex as `QM`. If the user points out a missed candidate, recheck it and explain honestly what the chart shows.

## OCL

Two consecutive candles of the same colour form one OCL. Draw at the first candle's close. Treat every OCL the same; do not add subtypes or extra conditions.
NOTE : for a valid ocl, both candles needs to be fully closed , an ocly cant be drawn or formed on one closed candle , and one current forming candle (thus candle index 0 and candle index 1 cant form an ocl)

## FVG

An FVG is a zone between candle 1 and candle 3 of a completed three-candle sequence:

- **Bullish:** candle 1 high < candle 3 low. Box these two prices.
- **Bearish:** candle 1 low > candle 3 high. Box these two prices.

## Freshness

- **Fresh:** price has not returned to the line or zone.
- **Unfresh / tested:** price has returned to or entered it.
- **Broken:** a completed candle closes through the line. For an FVG, price has passed through the full zone.

Do not call a tested level broken. A level touch is not an entry signal.

## Drawing

Use short labels only: `S`, `R`, `SBR`, `RBS`, `QM`, `OCL`, `FVG`. Use a thin line for a price level and a box for an FVG. Start at the candle that defines it. Report the timeframe, candle index, exact price or zone, and status. If the pattern is unclear, do not guess.
