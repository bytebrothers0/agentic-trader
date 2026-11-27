# Key levels — Alchemist MSNR (first-pass notes)

**Status:** Research-derived starting point. OCL uses the two-candle rule below; other rules remain working notes. These describe a chart-reading framework, not a validated trading edge or promise of profitability.

## Purpose

A key level marks a price area where the agent should pay attention. A level is context, not an entry signal by itself. The agent must not infer a trade solely because price touches a line; entry and confirmation rules belong in later strategy documents.

This file covers classic A/V support and resistance, Quasimodo (QM/QML), fair value gaps (FVG), open-close levels (OCL), freshness, role flips, and timeframe selection. It does not settle every advanced setup.

## Classic A/V levels

Use completed candles. Anchor the level at the relevant **body close**, not at the wick tip:

- **A / resistance:** a bullish candle followed by a bearish reversal. Mark the close of the bullish candle (the top of its body). Short chart label: `A` or `R`.
- **V / support:** a bearish candle followed by a bullish reversal. Mark the close of the bearish candle (the bottom of its body). Short chart label: `V` or `S`.

The candle sequence identifies the candidate level; the close gives its price. Wicks show the candle's extremes and can show a test or sweep, but are not the anchor for this A/V definition. Do not silently substitute a swing high/low, wick, or nearby round number for the body-close price.

**Confidence: medium.** The Alchemist SNR Part 1 transcript and an MSNR guide independently describe the bullish-to-bearish / bearish-to-bullish pattern and body-close anchor. The transcript is hosted by a third-party transcription site, and the guide is a vendor's interpretation rather than an independently verified course document. [Alchemist SNR Part 1 transcript](https://summ.site/en-GB/summary/alchemist-snr-part-1) · [MSNR Pro guide](https://msnr.pro/guide.html)

## Freshness and tests

- **Fresh:** price has not returned to the level after it formed.
- **Tested / unfresh:** price has revisited the level. One public MSNR guide counts a wick touch as a test; use that convention unless the strategy owner specifies another one.
- A test does not guarantee a reaction or invalidate the level. Track the number and direction of later interactions instead of describing a tested level as certain to hold.
- Do not impose a fixed maximum number of tests from this document. Public material differs on how repeated uses affect a level, especially across higher timeframes.

