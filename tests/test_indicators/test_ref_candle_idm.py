"""Tests for the reference-candle ("candle 1") inducement family.

Rule: EVERY candle can be candle 1 — its high/low define a range — but the rule
follows the structure. In an upside structure a later candle taking candle 1's
LOW arms the pullback and a later candle taking candle 1's HIGH completes it;
the lowest low of that pullback series is the IDM. A downside structure mirrors
(candle 1's HIGH then LOW -> the highest high is the IDM).
"""
import pandas as pd

from indicators.bos_detector import BOSDetector, BOSDirection, BOSLevel
from indicators.idm_detector import (IDMDetector, IDMType, IDMDirection,
                                     RefCandleIDMDetector)
from indicators.swings import find_pivots


def _df(rows):
    dates = pd.date_range("2024-01-01", periods=len(rows), freq="D")
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"],
                        index=dates)


# Up-leg that breaks structure at bars 4 and 10 (BOS up), so the structure gate
# is bullish from bar 4 on. Bar 10 -> BOS.
BULL = [
    (99.0, 99.5, 97.5, 98.0),      # 0
    (98.0, 98.5, 96.0, 96.5),      # 1
    (96.5, 97.0, 94.0, 96.0),      # 2
    (96.0, 99.5, 95.5, 99.0),      # 3
    (99.0, 102.0, 98.5, 101.5),    # 4  BOS up
    (101.5, 104.0, 101.0, 103.5),  # 5
    (103.5, 106.0, 103.0, 105.6),  # 6
    (105.6, 105.8, 103.4, 104.0),  # 7
    (104.0, 104.5, 101.5, 102.0),  # 8
    (102.0, 104.5, 101.9, 104.2),  # 9
    (104.2, 107.5, 103.9, 107.0),  # 10 BOS up
    (107.0, 108.0, 106.5, 107.5),  # 11
    (107.5, 107.8, 105.0, 105.5),  # 12 takes 106.5 -> pullback
    (105.5, 106.0, 103.0, 103.5),  # 13 lowest low 103
    (103.5, 106.0, 103.0, 105.5),  # 14
    (105.5, 109.5, 105.0, 109.0),  # 15 takes 108 -> continuation
    (109.0, 110.0, 108.5, 109.5),  # 16
    (109.5, 110.0, 107.0, 107.5),  # 17
    (107.5, 108.0, 102.0, 102.5),  # 18 body close 102.5 < 103 -> broken
]

_KW = dict(bos_swing_length=2, bos_internal_length=2, swing_tol_atr=0.0)


def _ref(df, **kw):
    return RefCandleIDMDetector(df, **{**_KW, **kw}).detect_all()


def _mirror(rows, base=200.0):
    return [(base - c, base - l, base - h, base - o) for o, h, l, c in rows]


def test_idm_side_follows_the_leg_it_belongs_to():
    lv = _ref(_df(BULL))
    assert {x.rule for x in lv} == {"ref_candle"}
    lows = {(x.price, x.formation_index) for x in lv
            if x.idm_type == IDMType.IDM_LOW}
    highs = {(x.price, x.formation_index) for x in lv
             if x.idm_type == IDMType.IDM_HIGH}
    # Range lows for the up-breaks, plus the range high that fed the closing
    # down-break (bar 18) — each IDM belongs to the break it precipitates.
    assert lows == {(94.0, 2), (101.5, 8), (103.0, 13)}
    assert highs == {(110.0, 16)}
    assert all(x.direction == IDMDirection.BULLISH for x in lv
               if x.idm_type == IDMType.IDM_LOW)
    assert all(x.direction == IDMDirection.BEARISH for x in lv
               if x.idm_type == IDMType.IDM_HIGH)


