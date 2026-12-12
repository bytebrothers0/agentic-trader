# Pinned intel: right-to-left (right-anchored) Luap structure resolution

Date: 2026-12-12. Status: researched + experimented offline on H1; NOT wired into the bot.
Dataset note: experiments used H1 (near-perfect forward chain) as ground truth.

## Question
Why do loaded-bar counts (800 vs 2000) change indicator outputs, and can a
right-to-left algorithm make recent labels identical regardless of loaded bars?

## Answer (evidence-backed)
1. Local primitives are direction-free: a fractal swing at bar i needs only
   [i-L, i+L]; an IDM mitigation is per-IDM local (first trade-through after
   confirm). Identical in any loaded window containing that neighborhood
   (away from the edges). This is the FVG analogy: anchored at candle 3,
   scan 3->2->1; the predicate set is the same in either scan direction.
2. The segment chain is sequential and cannot be naively inverted:
   event E_k depends on E_{k-1} (prev_break, prev_swing, prev_dir).
   Authorizer = FIRST mitigation in (prev_break, break_k] — backward-greedy
   "latest mitigation before break" is wrong (A@10/C@15 counterexample).
   Forward replay from bar 0 therefore makes recent labels depend on
   total loaded history (window-start state, leg grouping, lock iteration).

## Backward recursive resolver (proven equivalent on H1)
resolve(idx, depth): find latest candidate break B at/before idx;
resolve parent event first (depth+1); validate B in (prev_break, B]:
  - swing-confirmation gate for from_range synthetics (break >= extreme+L),
  - re-formation gate: B.extreme > prev.extreme,
  - CHoCH expected-direction = forward hybrid rule:
      expected = event_dir  if event_dir == prev_emitted_dir
                 opposite(event_dir) if candidate.is_choch else event_dir
    (pure prev-based CHoCH direction FAILS: H1 CHOCH 3689.73 authorizer is
     bearish 3575.33 mit@1726; pure backward expected bullish -> discarded,
     cascades to BOS 3704.76. The candidate's engine is_choch flag is
     load-bearing and must be carried into the backward validation.)
  - authorizer = earliest mitigation in (prev_break, B] with
    candidate.extreme <= mit, confirm <= B, not self-level,
    not (avail==B and mit==B).
  - label CHOCH iff prev exists and dir != prev.dir (else engine flag).
Depth cap is an ANCHOR, not an approximation: depth >= events-in-slice + 1.
Post-filters: preference (same mit+dir -> deeper swing price wins),
interim suppression (later event with earlier mit confirming older swing).

Primitives must match forward exactly or equivalence fails (v1 measured 1/4):
candidates = BOSDetector external + synthesized confirmed swings;
IDM pool = full pipeline (selection + lock + shifting + BF/mother filters).
Raw fractal candidates + raw union pool scored 1/4 even at 2000 bars.

## H1 experiment results (swing=48, ground truth = forward @2000, 14 events)
Last-300 slice (BOS 3502.66, CHOCH 3689.73, BOS 3704.76, BOS 3823.16):
- loaded 2000/1200/800/500/400: backward D4/D6/D8/D100 all 4/4 identical;
  forward also 4/4 at >=400.
- loaded 300: forward AND backward both 2/4, identical missing events
  (3502 swing@1655 and 3689 swing@1674 predate window start@1700) —
  physically absent data, irrecoverable by any algorithm.
Last-800 slice @2000/@1200: backward D8/D100 8/8 identical; D4 fails
(anchor corruption: spurious BOS 3869.93@1513, missing 3975/4082/4146/4026).
Forward @800 last-800 slice: 7/8 (BOS 3975.42 swing@1192 predates window).

Physical invariance condition: loaded window must contain slice events'
swings + authorizer formations. H1 last-300 needs loaded >=400.
(M15 earlier: compute >=1100 reproduced last-800 slice vs compute@2000;
compute@1000 diverged.)

## Industry practice (sources)
- TradingView Pine (official execution-model docs): bar-by-bar execution
  from first accessible bar to most recent; var state persists across whole
  chart; execution bounded by calc_bars_count / plan bar limit (~20k bars);
  realtime bar = rollback + recalculate per tick. Pine BOS scripts draw
  pivots back at the extreme bar (visual right-to-left), computation is
  forward. TV buys invariance with long fixed history.
- Fractal locality: TA-Lib fractal, Pine ta.pivothigh/pivotlow,
  ta4j RecentFractalSwing* + getLatestSwingIndex (right-anchored API).
