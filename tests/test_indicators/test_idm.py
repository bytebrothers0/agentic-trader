"""Tests for the BOS-anchored IDM (inducement) indicator.

Rule: after a structural break (BOS), the inducement is the most recent minor
fractal swing inside the impulse leg that sits beyond the leg origin (a
genuine higher low / lower high). No internal pullback -> no IDM. The detector
emits one IDM per break, deduped and capped per direction.

These tests pin the BOS family (``two_candle_rule=False``, ``ref_candle_rule=
False``) so the Luap families don't pollute the assertions; see
``test_luap_idm.py`` and ``test_ref_candle_idm.py``.
"""
import pandas as pd
from types import SimpleNamespace

from indicators.idm_detector import (IDMDetector, IDMLevel, IDMDirection,
                                     IDMType, _cap_per_side)
from indicators.bos_detector import BOSDirection
from indicators.swings import Pivot


def _df(rows):
    dates = pd.date_range("2024-01-01", periods=len(rows), freq="D")
    return pd.DataFrame(rows, index=dates)


def _det(df, **kw):
    # Small, deterministic sensitivity so short fixtures still produce a BOS.
    kw.setdefault("bos_swing_length", 2)
    kw.setdefault("bos_internal_length", 2)
    kw.setdefault("swing_tol_atr", 0.0)
    kw.setdefault("two_candle_rule", False)
    kw.setdefault("ref_candle_rule", False)
    return IDMDetector(df, **kw)


def _lows(df, **kw):
    return [x for x in _det(df, **kw).detect_all()
            if x.idm_type == IDMType.IDM_LOW]


def _highs(df, **kw):
    return [x for x in _det(df, **kw).detect_all()
            if x.idm_type == IDMType.IDM_HIGH]


def _mirror(rows, base=200.0):
    """Flip a bullish fixture into its bearish mirror image."""
    return [
        {"open": base - r["close"], "high": base - r["low"],
         "low": base - r["high"], "close": base - r["open"]}
        for r in rows
    ]


# Origin low @2 (94.0), swing high @6 (106.0), higher low @8 (101.5),
# close-through BOS @10 -> IDM = 101.5 @8.
BULL_ROWS = [
    {"open": 99.0, "high": 99.5, "low": 97.5, "close": 98.0},
    {"open": 98.0, "high": 98.5, "low": 96.0, "close": 96.5},
    {"open": 96.5, "high": 97.0, "low": 94.0, "close": 96.0},
    {"open": 96.0, "high": 99.5, "low": 95.5, "close": 99.0},
    {"open": 99.0, "high": 102.0, "low": 98.5, "close": 101.5},
    {"open": 101.5, "high": 104.0, "low": 101.0, "close": 103.5},
    {"open": 103.5, "high": 106.0, "low": 103.0, "close": 105.6},
    {"open": 105.6, "high": 105.8, "low": 103.4, "close": 104.0},
    {"open": 104.0, "high": 104.5, "low": 101.5, "close": 102.0},
    {"open": 102.0, "high": 104.5, "low": 101.9, "close": 104.2},
    {"open": 104.2, "high": 107.5, "low": 103.9, "close": 107.0},
    {"open": 107.0, "high": 108.0, "low": 106.5, "close": 107.5},
]


def test_bullish_idm_anchored_on_bos():
    lv = _lows(_df(BULL_ROWS))
    assert len(lv) == 1
    idm = lv[0]
    assert idm.price == 101.5
    assert idm.direction.value == "bullish"
    assert idm.formation_index == 8
    assert idm.swept is False
    assert idm.bos_break_index == 10
    assert idm.bos_kind in {"BOS", "I-BOS"}


def test_bearish_idm_is_mirror():
    hv = _highs(_df(_mirror(BULL_ROWS)))
    assert len(hv) == 1
    idm = hv[0]
    assert idm.price == 200.0 - 101.5      # 98.5
    assert idm.direction.value == "bearish"
    assert idm.formation_index == 8
    assert idm.swept is False