def test_pullback_preceding_a_choch_is_detected():
    """The gate reads the structure at the continuation, not at candle 1.

    Candle 1 lies *before* its break, so gating on candle 1's bar misses every
    pullback that precipitates a reversal (and the first break in view). Here the
    down-leg rallies, pulls back, then breaks up — the pullback low (108 @11) is
    the IDM, even though the structure was still bearish at candle 1 (bar 8).
    """
    rows = [
        (120.0, 121.0, 119.0, 120.5),   # 0
        (120.5, 121.0, 118.0, 118.5),   # 1
        (118.5, 119.0, 116.0, 116.5),   # 2
        (116.5, 117.0, 114.0, 114.5),   # 3
        (114.5, 115.0, 112.0, 112.5),   # 4
        (112.5, 113.0, 110.0, 110.5),   # 5
        (110.5, 111.0, 108.0, 108.5),   # 6  down-leg low
        (108.5, 112.0, 108.0, 111.5),   # 7  rally
        (111.5, 116.0, 111.0, 115.5),   # 8  candle 1 (h116 / l111)
        (115.5, 116.0, 113.0, 113.5),   # 9
        (113.5, 114.0, 110.0, 110.5),   # 10 takes 111 -> pullback
        (110.5, 111.0, 108.0, 108.5),   # 11 pullback low 108 -> IDM
        (108.5, 113.0, 108.0, 112.5),   # 12
        (112.5, 118.0, 112.0, 117.5),   # 13 takes 116 -> CHoCH up
    ]
    lv = _ref(_df(rows))
    hit = next(x for x in lv if x.formation_index == 11)
    assert hit.idm_type == IDMType.IDM_LOW
    assert hit.price == 108.0
    assert hit.confirm_index == 13         # pullback completion bar


def test_downside_structure_marks_range_highs_only():
    lv = _ref(_df(_mirror(BULL)))
    assert all(x.idm_type == IDMType.IDM_HIGH for x in lv)
    assert all(x.direction == IDMDirection.BEARISH for x in lv)
    got = {(x.price, x.formation_index) for x in lv}
    assert got == {(98.5, 8), (97.0, 13), (98.0, 18)}


def test_idm_is_the_lowest_point_of_the_pullback_series():
    # candle 1 @11 (h108, l106.5): bar 12 takes the low, bar 15 takes the high
    # -> IDM is the lowest low of bars 12..15, i.e. 103 @13 (not 106.5 @12).
    lv = _ref(_df(BULL))
    mid = next(x for x in lv if x.formation_index == 13)
    assert mid.price == 103.0
    assert mid.idm_type == IDMType.IDM_LOW


def test_body_close_through_is_broken_not_swept():
    lv = _ref(_df(BULL))
    mid = next(x for x in lv if x.formation_index == 13)
    assert mid.swept is False
    assert mid.broken is True
    assert mid.broken_index == 18


def test_candle_1_need_not_be_a_swing_point():
    # The 103.0 @13 IDM comes from candle 1 @10, which is NOT a fractal pivot.
    df = _df(BULL)
    lv = _ref(df)
    mid = next(x for x in lv if x.formation_index == 13)
    assert mid.confirm_index == 15         # bar that confirms the pullback
    pivots = {p.index for p in find_pivots(df["high"].values,
                                           df["low"].values, 2)}
    assert 10 not in pivots


def test_continuation_is_required():
    # candle 1 @11 has its low taken, but its high (108) is never taken -> no IDM
    rows = BULL[:11] + [
        (107.0, 108.0, 106.5, 107.5),   # 11 candle 1
        (107.5, 107.6, 105.0, 105.5),   # 12 takes 106.5
        (105.5, 107.5, 105.0, 107.0),   # 13 high 107.5 < 108
        (107.0, 107.2, 106.0, 106.5),   # 14
    ]
    lv = _ref(_df(rows))
    assert all(11 not in x.forming_candle_indices for x in lv)
    # only the earlier, fully-formed pullbacks survive
    assert {(x.price, x.formation_index) for x in lv} == {(94.0, 2), (101.5, 8)}


def test_inside_bar_cannot_be_candle_1():
    # Candle 11 is fully inside candle 10. Its low is later taken and its high
    # is later exceeded, but it is not a valid reference range for an IDM.
    rows = BULL[:11] + [
        (107.0, 107.4, 104.5, 106.0),  # 11 inside bar: h<107.5, l>103.9
        (106.0, 107.0, 103.0, 103.5),  # takes its low
        (103.5, 108.5, 103.0, 108.0),  # takes its high, bullish continuation
        (108.0, 109.5, 107.5, 109.0),
    ]
    lv = _ref(_df(rows))
    assert all(11 not in x.forming_candle_indices for x in lv)


