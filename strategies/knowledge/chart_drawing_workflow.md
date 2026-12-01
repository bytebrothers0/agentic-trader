# Chart Navigation and Drawing Workflow

Use this workflow whenever you inspect or draw on the live chart. The chart is the map; candle data is for checking exact facts.

## 1. Look before using tools

- Start with the latest chart screenshot. Find the visible price action and any likely level or zone.
- Use the line chart to scan close-price swings and clear V/A S/R apexes. Turning-point dots and their index/close data give exact anchors.
- In line mode, use the latest map's `dot_index` for turning-point drawing anchors. `dot_index: 0` is the newest visible dot; larger dot indexes are older. The map also gives each dot's underlying `candle_index`, exact close, time, and turn type. Never pass a dot index as a candle index. In candlestick mode use `{candle_index, field}` with `level` (e.g. `{candle_index: 42, field: "H"}`) to anchor exactly to a candle's OHLC, or `{candle_index, price}` for custom levels. After a view change, get the refreshed map because visible dot indexes may change.
- Use candlesticks when candle colour, body closes, or wicks matter.
- Keep the current view if the pattern is clear. Do not change timeframe or chart type without a reason.

## 2. Navigate with chart data

- Call `chart_control` with `observe` first. Read the screenshot and coordinate map from the newest response.
- Index 0 is the newest candle at the right; bigger indexes are older candles to the left.
- If a pattern is hard to see, use `fit_region` to show its candle-index and price bounds with context. Use `zoom_at_point` to enlarge a known candle and price while keeping that point anchored. Use `reset_view` if the framing becomes confusing.
- After every view change, inspect its new screenshot and coordinate map. Old screen positions and scales are stale. Zoom, fit, reset, or set_view changes the `view_id`; cursor and drawing preview actions keep it stable.
- Use the reported scale to choose a useful view in one planned change. Avoid repeated tiny zoom steps.
- Do not drag chart axes by guessed pixel amounts. Do not treat screen pixels as candle indexes or prices.

## 3. Check only what needs exact data

- Use the screenshot to find candidates; use `candle_lookup` to verify exact OHLC facts that the screenshot cannot settle for entry/stop placement, **not for drawing anchors**. For drawing anchors, use the `{candle_index, field}` shortcut (`level`) so the chart resolves the exact price automatically — never call `candle_lookup` just to read a candle's close/high/low/open before drawing.
- Request the smallest inclusive index range needed, with no more than 20 candles. Do not fetch a full history just to find a visible pattern.
- Use index 0 as newest. When checking event order, read from larger (older) indexes toward smaller (newer) indexes.
- For a possible QM, use the line chart first. A candidate is one clear A-top or V-bottom; its exact close is the level. Resolve its `dot_index` to the mapped `candle_index`, then check the newer price path from that candle toward the newest completed candle (`candle_index: 1`). Do not stop after the first nearby swing or recovery. For a V-bottom, find a completed close below the level, then a later completed close back above it. For an A-top, find a completed close above the level, then a later completed close back below it. In newest-first candle indexes, scan older-to-newer by decreasing the index toward 1. Ignore the still-forming candle at index 0. Stop only when both moves are confirmed, or when the scan reaches index 1 without finding them. Do not call the apex an absolute high/low or reject it before that scan is complete. If the screenshot/map leaves an exact crossing unclear, use consecutive `candle_lookup` slices (maximum 20 candles per call) to cover the candidate-to-index-1 path; lookup arguments are candle indexes, never `dot_index`. Mark the original apex with its `dot_index` only after both moves are confirmed.
- If the user points out a candidate the agent missed, move the crosshair to that candidate and assess it independently. State plainly whether it qualifies and cite the visible evidence; do not agree just to please the user or defend an earlier rejection without rechecking. See `key_levels.md`.
- When asked for the recent/latest QM, search only the newest quarter of loaded bars. At 100 bars, confirmation/return indexes must be 0-24. If several qualify, choose the smallest return index. If none qualify, say none is recent; do not fall back to an old setup. Recency is based on the return, not the original shoulder.
- Use the turning-point index and close for the shoulder. The line chart shows closes, so do not call `candle_lookup` just to verify a visible move. If a lookup is needed, request the candidate's actual index range; never cite a break from an unrelated range. For several recent QMs, sort qualifying bullish and bearish candidates by return index (smallest first) and stop at three; do not lower the visual standard to fill the count.
- If the screenshot or exact evidence is unclear, do not guess or draw the level as confirmed.

## 4. Draw precisely

- Use candle indexes and exact prices from the current coordinate map or verified candle data. Do not estimate data coordinates from pixels.
- To anchor a drawing exactly to a candle's OHLC (e.g. a swing high or low wick), use `{candle_index, field}` with `level` instead of estimating a price. For custom levels (round numbers, Fibonacci between candles), use two `{candle_index, price}` points.
- Make drawings readable at the current chart scale. A text label must fit on its line without hiding the level or its anchor. For a labeled horizontal level, aim for roughly five candle spacings of line length when the chart range allows; use the reported pixels-per-candle scale to check that the visible segment is wider than the label plus a little clear line on both sides.
- For a horizontal level, use two points at the same exact price. Start at the candle/dot that defines it and extend toward the newer/current side when possible. If the anchor is too close to the current candle to get a readable span, use the available real-candle span and keep the short label; do not shift the level's starting point to make it look longer.
- For a diagonal line, anchor both ends to the intended structural candles/dots and prices. Check that the line follows the visible structure and leaves enough length for its label. Do not add arbitrary endpoints that change the line's meaning; if it is too short to label clearly, zoom in or omit the label.
- For a box, set its exact upper and lower prices and the candle indexes at its left and right edges. Keep it large enough for its short label to fit inside at the middle-right edge; do not expand the price zone or time range just to make room for text.
- Candle indexes and `dot_index` values identify real chart data and must remain nonnegative. Never invent a negative index to draw into empty future space. If consistent extension beyond the newest candle is needed, that requires a separate future-bar endpoint in the drawing tool; it is not a candle index. Until then, end drawings on valid mapped anchors.
- Keep labels short: `S`, `R`, `SBR`, `RBS`, `QM`, `OCL`, or `FVG`. Do not put an explanation on the chart.
- Draw one item at a time. Read the screenshot and coordinate map first, identify the exact anchor candle(s), then preview once with `{candle_index, field}` (or `{candle_index, price}` for custom levels). Inspect the returned screenshot and placement, then confirm using that preview's `view_id`. If wrong, adjust the same preview — do not redraw at a different candle as a new call. If a stale ID is reported, call `observe` and use its latest map before retrying; never repeat the stale call. Do not cancel and redraw repeatedly to search for a better guess.
- After confirming, inspect the refreshed chart to make sure the drawing is visible and correctly placed before adding another.
- Avoid duplicate or crowded drawings. Remove an incorrect drawing instead of leaving it to confuse the chart; lock drawings only when they should stay fixed.

## 5. Report simply

Say what was marked, the timeframe, and the exact price or zone. If the evidence is incomplete, say it is unconfirmed and leave the chart unchanged.