def test_swept_after_bos():
    rows = BULL_ROWS + [
        {"open": 108.0, "high": 108.5, "low": 107.0, "close": 108.2},
        {"open": 108.2, "high": 108.4, "low": 100.0, "close": 107.0},
    ]
    lv = _lows(_df(rows))
    assert len(lv) == 1
    assert lv[0].price == 101.5
    assert lv[0].swept is True
    assert lv[0].sweep_index == 13


def test_prebreak_swept_origin_is_kept_when_external_bos_confirms_it():
    rows = [dict(row) for row in BULL_ROWS]
    # The origin low @2 is swept by a wick before the close-through BOS @10.
    # This is an inducement -> mitigation -> breakout chain, not a post-BOS IDM.
    rows[9]["low"] = 93.5

    default_levels = _lows(_df(rows))
    assert not any(level.price == 94.0 for level in default_levels)

    levels = _lows(_df(rows), pre_break_sweep=True)
    origin_idm = next(level for level in levels if level.price == 94.0)
    assert origin_idm.formation_index == 2
    assert origin_idm.swept is True
    assert origin_idm.sweep_index == 9
    assert origin_idm.bos_break_index == 10
    assert origin_idm.rule == "bos"


def test_prebreak_origin_is_not_kept_without_a_following_bos():
    rows = [dict(row) for row in BULL_ROWS[:10]]
    rows[9]["low"] = 93.5
    levels = _lows(_df(rows), pre_break_sweep=True)
    assert not any(level.price == 94.0 for level in levels)


def test_prebreak_body_close_through_counts_as_mitigated_origin():
    rows = [dict(row) for row in BULL_ROWS]
    rows[9].update(low=93.5, close=93.0)
    levels = _lows(_df(rows), pre_break_sweep=True)
    origin_idm = next(level for level in levels if level.price == 94.0)
    assert origin_idm.formation_index == 2
    assert origin_idm.swept is True
    assert origin_idm.sweep_index == 9
    assert origin_idm.broken is False
    assert origin_idm.bos_break_index == 10


def test_prebreak_swept_origin_mirrors_for_bearish_bos():
    rows = [dict(row) for row in BULL_ROWS]
    rows[9]["low"] = 93.5
    levels = _highs(_df(_mirror(rows)), pre_break_sweep=True)
    origin_idm = next(level for level in levels if level.price == 106.0)
    assert origin_idm.formation_index == 2
    assert origin_idm.swept is True
    assert origin_idm.sweep_index == 9
    assert origin_idm.bos_break_index > origin_idm.sweep_index


def test_prebreak_uses_latest_mitigated_pullback_not_latest_pivot():
    rows = [
        {"open": 8.0, "high": 8.5, "low": 7.0, "close": 8.0}
        for _ in range(10)
    ]
    # The later, lower pivot at 3 is wicked through at 5. The earlier,
    # higher pullback at 1 is body-mitigated at 7, before the BOS at 9.
    rows[5].update(open=8.0, high=9.5, close=8.5)
    rows[7].update(open=10.2, high=10.5, close=10.3)
    detector = _det(_df(rows), pre_break_sweep=True)
    bo = SimpleNamespace(
        direction=BOSDirection.BEARISH,
        extreme_index=4,
        break_index=9,
        price=7.0,
        kind="BOS",
    )
    detector._anchor_prebreak_bearish(
        bo,
        [Pivot(index=1, price=10.0, kind="high"),
         Pivot(index=3, price=9.0, kind="high")],
        detector.df["high"].values,
        detector.df["open"].values,
        detector.df["close"].values,
    )
    assert len(detector.levels) == 1
    selected = detector.levels[0]
    assert selected.price == 10.0
    assert selected.formation_index == 1
    assert selected.swept is True
    assert selected.sweep_index == 7