def test_reference_detector_identifies_inside_bar_range():
    # Candle 11 is strictly inside candle 10; equal boundaries also count as
    # inside because neither side of candle 1's range is independently valid.
    assert RefCandleIDMDetector._is_inside_bar(107.4, 104.5, 107.5, 103.9)
    assert RefCandleIDMDetector._is_inside_bar(107.5, 103.9, 107.5, 103.9)
    assert not RefCandleIDMDetector._is_inside_bar(107.6, 104.5, 107.5, 103.9)


def test_one_candle_can_wick_through_both_candle_1_edges():
    # Wick mitigation of both sides of the reference range by one candle is
    # valid when that candle also confirms the structure leg.
    rows = BULL[:11] + [
        (107.0, 108.0, 106.5, 107.5),  # 11 reference candle
        (107.5, 109.0, 105.0, 108.5),  # takes both edges at once
        (108.5, 109.5, 108.0, 109.0),
    ]
    lv = _ref(_df(rows))
    assert any(11 in x.forming_candle_indices and x.confirm_index == 12
               for x in lv)


def test_bearish_outside_bar_does_not_complete_pullback_in_one_bar():
    """Part 1 AMBIGUOUS-01 default: a bearish (OHLC) outside bar taking both
    reference edges on the same bar breaks the high first (trend extends)
    and only *starts* the pullback. It must not freeze the IDM at that
    bar's low (the H4 3754.349 case); the next reference window forms the
    IDM at the deeper pullback low instead.
    """
    rows = BULL[:11] + [
        (107.0, 108.0, 106.5, 107.5),   # 11 reference candle
        (107.5, 109.0, 105.0, 107.0),   # 12 bearish outside: takes both edges
        (107.0, 108.0, 104.0, 107.5),   # 13 takes bar-12 low -> pullback
        (107.5, 110.0, 106.0, 109.5),   # 14 takes bar-12 high -> completes
    ]
    lv = _ref(_df(rows))
    assert all(x.formation_index != 12 for x in lv)
    hit = next(x for x in lv if x.formation_index == 13)
    assert hit.idm_type == IDMType.IDM_LOW
    assert hit.price == 104.0
    assert 12 in hit.forming_candle_indices


def test_h4_reference_must_extend_the_active_structure_leg(monkeypatch):
    import indicators.idm_detector as idm_module

    def detector(rows, extra_bearish_break=None):
        df = _df(rows)
        event = BOSLevel(BOSDirection.BEARISH, 9.0, 1, 3, df.index[3])
        events = [event]
        if extra_bearish_break is not None:
            events.append(BOSLevel(
                BOSDirection.BEARISH, 8.5, 2, extra_bearish_break,
                df.index[extra_bearish_break],
            ))

        class EventStub:
            def __init__(self, *_args, **_kwargs):
                pass

            def detect_all(self):
                return events

        monkeypatch.setattr(idm_module, "BOSDetector", EventStub)
        return RefCandleIDMDetector(
            df, bos_swing_length=2, bos_internal_length=2,
            swing_tol_atr=0.0, leg_extreme_only=True,
        ).detect_all()

    # The reference range is a pullback high, not a new low of the bearish
    # leg, even though later bars cross both edges of its range.
    non_extreme = [
        (10, 12, 8, 11), (11, 13, 9, 12), (12, 14, 10, 13),
        (13, 14, 7, 8), (10, 12, 8, 10), (10, 13, 9, 12),
        (12, 12.5, 7.5, 8),
    ]
    assert all(4 not in level.forming_candle_indices
               for level in detector(non_extreme))

    # A lower-low reference in that bearish leg is eligible and the later wick
    # sweep pair forms its IDM.
    leg_extreme = [
        (10, 12, 8, 11), (11, 13, 9, 12), (12, 14, 10, 13),
        (13, 14, 9, 10), (10, 12, 8, 10), (10, 13, 9, 12),
        (12, 12.5, 7.5, 8),
    ]
    assert any(4 in level.forming_candle_indices
               for level in detector(leg_extreme))

    # A newer same-direction break before the pullback is completed starts a
    # new leg and makes the earlier reference candle stale.
    stale_reference = detector(leg_extreme, extra_bearish_break=5)
    assert all(4 not in level.forming_candle_indices
               for level in stale_reference)