**Confidence: medium-low.** The transcript says used levels are less fresh and may be less likely to hold; the vendor guide gives a specific wick-touch convention. Exact touch accounting and reuse limits are not consistently established across sources. [Transcript](https://summ.site/en-GB/summary/alchemist-snr-part-1) · [MSNR Pro guide](https://msnr.pro/guide.html)

## Breaks and role flips

A level's role can change after price breaks through it:

- Resistance broken upward and later respected from above may be called **RBS** (resistance becomes support).
- Support broken downward and later respected from below may be called **SBR** (support becomes resistance).

Record the break and the later retest separately. A wick passing through is not the same evidence as a candle body closing through; do not call a confirmed role flip from a wick alone. Until a retest/reaction supports the new role, label it a **flip candidate**. This conservative confirmation wording is an operating rule for the agent, not a claim that every public variant requires the same retest.

**Confidence: medium.** Role reversal after a break is described in the transcript and the MSNR guide; the guide distinguishes a body close through from a simple wick touch. [Transcript](https://summ.site/en-GB/summary/alchemist-snr-part-1) · [MSNR Pro guide](https://msnr.pro/guide.html)

## Quasimodo (QM / QML)

Treat QM as a **structure-based reversal level**, not as an ordinary A/V level. The strategy owner's starting definition is a relevant support/resistance level being broken twice. Mark the level and both break events as a QM candidate; do not treat the label alone as an entry signal.

Record the original level and both distinct break events, including whether each event was a wick touch or a candle body/close break. Do not silently count wick touches as confirmed breaks. Some public MSNR notes add a subsequent break of the nearest opposing structure as confirmation, but the exact Alchemist sequence is not settled by reliable public sources; keep that as an unconfirmed refinement until the strategy owner supplies examples.

**House-rule status: provisional.** The owner's “S/R broken twice” description is the working rule. Public MSNR notes describe a more specific sequence with body breaks and a subsequent break of nearby opposing structure, but the available material is a user-uploaded cheat sheet and does not establish a universal Alchemist definition. Exact candle ordering and break qualification need examples/confirmation. [Public MSNR key-level notes](https://es.scribd.com/document/972717478/MSNR-KEY-LEVELS-Cheatbook)

## Fair value gaps (FVG)

Treat an FVG as a **price zone**, not a single-price line. Under the common three-candle wick-to-wick definition, use the first and third candles to set its boundaries; the middle candle is the intervening move:

- **Bullish FVG:** candle 1 high is below candle 3 low. Zone = `[candle 1 high, candle 3 low]`.
- **Bearish FVG:** candle 1 low is above candle 3 high. Zone = `[candle 3 high, candle 1 low]`.

Use completed candles so candle 3 has closed before treating the zone as confirmed. Draw the full zone as a box spanning its two price boundaries. Do not replace it with the middle candle's body, an open-close gap, or an estimated centerline. An FVG's presence alone is not a trade signal and does not prove price will return to fill it.

**Freshness for FVGs:** call the zone fresh until later price action trades back into it. Mark it tested/unfresh once price first enters the zone, and record how deeply it was revisited. Whether a partial touch, midpoint, or full traversal counts as “mitigated” depends on the house rule; do not assume a touch fully fills or invalidates the zone.

**Confidence: medium for the geometry; low for trading implications and mitigation rules.** The standard wick-boundary three-candle geometry is independently described in ICT educational material and technical explainers. Public sources vary on filters, fill/mitigation, and how to trade the zone, so those are intentionally not prescribed here. [ICT mentorship notes on FVG geometry](https://armanshaban.com/wp-content/uploads/2024/07/EP03-Harnessing-FVGs-in-ICT.pdf) · [FVG construction and limitations](https://charttheorylab.com/en/learn/ict/fair-value-gaps)

## Timeframe selection

Start with the higher-timeframe chart to find the relevant area, then inspect a lower timeframe only to refine or understand price action within that area. Keep each level tagged with the timeframe that formed it. Do not promote a lower-timeframe level to the main setup level without checking the higher-timeframe context.

**Confidence: medium.** The Alchemist transcript explicitly teaches selecting higher-timeframe levels before lower-timeframe refinement; independent practitioner material describes a similar top-down workflow. [Transcript](https://summ.site/en-GB/summary/alchemist-snr-part-1) · [Community walkthrough](https://threadreaderapp.com/scrolly/1903175892249235886)

## Open-close levels (OCL)

An OCL forms when two consecutive candles have the same colour: both bullish or both bearish. Mark the level at the first candle's close. Keep OCL separate from the classic A/V reversal rule; do not require a third candle.

The first-candle-close anchor follows the [Alchemist SNR Part 1 transcript](https://summ.site/en-GB/summary/alchemist-snr-part-1).

## Fresh and unfresh labels across level types

Use these status labels consistently for A/V levels, QM levels, and FVG zones:

- `fresh`: no post-formation return/test is observed.
- `tested` / `unfresh`: price has revisited the level or entered the zone. For a horizontal line, a wick touch counts as a test under the MSNR Pro convention. For an FVG, record the deepest penetration as well as the first entry.
- `broken`: price has closed through a line or moved completely through a zone. Keep this separate from “tested.”
- `flip candidate`: a broken A/V level may be changing role; confirm with the later reaction/retest before labeling RBS or SBR.

Freshness is a descriptive state, not a probability guarantee. Do not reset a level to fresh after a break unless the strategy owner defines a specific rule for that level family. Public Alchemist material allows some higher-timeframe levels to be reused, so do not delete or disqualify a level solely because it is unfresh.

## Drawing and reporting checklist

When marking a level, the agent should:

1. Identify the completed candle sequence and timeframe.
2. Resolve the exact body-close price from chart data; do not copy a visually estimated price when an exact candle field is available.
3. Draw a thin horizontal line for a single-price level, or a box for an FVG zone. Start the drawing at the candle/structure that defines it.
4. Use a short label: `A` / `R`, `V` / `S`, `QM`, `FVG`, `RBS`, or `SBR`. Avoid long explanations on the chart.
5. Report the level type, timeframe, source candle/index, exact price or zone boundaries, and state (`fresh`, `tested`, `broken`, or `flip candidate`).
6. Keep the drawing attached to its defining price and candle coordinates when the chart is resized or navigated.

If the candle sequence is ambiguous, the candle is incomplete, or the tool cannot resolve the intended body close, ask for clarification or mark the level as uncertain rather than guessing.

## Evidence limits

These sources document how practitioners describe the method; they do not establish that the rules predict profitable outcomes. Some are third-party transcripts or vendor/community explanations, and public definitions vary. No win rate, expected return, or risk parameter is inferred here. Strategy-owner examples and corrections should take precedence and be recorded as explicit house rules in later revisions.
