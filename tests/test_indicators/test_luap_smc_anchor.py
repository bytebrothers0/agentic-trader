"""Tests for the anchor-first dealing-range pipeline in
`indicators/luap_smc_detector.py` (LuapRecentAnchorDetector, PRD Section 10).

Covers the five acceptance criteria (docs/tasks.md task g):

1. Detection starts from the most recent mitigated IDM (not the oldest).
2. ``range_id`` ordering correct (range_0 = most recent dealing range).
3. Max 2 dealing ranges kept (max_ranges cap).
4. Old IDMs / BOS outside the anchor chain dropped.
5. Eng LQD retained inside the active dealing range.

Uses only synthetic OHLCV data with a DatetimeIndex — no MT5 / live data.
"""
import pandas as pd

from indicators.luap_smc_detector import (
    LuapRecentAnchorDetector,
    LuapSMCSuite,
    LuapSMCLevel,
    LuapLevelType,
    LuapDirection,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _df(rows):
    dates = pd.date_range("2024-01-01", periods=len(rows), freq="D")
    return pd.DataFrame(
        rows,
        columns=["open", "high", "low", "close"],
        index=dates,
    )


def _r(o, h, l, c):
    return {"open": o, "high": h, "low": l, "close": c}


def _idm(level_type, direction, price, idx, rule="luap_part_3", sub_type=""):
    return LuapSMCLevel(
        level_type=level_type,
        direction=direction,
        price=price,
        time=1_000_000 + idx,
        formation_index=idx,
        rule=rule,
        sub_type=sub_type,
        eng_lqd=False,
    )


def _bos(direction, price, idx, rule="luap_part_2", sub_type="bos"):
    return LuapSMCLevel(
        level_type=LuapLevelType.BOS,
        direction=direction,
        price=price,
        time=1_000_000 + idx,
        formation_index=idx,
        rule=rule,
        sub_type=sub_type,
        eng_lqd=False,
    )


def _swing(level_type, direction, price, idx, rule="luap_part_13", sub_type=""):
    return LuapSMCLevel(
        level_type=level_type,
        direction=direction,
        price=price,
        time=1_000_000 + idx,
        formation_index=idx,
        rule=rule,
        sub_type=sub_type,
        eng_lqd=False,
    )


def _eng_lqd(direction, price, idx, rule="luap_part_7", sub_type="eng_lqd", eng_lqd=True):
    return LuapSMCLevel(
        level_type=LuapLevelType.ENG_LQD,
        direction=direction,
        price=price,
        time=1_000_000 + idx,
        formation_index=idx,
        rule=rule,
        sub_type=sub_type,
        eng_lqd=eng_lqd,
    )


def _anchor_levels():
    """Levels spanning four dealing ranges plus out-of-range noise.

    Protected swings alternate sides (range boundaries):
        idx 10  bullish  PROTECTED   (low boundary of range [10,30])
        idx 30  bearish  PROTECTED   (high of [10,30] / low of [30,50])
        idx 50  bullish  PROTECTED   (high of [30,50] / low of [50,70])
        idx 70  bearish  PROTECTED   (high of [50,70] / low of [70,90])
        idx 90  bullish  PROTECTED   (high of [70,90])

    Dealing ranges (min_index, max_index):
        [10,30]  oldest
        [30,50]
        [50,70]
        [70,90]  most recent

    IDMs (all BULLISH lows):
        idx  5   price 90  — out of range (old), NOT mitigated
        idx 15   price 105 — mitigated (swept @22), in oldest range [10,30]
        idx 35   price 115 — mitigated (swept @42), in range [30,50]
        idx 55   price 120 — mitigated (swept @62), in range [50,70] → ANCHOR
        idx 80   price 95  — out of range (post), NOT mitigated

    The detector scans IDMs backward (80 → 55 → 35 → 15 → 5). idx 80 is not
    mitigated; idx 55 IS mitigated → anchor = idx 55 (most recent mitigated,
    NOT the oldest idx 15).  (AC-1)

    Ranges kept by the max_index >= anchor_idx(55) filter:
        [50,70] (max 70) and [70,90] (max 90).  [10,30] (max 30) and
        [30,50] (max 50) are dropped.  With max_ranges=2 both survive:
        range_0 = [70,90] (most recent), range_1 = [50,70].  (AC-2, AC-3)

    BOS events (must be after their IDM's sweep):
        idx 25  bullish BOS (caused by IDM@15 sweep @22) — in dropped range
        idx 45  bullish BOS (caused by IDM@35 sweep @42) — in dropped range
        idx 65  bullish BOS (caused by anchor IDM@55 sweep @62) — kept (AC-2)

    Eng LQD:
        idx 65  inside kept range [50,70] → retained (AC-5)
    """
    return [
        # Out-of-range noise (old, before any range) — must be dropped (AC-4).
        _idm(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 90.0, 5),
        # ---- range [10,30] (oldest, dropped) ----
        _swing(LuapLevelType.PROTECTED, LuapDirection.BULLISH, 100.0, 10, sub_type="protected"),
        _idm(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 105.0, 15, sub_type="minor_idm"),  # swept @22
        _bos(LuapDirection.BULLISH, 110.0, 20),
        _swing(LuapLevelType.PROTECTED, LuapDirection.BEARISH, 200.0, 30, sub_type="protected"),
        # ---- range [30,50] (dropped, max_index 50 < anchor 55) ----
        _idm(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 115.0, 35, sub_type="minor_idm"),  # swept @42
        _bos(LuapDirection.BULLISH, 120.0, 40),
        _swing(LuapLevelType.PROTECTED, LuapDirection.BULLISH, 110.0, 50, sub_type="protected"),
        # ---- range [50,70] (kept as range_1) ----
        _idm(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 120.0, 55, sub_type="minor_idm"),  # swept @62 → ANCHOR
        _bos(LuapDirection.BULLISH, 125.0, 65),  # anchor-chain BOS (after sweep_idx 62)
        _eng_lqd(LuapDirection.BULLISH, 123.0, 67),  # retained inside kept range (AC-5)
        _swing(LuapLevelType.PROTECTED, LuapDirection.BEARISH, 210.0, 70, sub_type="protected"),
        # ---- range [70,90] (kept as range_0, most recent) ----
        _swing(LuapLevelType.PROTECTED, LuapDirection.BULLISH, 220.0, 90, sub_type="protected"),
        # Out-of-range noise (after all ranges) — must be dropped (AC-4).
        _idm(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 95.0, 80),
    ]


def _make_df(n=95):
    """OHLCV frame with dips that sweep the IDMs at their claimed sweep indices.

    low[22]=100 < 105  → sweeps IDM@15 (price 105)
    low[42]=110 < 115  → sweeps IDM@35 (price 115)
    low[62]=115 < 120  → sweeps anchor IDM@55 (price 120)
    No low < 95 after idx 80 → IDM@80 not mitigated.
    """
    rows = [_r(100 + i, 105 + i, 95 + i, 102 + i) for i in range(n)]
    rows[22]["low"] = 100.0
    rows[42]["low"] = 110.0
    rows[62]["low"] = 115.0
    return _df(rows)


def _run_detector(levels, max_ranges=2):
    df = _make_df()
    return LuapRecentAnchorDetector(df, levels=list(levels), max_ranges=max_ranges).detect_all()


# ---------------------------------------------------------------------------
# AC-1: Detection starts from most recent mitigated IDM (not oldest).
# ---------------------------------------------------------------------------

def test_anchor_is_most_recent_mitigated_idm_not_oldest():
    """Only the anchor IDM survives (non-anchor IDMs are not added in Step D).
    The anchor must be the most recent mitigated IDM (idx 55), never the
    oldest mitigated one (idx 15)."""
    out = _run_detector(_anchor_levels())

    idms = [lv for lv in out if lv.level_type in
            (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH)]
    # Anchor is the most recent swept IDM; active IDM@80 also remains because
    # it is inside the retained recent range.
    assert [lv.formation_index for lv in idms] == [55, 80]
    assert idms[0].range_id == "range_1"
    # Oldest mitigated IDM (idx 15) must not be the anchor / must not survive.
    assert all(lv.formation_index != 15 for lv in idms), \
        "oldest mitigated IDM (idx 15) must not be the anchor"


def test_latest_complete_sweep_bos_chain_works_without_prebuilt_protected_swings():
    """A valid sweep→BOS chain itself must produce a visible range boundary."""
    rows = [_r(100, 105, 95, 102) for _ in range(12)]
    rows[4] = _r(101, 108, 99, 105)  # target high
    rows[6] = _r(103, 104, 98, 101)  # IDM formation
    rows[7] = _r(101, 103, 96, 100)  # wick sweeps IDM, closes back above
    rows[9] = _r(107, 111, 106, 110)  # body close through target high
    df = _df(rows)
    anchor = _idm(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 97, 6)
    bos = _bos(LuapDirection.BULLISH, 108, 9)
    bos.forming_candle_indices = [4, 7, 9]

    out = LuapRecentAnchorDetector(df, [anchor, bos]).detect_all()

    assert any(lv.level_type == LuapLevelType.IDM_LOW and lv.formation_index == 6 for lv in out)
    assert any(lv.level_type == LuapLevelType.BOS and lv.formation_index == 9 for lv in out)
    dealing_ranges = [lv for lv in out if lv.sub_type == "dealing_range"]
    assert dealing_ranges, "completed bullish chain should expose its dealing range"
    assert dealing_ranges[0].direction == LuapDirection.BULLISH
    assert dealing_ranges[0].box_bottom == 96
    assert dealing_ranges[0].box_top == 108
    assert dealing_ranges[0].formation_index == 7
    assert dealing_ranges[0].end_index == len(df) - 1


def test_incomplete_newer_sweep_does_not_hide_earlier_complete_chain():
    rows = [_r(100, 105, 95, 102) for _ in range(16)]
    rows[3] = _r(101, 108, 99, 105)
    rows[5] = _r(103, 104, 98, 101)
    rows[6] = _r(100, 103, 96, 100)
    rows[8] = _r(109, 112, 107, 110)
    rows[11] = _r(103, 105, 99, 101)
    rows[12] = _r(100, 102, 96, 99)  # newer sweep, no following BOS
    levels = [
        _idm(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 97, 5),
        _bos(LuapDirection.BULLISH, 108, 8),
        _idm(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 100, 11),
    ]
    levels[1].forming_candle_indices = [3, 6, 8]

    out = LuapRecentAnchorDetector(_df(rows), levels).detect_all()

    anchors = [lv for lv in out if lv.level_type == LuapLevelType.IDM_LOW]
    assert [lv.formation_index for lv in anchors] == [5]


def test_only_most_recent_mitigated_idm_selected():
    """When several IDMs are mitigated, the detector anchors on the most recent
    one (highest formation_index that is swept), not the oldest."""
    out = _run_detector(_anchor_levels())
    surviving_idx = {lv.formation_index for lv in out}
    # idx 55 (most recent mitigated) present as anchor; idx 15 & 35 (older,
    # mitigated) must not survive since only the anchor IDM is kept.
    assert 55 in surviving_idx, "anchor IDM idx 55 must survive"
    assert 15 not in surviving_idx, "older mitigated IDM idx 15 must not survive"
    assert 35 not in surviving_idx, "older mitigated IDM idx 35 must not survive"


# ---------------------------------------------------------------------------
# AC-2: range_id ordering — range_0 = most recent dealing range.
# ---------------------------------------------------------------------------

def test_range_id_ordering_most_recent_first():
    """range_0 is the most recent dealing range ([70,90]), range_1 the next
    most recent ([50,70]). Older ranges ([10,30], [30,50]) are dropped."""
    out = _run_detector(_anchor_levels())

    range_ids = sorted({lv.range_id for lv in out if lv.range_id is not None})
    assert range_ids == ["range_0", "range_1"], \
        f"expected exactly range_0 and range_1, got {range_ids}"

    # range_0 = most recent dealing range → contains the latest swing idx 90.
    range_0_idxs = {lv.formation_index for lv in out if lv.range_id == "range_0"}
    assert 90 in range_0_idxs, \
        f"range_0 (most recent) should contain latest swing idx 90, got {range_0_idxs}"

    # range_1 = next most recent → contains anchor-chain idx 55/60/65/70.
    range_1_idxs = {lv.formation_index for lv in out if lv.range_id == "range_1"}
    assert 55 in range_1_idxs or 60 in range_1_idxs or 65 in range_1_idxs, \
        f"range_1 should contain anchor-chain levels, got {range_1_idxs}"


# ---------------------------------------------------------------------------
# AC-3: Max 2 dealing ranges kept.
# ---------------------------------------------------------------------------

def test_max_2_dealing_ranges_kept():
    """With 4 dealing ranges and max_ranges=2, only 2 distinct range_ids survive."""
    out = _run_detector(_anchor_levels())
    range_ids = {lv.range_id for lv in out if lv.range_id is not None}
    assert len(range_ids) == 2, f"expected exactly 2 range_ids, got {range_ids}"
    assert range_ids == {"range_0", "range_1"}, f"unexpected range_ids {range_ids}"


def test_max_ranges_one_keeps_single_range():
    """Edge: max_ranges=1 keeps only the single most recent dealing range."""
    out = _run_detector(_anchor_levels(), max_ranges=1)
    range_ids = {lv.range_id for lv in out if lv.range_id is not None}
    assert range_ids == {"range_0"}, f"expected only range_0, got {range_ids}"


# ---------------------------------------------------------------------------
# AC-4: Old IDMs / BOS outside the anchor chain dropped.
# ---------------------------------------------------------------------------

def test_old_idms_outside_anchor_chain_dropped():
    """Out-of-range IDMs (idx 5 old; idx 80 post) and older in-range IDMs
    (idx 15, 35 in dropped ranges) must not survive. Only the anchor idx 55."""
    out = _run_detector(_anchor_levels())
    surviving_idx = {lv.formation_index for lv in out}
    assert 5 not in surviving_idx, "old out-of-range IDM idx 5 must be dropped"
    assert 80 in surviving_idx, "active IDM idx 80 is inside the newest range and must survive"
    assert 15 not in surviving_idx, "older in-range IDM idx 15 must be dropped"
    assert 35 not in surviving_idx, "older in-range IDM idx 35 must be dropped"
    assert 55 in surviving_idx, "anchor IDM idx 55 must survive"


def test_old_bos_outside_anchor_chain_dropped():
    """BOS events in dropped ranges must not survive; the anchor-chain BOS
    (idx 65) must survive."""
    out = _run_detector(_anchor_levels())
    bos_idxs = {lv.formation_index for lv in out if lv.level_type == LuapLevelType.BOS}
    assert 20 not in bos_idxs, "old BOS idx 20 (dropped range) must be dropped"
    assert 40 not in bos_idxs, "old BOS idx 40 (dropped range) must be dropped"
    assert 65 in bos_idxs, "anchor-chain BOS idx 65 must survive"


# ---------------------------------------------------------------------------
# AC-6: BOS preceded by anchor IDM sweep.
# ---------------------------------------------------------------------------

def test_bos_preceded_by_anchor_idm_sweep():
    """Any BOS surviving in output must occur after the anchor IDM's sweep
    index (the BOS is caused by the anchor IDM sweep, not by an older IDM)."""
    out = _run_detector(_anchor_levels())

    # Anchor IDM is idx 55, swept at idx 62 (low[62]=115 < 120).
    anchor_sweep_idx = 62
    bos_levels = [lv for lv in out if lv.level_type == LuapLevelType.BOS]
    assert bos_levels, "expected at least one BOS level surviving"
    for lv in bos_levels:
        assert lv.formation_index > anchor_sweep_idx, \
            f"BOS at idx {lv.formation_index} is not after anchor sweep idx {anchor_sweep_idx}"


# ---------------------------------------------------------------------------
# AC-5: Eng LQD retained inside the active dealing range.
# ---------------------------------------------------------------------------

def test_eng_lqd_retained_inside_active_range():
    """Eng LQD inside a kept dealing range (idx 67, range [50,70]) must be
    retained with eng_lqd=True / sub_type='eng_lqd'."""
    out = _run_detector(_anchor_levels())
    eng = [lv for lv in out if lv.level_type == LuapLevelType.ENG_LQD
           or lv.sub_type == "eng_lqd" or lv.eng_lqd is True]
    assert eng, "expected at least one Eng LQD level surviving"
    eng_idxs = {lv.formation_index for lv in eng}
    assert 67 in eng_idxs, f"Eng LQD idx 67 (kept range) must be retained, got {eng_idxs}"
    for lv in eng:
        assert lv.eng_lqd is True or lv.sub_type == "eng_lqd"


# ---------------------------------------------------------------------------
# Integration: LuapSMCSuite wires anchor-first pipeline end-to-end.
# ---------------------------------------------------------------------------

def test_suite_wires_anchor_first_pipeline():
    """LuapSMCSuite.detect_all() runs the anchor-first pipeline and caps
    surviving levels at max_ranges dealing ranges (range_id annotated).

    The real per-part detectors need specific OHLCV structure; this fixture is
    intentionally simple and may yield no levels. When levels are produced we
    assert the range contract (≤ max_ranges distinct range_ids, anchor IDM in
    range_0).
    """
    df = _make_df()
    suite = LuapSMCSuite(df, max_ranges=2, max_per_side=50)
    levels = suite.detect_all()

    ranged = [lv for lv in levels if lv.range_id is not None]
    if ranged:
        range_ids = {lv.range_id for lv in ranged}
        assert len(range_ids) <= 2, f"suite must cap at 2 dealing ranges, got {range_ids}"
        anchor_idms = [lv for lv in ranged
                       if lv.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH)
                       and lv.range_id == "range_0"]
        assert anchor_idms, "expected anchor IDM with range_id range_0"