def test_h4_old_reference_expires_if_its_far_edge_was_taken_first(monkeypatch):
    import indicators.idm_detector as idm_module

    rows = [
        (10, 12, 8, 11), (11, 13, 9, 12), (12, 14, 10, 13),
        (13, 14, 9, 10),                 # bearish leg break @3
        (10, 12, 8, 10),                 # reference @4, new leg low
        (9, 11, 7, 8),                   # takes old reference low first
        (8, 13, 7.5, 12),                # takes both highs, not low @5
        (12, 12.5, 6, 7),                # takes latest reference low @5
    ]
    df = _df(rows)
    events = [BOSLevel(BOSDirection.BEARISH, 9, 1, 3, df.index[3])]

    class EventStub:
        def __init__(self, *_args, **_kwargs):
            pass

        def detect_all(self):
            return events

    monkeypatch.setattr(idm_module, "BOSDetector", EventStub)
    levels = RefCandleIDMDetector(
        df, bos_swing_length=2, bos_internal_length=2,
        swing_tol_atr=0.0, leg_extreme_only=True,
    ).detect_all()

    assert all(4 not in level.forming_candle_indices for level in levels)
    assert any(5 in level.forming_candle_indices and level.price == 13
               for level in levels)


def test_h4_pullback_candidate_waits_for_strict_break_of_impulse_low(monkeypatch):
    import indicators.idm_detector as idm_module

    def detect(rows):
        df = _df(rows)
        event = BOSLevel(BOSDirection.BEARISH, 9, 1, 3, df.index[3])

        class EventStub:
            def __init__(self, *_args, **_kwargs):
                pass

            def detect_all(self):
                return [event]

        monkeypatch.setattr(idm_module, "BOSDetector", EventStub)
        return RefCandleIDMDetector(
            df, bos_swing_length=2, bos_internal_length=2,
            swing_tol_atr=0.0, leg_extreme_only=True,
        ).detect_all()

    prefix = [
        (10, 12, 9.5, 11), (11, 13, 9.2, 12), (12, 14, 9.1, 13),
        (13, 14, 9.0, 10),  # bearish BOS
        (10, 12, 8.0, 9),   # new impulse low; active reference candle
        (9, 13, 8.5, 12),   # takes ref.high; candidate only
        (12, 13.2, 8.0, 9), # equals impulse low, not a strict confirmation
    ]
    assert all(4 not in level.forming_candle_indices for level in detect(prefix))

    confirmed = detect(prefix + [(9, 12.5, 7.9, 8)])
    assert any(4 in level.forming_candle_indices and level.price == 13.2
               for level in confirmed)


def test_no_structure_break_means_no_idm():
    rows = [
        (100, 101, 99.5, 100.5), (100.5, 101.5, 100, 101),
        (101, 102, 100.8, 101.5), (101.5, 102.5, 101.2, 102),
        (102, 103, 101.8, 102.5), (102.5, 103.5, 102.2, 103),
    ]
    assert BOSDetector(_df(rows), swing_length=2, internal_length=2,
                       swing_tol_atr=0.0).detect_all() == []
    assert _ref(_df(rows)) == []


def test_short_frame_returns_empty():
    assert _ref(_df([(1, 2, 0.5, 1)])) == []


def test_idm_detector_merges_all_three_families():
    df = _df(BULL)
    out = IDMDetector(df, **_KW).detect_all()
    assert {x.rule for x in out} == {"bos", "two_candle", "ref_candle"}
    keys = [(x.idm_type, x.formation_index) for x in out]
    assert len(keys) == len(set(keys))          # no duplicated pullback

    # turning the family off drops its levels
    off = IDMDetector(df, ref_candle_rule=False, **_KW).detect_all()
    assert all(x.rule != "ref_candle" for x in off)