- MT5: fresh charts ~500 bars truncate state; ecosystem fix = scroll back
  2,000-3,000 bars manual warm-up; MT5 synthetic history discards 100 bars
  "to ensure calculation integrity" (official help).
- Quant stacks: separate load window from evaluation window; warm-up
  exclusion (no signals until warm-up completes); live = continuous
  event-driven state machine, never recomputed from truncated window.

## Recommendation for our stack
Fixed right-anchored compute window: always compute Luap on trailing
2000 bars ending at current candle (right edge pinned), display TF_BARS
slice. Structure resolution may be forward replay or backward recursion
(proven equivalent at depth >= slice_events+1 on same window/pool).
Backward version matches Luap's human reading (latest BOS first, find
supporting mitigated IDM, map current range) and localizes future compute.
RULE-09 50% retracement stays EXCLUDED per Part_2_Market_Structure_Mapping.md
line 49 unless explicitly re-decided (raw Part 2 spec has it; our
implementation refinement excludes it — re-adding needs chain re-verification).
isClosed gating of forming-bar wicks: separate behavior decision, not yet taken.

## H4 experiment (2026-12-12, swing=12, fetched 2000 bars Sep2025-Dec2026)
Forward@2000 GT = only 6 events: BOS 4059.32, BOS 4380.07, then ancient synth
CHOCH 3928.81 (extreme@233 Nov2025, mit@255 auth4030.65, break@1812 Oct2026),
CHOCH 4082.91, CHOCH 3502.66, CHOCH 3703.30.
Forward@500 (currently marked zones) = BOS 4282.30/4234.93/4110.61/4066.30/
3978.05 series + same last 3. The 3928 synth's mit@255 locks out the whole
4282-3978 series at 2000 (lock seg_lock anchored mit255 spans 1557 bars;
authorizers 4472.42/4368.17/4171.35/4184.42/4034.42 formed>=255 dropped).
Backward v2 (depth=emitted events, hybrid CHoCH rule, enum prev_dir fix):
- @2000 D6/D8/D100: 4/4 identical to forward@2000 on last-500 and last-800
  slices (incl. 3928 chain + 4082 CHOCH label). D4: 3/4 (anchor corruption).
- @800/@500: backward == forward exactly at same loading (same extras:
  @800 CHOCH 3995.78@1778 + BOS 3978.05; @500 the 4282-3978 series).
Prototype bug found+fixed: prev_dir passed as string vs LuapDirection enum
made emitted-BOS branch dead -> spurious BOS 4046.42@255 (auth bearish
4030.65 mit255) poisoned 3928 prev_break=255. Production forward code
compares enums correctly; backward code must convert.
Open H4 manual-pass issue: synth candidate expiry — 3928.81 pending swing
carried 1557 bars while price formed a full 4400->3900 structure series.
Whether 3928 zone or the 4282-3978 series is "invalid" is a Luap-rule
question (synth staleness / lock segment span), NOT settled by direction
of computation. Needs manual H4 pass at compute=2000 before any wiring.

## H4 range rerun (2026-12-12, window 28Aug16:00 bar1534 -> 16Nov16:00 bar1882)
Backward engine (v2-fixed) re-run ending 16Nov:
- loaded1883: CHOCH3928.81 + CHOCH4082.91 only (series4282-3978 missing);
  forward identical. loaded800: CHOCH3942.10 (swing@1265 Jun2026,
  mit@1274 auth4096.05, break@1812) + 4082 only; forward identical.
  -> ancient synth candidates (no expiry) lock out the series in BOTH
  directions; backward faithfully reproduces forward bug.
- loaded500 ending16Nov: series found (4234/4110/4066/3978/4082 auths
  identical to current display) PLUS CHOCH4324.48@1547 (back) /
  CHOCH4310.77@1549 (fwd preference twin-swap, same mit@1510 auth4628.65),
  and BOS4282.30 auth4340.58 mit@1593 in BOTH directions — proving current
  display authorizer 4472.42 mit@1558 is a window-start artifact
  (Dec500 window has no prior event; with prior 4310/4324 segment the
  first bearish mit after break1549 is 4340.58@1593).
- Backward preference gap: forward swaps first-break twin4324.48@1547 to
  deeper4310.77@1549 under same mit; backward post-filter keeps4324.48
  (then4310 fails re-formation vs4324). Fix: twin lookahead deferral in
  backward validation (defer B if deeper same-mit break follows).
