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
4. Consume the IDM mitigation for this structure event. Another pivot or range boundary break cannot emit another BOS from the same IDM takeout. A new valid IDM must form and be mitigated before another structure event is eligible. Its confirmation may share the prior structure event's bar, but its mitigation must occur later.

### Bearish BOS

1. A valid bearish-leg pullback establishes the active IDM high (`x`). A newer valid pullback replaces an older, unmitigated IDM.
2. Price trades strictly above that IDM high by wick or body. That mitigation confirms the leg's relevant swing low.
3. Price later breaks below the confirmed swing low by wick or body. Emit one bearish **BOS**.
4. Consume the IDM mitigation. Another pivot or range boundary break cannot emit another BOS from the same IDM takeout.

### CHoCH

A **CHoCH** is the opposite-direction break of the protected swing. It also requires a newly formed, valid IDM in the leg being reversed and a prior wick-or-body mitigation of that IDM. Emit one CHoCH for that mitigation, flip the active directional state, and start a new leg. Later pivots cannot repeat the CHoCH until a new IDM is formed and mitigated.

A candidate whose broken swing point **is** the IDM point itself is never a BOS/CHoCH: price breaking that level is the IDM mitigation (for example, the H4 dealing-range extreme at 4082.907), which confirms the leg's opposite swing. That mitigation must stay available to authorize the later BOS/CHoCH that breaks the confirmed swing; it cannot be consumed by a structure event at the IDM's own level. BOS/CHoCH are emitted only from breaks of confirmed swing points.

The confirmed swing is the leg's opposite extreme formed **before** the IDM mitigation (lowest low / highest high in the IDM-formation-to-mitigation window, excluding the IDM bar itself). Verified H4 chain from 4082.907: mitigation 336 confirms low 3869.928 (bar 315), broken at 370 → bearish BOS; IDM 3595.287 mitigated 411 confirms low 3502.662 (bar 408), broken at 425 → bearish BOS; IDM 3689.734 mitigated 440 confirms low 3426.481 (bar 426), never broken → no bearish BOS; IDM 3615.898 swept 444 confirms high 3704.764 (bar 441), broken at 461 → bullish BOS; IDM 3754.349 swept 473 confirms high 3823.158 (bar 472), broken at 489 → bullish BOS. In reference-candle mode the detector synthesizes a break candidate for a confirmed swing when the standalone swing engine emitted none for that swing (it can lose the range extreme when an intervening unconfirmed break re-bases it), and IDM selection keeps pullbacks formed after a raw CHoCH (they may authorize the next BOS) while still dropping pullbacks formed before a reversal.

Mitigation search starts at IDM formation only for genuine pre-break IDMs (stored mitigation before confirm); all other IDMs resolve from confirm onwards, so a leg-internal breach between formation and confirm (the pullback itself) never masquerades as mitigation. The broken swing must have been formed at/before the mitigation that confirms it. These guards were verified on every dashboard timeframe (M1/M3/M5/M15/M30/M45/H1/H2/H4/D1, 500 bars each): e.g. M45 CHOCH 3607.315 (swing 137) is not authorized by mitigation at 126, and M30 BOS 3795.441 (swing 329) is not authorized by mitigation at 288.

IDM shifting is enforced in the Luap layer: an IDM superseded by a newer same-direction IDM confirmed before the older IDM's mitigation is dropped (it must not stretch across later structure levels). Dropped examples: M45 IDM_LOW 3726.355 (formed 318, mitigated 440, superseded by 3769.316 confirmed 435) and 3557.453 (never mitigated), H2 4078.639, D1 3351.207/5044.474, M3 3727.409, M5 3768.649, M15 3776.854, M30 3645.394 (superseded by 3647.665 confirmed 213 < mitigation 250; its event is preserved via 3647) and 3803.096. H1/H4 chains contain no shifted IDMs.

The same confirmed-swing logic applies on H1 (swing length 50, IDM swing 3, pre-break IDMs). Verified H1 chain: IDM 3595.287 mitigated 168 confirms low 3502.662 (162), broken 224 → bearish BOS; IDM 3575.333 mitigated 233 → bullish COCH 3689.734 (181) broken 277; IDM 3615.898 swept 292 confirms high 3704.764 (279), broken 357 → bullish BOS; IDM 3645.394 mitigated 375 confirms high 3778.042 (360), broken 389 → bullish BOS (synthesized — no swing-50 external candidate; interim pivot 3766.398@366 is not the range extreme); IDM 3754.952 swept 394 (pre-break: mitigation before its confirm bar 459, which is the BOS bar itself) confirms high 3823.158 (393), broken 459 → bullish BOS. Mitigation is therefore searched from IDM formation, not only after confirm: pre-break IDMs are mitigated before their anchoring break. An IDM confirmed on the break bar may authorize that break only when its mitigation is strictly before the break bar. IDM 3717.576 swept 479 confirms high 3854.346 (460), never broken → no BOS after it.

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
- A consumed IDM cannot authorize a second structure event. The next accepted event must link to an IDM confirmed on or after the previous event bar, mitigated on a later bar, and taken before the candidate break.
- Equal-level behavior follows the strict break convention: `low < IDM_LOW` and `high > IDM_HIGH`.