def test_body_close_through_is_broken_not_swept():
    # Price closes *through* the IDM -> invalidated (broken), not a sweep.
    rows = BULL_ROWS + [
        {"open": 108.0, "high": 108.2, "low": 103.0, "close": 103.5},
        {"open": 103.5, "high": 104.0, "low": 99.0, "close": 100.0},
    ]
    lv = _lows(_df(rows))
    assert len(lv) == 1
    assert lv[0].swept is False
    assert lv[0].broken is True
    assert lv[0].broken_index == 13


def test_lower_low_is_not_an_inducement():
    # The pullback makes a LOWER low (below the leg origin) -> not an IDM.
    rows = [
        {"open": 99.0, "high": 99.5, "low": 97.5, "close": 98.0},
        {"open": 98.0, "high": 98.5, "low": 96.0, "close": 96.5},
        {"open": 96.5, "high": 97.0, "low": 94.0, "close": 96.0},
        {"open": 96.0, "high": 99.5, "low": 95.5, "close": 99.0},
        {"open": 99.0, "high": 102.0, "low": 98.5, "close": 101.5},
        {"open": 101.5, "high": 104.0, "low": 101.0, "close": 103.5},
        {"open": 103.5, "high": 106.0, "low": 103.0, "close": 105.6},
        {"open": 105.6, "high": 105.8, "low": 101.0, "close": 101.5},
        {"open": 101.5, "high": 101.8, "low": 92.0, "close": 93.0},
        {"open": 93.0, "high": 96.0, "low": 92.5, "close": 95.5},
        {"open": 95.5, "high": 107.5, "low": 95.0, "close": 107.0},
    ]
    assert _lows(_df(rows)) == []


def test_cap_keeps_live_and_newest_history_per_side():
    rows = BULL_ROWS + [
        {"open": 107.5, "high": 108.5, "low": 107.0, "close": 108.0},
        {"open": 108.0, "high": 110.0, "low": 107.5, "close": 109.6},
        {"open": 109.6, "high": 109.8, "low": 107.0, "close": 107.5},
        {"open": 107.5, "high": 108.0, "low": 105.5, "close": 106.0},
        {"open": 106.0, "high": 107.5, "low": 105.8, "close": 107.2},
        {"open": 107.2, "high": 111.5, "low": 107.0, "close": 111.0},
        {"open": 111.0, "high": 112.0, "low": 110.5, "close": 111.5},
        {"open": 111.5, "high": 112.5, "low": 111.0, "close": 112.0},
    ]
    # Live IDMs are never dropped: both stay even with max_per_side=1, because
    # the cap only budgets swept/broken history.
    lv = _lows(_df(rows), max_per_side=1)
    assert [x.formation_index for x in lv] == [8, 15]
    assert all(not x.swept and not x.broken for x in lv)


def test_cap_per_side_keeps_all_live_and_newest_history():
    def lvl(idx, live):
        return IDMLevel(
            idm_type=IDMType.IDM_LOW,
            direction=IDMDirection.BULLISH,
            price=100.0 + idx,
            formation_index=idx,
            candle_time=pd.Timestamp("2024-01-01"),
            swept=not live,
            sweep_index=None if live else idx + 1,
        )

    levels = [lvl(3, True), lvl(4, False), lvl(5, True), lvl(6, False),
              lvl(7, False)]
    _cap_per_side(levels, max_per_side=1)
    # both live ones survive, plus only the newest swept history
    assert [x.formation_index for x in levels] == [3, 5, 7]

    # a hard ceiling still bounds a pathological live set
    many = [lvl(i, True) for i in range(40)]
    _cap_per_side(many, max_per_side=1, max_live_per_side=3)
    assert [x.formation_index for x in many] == [37, 38, 39]


def test_short_frame_returns_empty():
    df = _df([{"open": 1, "high": 2, "low": 0.5, "close": 1}])
    assert _det(df).detect_all() == []
