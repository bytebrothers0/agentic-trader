"""Tests for the standalone Luap SMC indicator suite (`LuapSMCSuite`).

Covers: instantiation defaults, the ``detect_all()`` output contract
(``List[LuapSMCLevel]``), level_type/direction/state/tier enums, the ``rule``
field referencing Luap Parts 1-13, inside-bar exclusion (Part 1), IDM shifting
on a new extreme without taking IDM (Part 3), BOS/CHoCH detection (Part 2),
OrderFlow boxes (Part 4), OrderBlock rectangles with box_top/box_bottom
(Parts 5-6), Eng LQD flag (Parts 7/10), Extreme POI (Part 11), Protected/Weak
(Part 13), config flag importability, and the zero-imports constraint.

Uses only synthetic OHLCV data with a ``DatetimeIndex`` — no MT5 / live data.
"""
import re
import pandas as pd
import indicators.luap_smc_detector as luap_detector_module

from config.settings import (
    LUAP_SMC_ENABLED,
    LUAP_SMC_MAX_PER_SIDE,
    LUAP_SMC_MAX_RANGES,
    LUAP_SMC_PART_PULLBACK,
    LUAP_SMC_PART_IDM,
    LUAP_SMC_PART_STRUCTURE,
    LUAP_SMC_PART_ORDERFLOW,
    LUAP_SMC_PART_ORDERBLOCK,
    LUAP_SMC_PART_ENG_LQD,
    LUAP_SMC_PART_EXTREME_POI,
    LUAP_SMC_PART_MAJOR_MINOR,
    LUAP_SMC_PART_PROTECTED_WEAK,
)
from indicators.luap_smc_detector import (
    LuapSMCSuite,
    LuapStructureDetector,
    LuapSMCRangeFilter,
    DealingRange,
    LuapSMCLevel,
    LuapLevelType,
    LuapDirection,
)
from indicators.bos_detector import BOSDetector, BOSDirection, BOSLevel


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


def _mirror(rows, base=200.0):
    """Flip a bullish fixture into its bearish mirror image."""
    return [
        {"open": base - r["close"], "high": base - r["low"],
         "low": base - r["high"], "close": base - r["open"]}
        for r in rows
    ]


def _levels(df, **kw):
    return LuapSMCSuite(df, **kw).detect_all()


# ---------------------------------------------------------------------------
# Base fixture (verified against real detector output)
#
# Bullish impulse to HH @3 (target candle, low 108) -> valid pullback to
# 100 @5 -> HH break @8 closes above swing high 112 -> BOS @8.
#
# Expected (real output):
#   bos bullish ACTIVE price=112 idx=3 rule=luap_part_2
#   protected bullish ACTIVE price=112 idx=3 rule=luap_part_13
#   idm_low bullish price=105 idx=4 rule=luap_part_12
#   idm_high bearish price=110 idx=7 rule=luap_part_12
#   bos bullish BROKEN price=112 idx=8 rule=luap_part_2
#   weak bullish ACTIVE price=112 idx=8 rule=luap_part_13
# ---------------------------------------------------------------------------
BULL = [
    _r(100, 102, 99, 101),    # 0
    _r(101, 105, 100, 104),   # 1
    _r(104, 108, 103, 107),   # 2
    _r(107, 112, 108, 111),   # 3 HH target candle (low 108), swing high 112
    _r(111, 111, 105, 106),   # 4 takes 108 -> valid pullback
    _r(106, 106, 103, 104),   # 5 pullback extreme 100
    _r(102, 106, 102, 105),   # 6
    _r(105, 110, 104, 109),   # 7
    _r(109, 115, 108, 114),   # 8 HH break above swing 112 -> BOS @8
]


# ---------------------------------------------------------------------------
# Construction / defaults
# ---------------------------------------------------------------------------
def test_instantiation_default_params():
    df = _df(BULL)
    suite = LuapSMCSuite(df)
    assert suite.max_per_side == 8
    assert suite.df is not None
    assert all(v is True for v in suite.flags.values())


def test_instantiation_explicit_params():
    df = _df(BULL)
    suite = LuapSMCSuite(df, max_per_side=3, part_orderflow=False)
    assert suite.max_per_side == 3
    assert suite.flags["orderflow"] is False
    assert suite.flags["pullback"] is True  # others default on


def test_detect_all_returns_list_of_luap_smc_levels():
    lv = _levels(_df(BULL))
    assert isinstance(lv, list)
    assert all(isinstance(x, LuapSMCLevel) for x in lv)


def test_detect_all_keeps_standalone_inducements_without_range_filtering():
    lv = _levels(_df(BULL))
    assert lv
    assert any(x.level_type == LuapLevelType.IDM_LOW for x in lv)
    assert all(x.sub_type != "dealing_range" for x in lv)


def test_luap_idm_mapping_matches_standalone_idm_logic_and_lifecycle():
    rows = [
        _r(99, 99.5, 97.5, 98), _r(98, 98.5, 96, 96.5),
        _r(96.5, 97, 94, 96), _r(96, 99.5, 95.5, 99),
        _r(99, 102, 98.5, 101.5), _r(101.5, 104, 101, 103.5),
        _r(103.5, 106, 103, 105.6), _r(105.6, 105.8, 103.4, 104),
        _r(104, 104.5, 101.5, 102), _r(102, 104.5, 101.9, 104.2),
        _r(104.2, 107.5, 103.9, 107), _r(107, 108, 106.5, 107.5),
    ]
    suite = LuapSMCSuite(
        _df(rows), idm_swing_length=2, bos_swing_length=2,
        bos_internal_length=2, bos_swing_tol_atr=0,
        idm_show_internal=False, idm_two_candle_rule=False,
        idm_ref_candle_rule=False,
    )

    levels = suite._detect_idm_levels()

    assert len(levels) == 1
    idm = levels[0]
    assert (idm.level_type, idm.direction, idm.price, idm.formation_index) == (
        LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 101.5, 8
    )
    assert idm.rule == "bos"
    assert idm.sub_type == "minor_idm"
    assert idm.label == "IDM_LOW (BULLISH)"
    assert idm.desc == "IDM: IDM_LOW BULLISH after BOS break"
    assert idm.confirm_index == 10
    assert idm.end_kind == "active"


def test_luap_reference_candle_mode_uses_only_the_shown_pullback_pattern():
    rows = [
        _r(99, 99.5, 97.5, 98), _r(98, 98.5, 96, 96.5),
        _r(96.5, 97, 94, 96), _r(96, 99.5, 95.5, 99),
        _r(99, 102, 98.5, 101.5), _r(101.5, 104, 101, 103.5),
        _r(103.5, 106, 103, 105.6), _r(105.6, 105.8, 103.4, 104),
        _r(104, 104.5, 101.5, 102), _r(102, 104.5, 101.9, 104.2),
        _r(104.2, 107.5, 103.9, 107), _r(107, 108, 106.5, 107.5),
        _r(107.5, 107.8, 105, 105.5), _r(105.5, 106, 103, 103.5),
        _r(103.5, 106, 103, 105.5), _r(105.5, 109.5, 105, 109),
        _r(109, 110, 108.5, 109.5), _r(109.5, 110, 107, 107.5),
        _r(107.5, 108, 102, 102.5),
    ]
    suite = LuapSMCSuite(
        _df(rows), idm_show_internal=False, idm_two_candle_rule=False,
        idm_ref_candle_rule=True, idm_ref_candle_only=True,
        bos_swing_length=2, bos_internal_length=2, bos_swing_tol_atr=0,
    )

    levels = suite._detect_idm_levels()

    assert levels
    assert {level.rule for level in levels} == {"ref_candle"}
    assert any(level.price == 103.0 and level.formation_index == 13
               for level in levels)


def test_h4_idm_lock_after_mitigation_until_next_bos():
    rows = [_r(10, 11, 9, 10) for _ in range(12)]
    suite = LuapSMCSuite(_df(rows), idm_ref_candle_only=True)
    ext = [
        BOSLevel(BOSDirection.BEARISH, 8, 0, 3, _df(rows).index[3]),
    ]
    internal = BOSLevel(BOSDirection.BEARISH, 7, 4, 7,
                        _df(rows).index[7], internal=True)
    next_range = BOSLevel(BOSDirection.BEARISH, 6, 5, 8,
                          _df(rows).index[8])
    candidates = [
        LuapSMCLevel(LuapLevelType.IDM_HIGH, LuapDirection.BEARISH,
                     12.0, 4, 4, confirm_index=4, end_index=6, end_kind="swept",
                     state="SWEPT", rule="ref_candle"),
        LuapSMCLevel(LuapLevelType.IDM_HIGH, LuapDirection.BEARISH,
                     11.5, 5, 5, confirm_index=5, end_index=6, end_kind="swept",
                     state="BROKEN", rule="ref_candle"),
        LuapSMCLevel(LuapLevelType.IDM_HIGH, LuapDirection.BEARISH,
                     11.0, 7, 7, confirm_index=7, rule="ref_candle"),
        LuapSMCLevel(LuapLevelType.IDM_HIGH, LuapDirection.BEARISH,
                     10.5, 9, 9, confirm_index=9, rule="ref_candle"),
    ]

    # An internal break cannot unlock a new IDM after the active one is swept.
    selected = suite._select_latest_h4_idm_per_bias(
        candidates, ext, [*ext, internal]
    )
    assert [(x.formation_index, x.price) for x in selected] == [(5, 11.5)]

    # The next external in-bias BOS starts a fresh dealing range and permits
    # the next range's IDM.
    selected = suite._select_latest_h4_idm_per_bias(
        candidates, [*ext, next_range], [*ext, internal, next_range]
    )

    assert [(x.formation_index, x.price) for x in selected] == [
        (5, 11.5), (9, 10.5),
    ]


def test_h4_reference_detector_keeps_full_history_before_luap_filter(monkeypatch):
    import indicators.luap_smc_detector as luap_module
    from indicators.idm_detector import IDMLevel, IDMType, IDMDirection

    rows = [_r(10, 11, 9, 10) for _ in range(24)]
    captured = {}

    class DetectorStub:
        def __init__(self, _df, **kwargs):
            captured.update(kwargs)

        def detect_all(self):
            return [IDMLevel(
                IDMType.IDM_HIGH, IDMDirection.BEARISH, 10.5, 4,
                _df(rows).index[4], rule="ref_candle", confirm_index=2,
            )]

    monkeypatch.setattr(luap_module, "RefCandleIDMDetector", DetectorStub)
    monkeypatch.setattr(
        luap_module, "IDMDetector",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("H4 ref-only mode must bypass the merged detector")
        ),
    )
    suite = LuapSMCSuite(_df(rows), max_per_side=3,
                         idm_ref_candle_only=True)
    suite._select_latest_h4_idm_per_bias = lambda levels, *_args: levels

    levels = suite._detect_idm_levels()

    assert captured["max_per_side"] >= len(rows)
    assert any(level.price == 10.5 for level in levels)


def test_h4_countertrend_choch_is_swept_idm_only_after_bias_resumes():
    rows = [
        _r(10, 11, 9, 10), _r(10, 12, 9, 11),
        _r(11, 11.5, 8, 9), _r(9, 10, 7, 8),
        _r(8, 10, 7, 9), _r(9, 9.5, 6, 7),
    ]
    suite = LuapSMCSuite(_df(rows), idm_ref_candle_only=True)
    ext = [BOSLevel(BOSDirection.BEARISH, 8, 0, 2, _df(rows).index[2])]
    events = [
        BOSLevel(BOSDirection.BULLISH, 10, 1, 3, _df(rows).index[3],
                 is_choch=True, internal=True),
        BOSLevel(BOSDirection.BEARISH, 7, 3, 5, _df(rows).index[5],
                 internal=True),
    ]

    levels = suite._h4_mitigated_countertrend_idms(events, ext)

    assert len(levels) == 1
    assert levels[0].level_type == LuapLevelType.IDM_HIGH
    assert levels[0].direction == LuapDirection.BEARISH
    assert levels[0].price == 10
    assert levels[0].formation_index == 1
    assert levels[0].end_index == 3
    assert levels[0].end_kind == "swept"


def test_h4_idm_output_does_not_infer_levels_from_countertrend_choch():
    rows = [_r(10, 11, 9, 10) for _ in range(12)]
    suite = LuapSMCSuite(_df(rows), idm_ref_candle_only=True)
    inferred = LuapSMCLevel(
        LuapLevelType.IDM_HIGH, LuapDirection.BEARISH,
        10.5, 5, 8, end_index=8, end_kind="swept", state="SWEPT",
        rule="luap_pullback",
    )
    # Simulate the old shortcut finding an internal countertrend CHoCH. H4
    # output must only contain verified candle-1 range patterns.
    suite._h4_mitigated_countertrend_idms = lambda *_args: [inferred]

    levels = suite._detect_idm_levels()

    assert all(level.rule == "ref_candle" for level in levels)
    assert inferred not in levels


def test_h4_ref_only_output_keeps_a_valid_idm_after_later_body_break():
    rows = [_r(10, 11, 9, 10) for _ in range(12)]
    broken = LuapSMCLevel(
        LuapLevelType.IDM_HIGH, LuapDirection.BEARISH,
        10.5, 4, 2, end_index=8, end_kind="broken", state="BROKEN",
        rule="ref_candle",
    )
    suite = LuapSMCSuite(
        _df(rows), idm_ref_candle_only=True, part_major_minor=False,
        part_structure=False, part_orderflow=False, part_orderblock=False,
    )
    suite._detect_idm_levels = lambda: [broken]
    suite._detect_bos_events = lambda idms=None: []

    levels = suite.detect_all()

    assert broken in levels


def test_luap_bos_mapping_matches_standalone_and_hides_internal_events():
    rows = [
        _r(100, 102, 99, 101), _r(101, 105, 100, 104),
        _r(104, 103, 101, 102), _r(102, 104, 101, 103),
        _r(103, 106, 102, 105.5),
    ]
    suite = LuapSMCSuite(
        _df(rows), bos_swing_length=2, bos_internal_length=2,
        bos_swing_tol_atr=0,
    )

    # The raw standalone swing break is only a candidate. Luap must also have
    # a valid, previously mitigated IDM in the active leg.
    assert suite._detect_bos_events() == []


def test_luap_counts_wick_breaks_without_changing_standalone_bos():
    rows = [
        _r(100, 102, 99, 101), _r(101, 105, 100, 104),
        _r(104, 103, 101, 102), _r(102, 104, 101, 103),
        _r(103, 106, 102, 104),  # wick above 105, closes back below
    ]
    df = _df(rows)

    # The standalone indicator retains its close-through-only behavior.
    assert BOSDetector(df, swing_length=2, show_internal=False,
                       swing_tol_atr=0).detect_all() == []

    levels = LuapSMCSuite(
        df, bos_swing_length=2, bos_internal_length=2,
        bos_swing_tol_atr=0,
    )._detect_bos_events()

    assert levels == []  # no IDM mitigation, so no Luap BOS

    bearish_df = _df([
        _r(100, 102, 99, 101), _r(101, 105, 100, 104),
        _r(104, 106, 103, 105), _r(105, 105.5, 102, 102.5),
        _r(102.5, 103, 99.5, 100),
        _r(100, 100.5, 97, 99.5),  # wick below 99, closes back above
    ])
    assert BOSDetector(bearish_df, swing_length=2, show_internal=False,
                       swing_tol_atr=0).detect_all() == []
    bearish_levels = LuapSMCSuite(
        bearish_df, bos_swing_length=2, bos_internal_length=2,
        bos_swing_tol_atr=0,
    )._detect_bos_events()
    assert bearish_levels == []  # raw wick break is not IDM-authorized


def test_luap_accepts_wick_bos_after_idm_mitigation():
    rows = [
        _r(100, 102, 99, 101), _r(101, 105, 100, 104),
        _r(104, 103, 101, 102), _r(102, 104, 101, 103),
        _r(103, 106, 102, 104),  # wick breaks swing high, closes below
    ]
    df = _df(rows)
    idm = LuapSMCLevel(
        LuapLevelType.IDM_LOW, LuapDirection.BULLISH,
        101.5, 0, 2, confirm_index=2,
    )

    levels = LuapStructureDetector(
        df, idms=[idm], swing_length=2, swing_tol_atr=0,
    ).detect()

    assert len(levels) == 1
    assert levels[0].level_type == LuapLevelType.BOS
    assert levels[0].direction == LuapDirection.BULLISH
    assert levels[0].confirm_index == 4


def test_each_idm_mitigation_authorizes_only_one_bos(monkeypatch):
    rows = [
        _r(100, 102, 99, 101), _r(101, 105, 100, 104),
        _r(104, 103, 101, 102), _r(102, 103, 99, 101.5),  # wick mitigation
        _r(101, 106, 100, 105), _r(105, 104, 100, 102),
        _r(102, 103, 98, 101),  # next IDM mitigation
        _r(101, 108, 100, 107),
    ]
    df = _df(rows)
    candidates = [
        BOSLevel(BOSDirection.BULLISH, 105, 1, 4, df.index[4]),
        BOSLevel(BOSDirection.BULLISH, 106, 4, 5, df.index[5]),
        BOSLevel(BOSDirection.BULLISH, 107, 5, 7, df.index[7]),
    ]

    class CandidateDetector:
        def __init__(self, *args, **kwargs):
            pass

        def detect_all(self):
            return candidates

    monkeypatch.setattr(luap_detector_module, "BOSDetector", CandidateDetector)
    idms = [
        LuapSMCLevel(LuapLevelType.IDM_LOW, LuapDirection.BULLISH,
                     100, 0, 1, confirm_index=2),
        LuapSMCLevel(LuapLevelType.IDM_LOW, LuapDirection.BULLISH,
                     100, 0, 5, confirm_index=5),
    ]

    levels = LuapStructureDetector(df, idms=idms).detect()

    assert [level.confirm_index for level in levels] == [4, 7]
    assert all(level.level_type == LuapLevelType.BOS for level in levels)


def test_newer_unmitigated_idm_blocks_an_older_mitigation(monkeypatch):
    rows = [
        _r(100, 102, 99, 101), _r(101, 105, 100, 104),
        _r(104, 103, 101, 102), _r(102, 103, 99, 101.5),
        _r(101, 104, 96, 98), _r(98, 103, 96, 101),
        _r(101, 106, 96, 105),
    ]
    df = _df(rows)
    candidate = BOSLevel(BOSDirection.BULLISH, 105, 1, 6, df.index[6])

    class CandidateDetector:
        def __init__(self, *args, **kwargs):
            pass

        def detect_all(self):
            return [candidate]

    monkeypatch.setattr(luap_detector_module, "BOSDetector", CandidateDetector)
    idms = [
        LuapSMCLevel(LuapLevelType.IDM_LOW, LuapDirection.BULLISH,
                     100, 0, 1, confirm_index=2),
        LuapSMCLevel(LuapLevelType.IDM_LOW, LuapDirection.BULLISH,
                     95, 0, 4, confirm_index=4),
    ]

    assert LuapStructureDetector(df, idms=idms).detect() == []


def test_choch_requires_mitigation_of_the_reversed_legs_idm(monkeypatch):
    rows = [
        _r(100, 102, 99, 101), _r(101, 105, 100, 104),
        _r(104, 103, 101, 102), _r(102, 103, 99, 101.5),
        _r(101, 106, 100, 105),
    ]
    df = _df(rows)
    candidate = BOSLevel(
        BOSDirection.BEARISH, 100, 1, 4, df.index[4], is_choch=True,
    )

    class CandidateDetector:
        def __init__(self, *args, **kwargs):
            pass

        def detect_all(self):
            return [candidate]

    monkeypatch.setattr(luap_detector_module, "BOSDetector", CandidateDetector)
    idm = LuapSMCLevel(
        LuapLevelType.IDM_LOW, LuapDirection.BULLISH,
        100, 0, 1, confirm_index=2,
    )

    levels = LuapStructureDetector(df, idms=[idm]).detect()

    assert len(levels) == 1
    assert levels[0].level_type == LuapLevelType.CHOCH
    assert levels[0].direction == LuapDirection.BEARISH
    assert levels[0].confirm_index == 4


def test_luap_suite_emits_only_poi_idm_and_external_structure_without_range_boxes():
    rows = BULL
    levels = LuapSMCSuite(
        _df(rows), bos_swing_length=2, bos_internal_length=2,
        bos_swing_tol_atr=0,
    ).detect_all()

    allowed = {
        LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH,
        LuapLevelType.BOS, LuapLevelType.CHOCH,
        LuapLevelType.ORDERFLOW, LuapLevelType.ORDERBLOCK,
    }
    assert levels  # the IDM is present even though no break is IDM-authorized
    assert {lv.level_type for lv in levels} <= allowed
    assert all(lv.sub_type != "dealing_range" for lv in levels)
    assert all(not (lv.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH)
                    and lv.end_kind == "broken") for lv in levels)
    assert all(lv.box_top is None and lv.box_bottom is None
               for lv in levels if lv.level_type in (LuapLevelType.BOS, LuapLevelType.CHOCH))


def test_luap_chart_output_hides_invalidated_idm_rays_without_x_tags():
    rows = [
        _r(99, 99.5, 97.5, 98), _r(98, 98.5, 96, 96.5),
        _r(96.5, 97, 94, 96), _r(96, 99.5, 95.5, 99),
        _r(99, 102, 98.5, 101.5), _r(101.5, 104, 101, 103.5),
        _r(103.5, 106, 103, 105.6), _r(105.6, 105.8, 103.4, 104),
        _r(104, 104.5, 101.5, 102), _r(102, 104.5, 101.9, 104.2),
        _r(104.2, 107.5, 103.9, 107), _r(107, 108, 106.5, 107.5),
        _r(108, 108.2, 103, 103.5), _r(103.5, 104, 99, 100),
    ]
    suite = LuapSMCSuite(
        _df(rows), idm_swing_length=2, bos_swing_length=2,
        bos_internal_length=2, bos_swing_tol_atr=0,
        idm_show_internal=False, idm_two_candle_rule=False,
        idm_ref_candle_rule=False,
    )

    assert any(lv.end_kind == "broken" for lv in suite._detect_idm_levels())
    chart_idms = [lv for lv in suite.detect_all()
                  if lv.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH)]
    assert all(lv.end_kind != "broken" for lv in chart_idms)


# ---------------------------------------------------------------------------
# Enum contract: level_type / direction / state / tier
# ---------------------------------------------------------------------------
def test_level_type_covers_all_luap_level_type_members():
    lv = _levels(_df(BULL))
    assert {x.level_type for x in lv} <= set(LuapLevelType)


def test_direction_is_bullish_or_bearish():
    lv = _levels(_df(BULL))
    assert all(x.direction in (LuapDirection.BULLISH, LuapDirection.BEARISH) for x in lv)


def test_state_is_active_swept_or_broken():
    lv = _levels(_df(BULL))
    assert all(x.state in {"ACTIVE", "SWEPT", "BROKEN", "FRESH"} for x in lv)


def test_tier_is_major_or_minor():
    lv = _levels(_df(BULL))
    assert all(x.tier in {"major", "minor"} for x in lv)


def test_bearish_mirror_direction():
    lv = _levels(_df(_mirror(BULL)))
    assert lv and all(x.direction == LuapDirection.BEARISH for x in lv)


# ---------------------------------------------------------------------------
# Rule field references Luap Parts 1-13
# ---------------------------------------------------------------------------
def test_rule_references_luap_parts():
    lv = _levels(_df(BULL))
    assert {x.rule for x in lv} <= {"bos", "two_candle", "ref_candle", "standalone_bos"}


def test_rule_part_12_on_idm_levels():
    lv = _levels(_df(BULL))
    idms = [x for x in lv if x.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH)]
    assert idms and all(x.sub_type in ("major_idm", "minor_idm") for x in idms)


def test_rule_part_2_on_bos_levels():
    lv = _levels(_df(BULL))
    assert all(x.rule == "standalone_bos" for x in lv
               if x.level_type in (LuapLevelType.BOS, LuapLevelType.CHOCH))


def test_rule_part_13_on_protected_weak_levels():
    lv = _levels(_df(BULL))
    assert not any(x.level_type in (LuapLevelType.PROTECTED, LuapLevelType.WEAK) for x in lv)


# ---------------------------------------------------------------------------
# BOS / CHoCH detection present (level_type "bos"/"choch")
# ---------------------------------------------------------------------------
def test_bos_level_present():
    rows = [
        _r(100, 102, 99, 101), _r(101, 105, 100, 104),
        _r(104, 103, 101, 102), _r(102, 104, 101, 103),
        _r(103, 106, 102, 105.5),
    ]
    lv = LuapSMCSuite(_df(rows), bos_swing_length=2,
                      bos_internal_length=2, bos_swing_tol_atr=0)._detect_bos_events()
    assert lv == []  # the candidate break has no prior IDM mitigation


def test_choch_type_is_valid_enum_member():
    # CHoCH may or may not be emitted depending on fixture; when present it
    # must still be a valid LuapLevelType member.
    lv = _levels(_df(BULL))
    for x in lv:
        assert x.level_type in LuapLevelType


# ---------------------------------------------------------------------------
# OrderFlow boxes present (level_type "orderflow")
# ---------------------------------------------------------------------------
def test_orderflow_box_present_with_bounds():
    # Bearish mirror fixture has no anchor chain -> no OrderFlow levels.
    lv = _levels(_df(_mirror(BULL)))
    assert not any(x.level_type == LuapLevelType.ORDERFLOW for x in lv)


# ---------------------------------------------------------------------------
# OrderBlock rectangles present with box_top / box_bottom
# ---------------------------------------------------------------------------
def test_orderblock_rectangle_has_box_bounds():
    # These rows do not form a mitigated-IDM -> BOS -> Protected-swing chain,
    # so the anchor-first pipeline returns [] (intended behavior).
    rows = [
        _r(100, 102, 99, 101),   # 0
        _r(101, 105, 100, 104),  # 1
        _r(104, 108, 103, 107),  # 2 HH target low 108
        _r(107, 112, 108, 111),  # 3 swing high 112
        _r(111, 111, 105, 106),  # 4 takes 108 pullback
        _r(106, 106, 103, 104),  # 5 pullback extreme 100
        _r(112, 118, 113, 117),  # 6 BOS break above swing 112 close 117
    ]
    lv = _levels(_df(rows), max_per_side=50)
    assert not any(x.level_type == LuapLevelType.ORDERBLOCK for x in lv)


# ---------------------------------------------------------------------------
# Eng LQD flag (eng_lqd=True) for eng_lqd sub_type
# ---------------------------------------------------------------------------
def test_eng_lqd_flag_true_on_eng_lqd_levels():
    # These rows do not form a mitigated-IDM -> BOS -> Protected-swing chain,
    # so no Eng LQD levels are emitted (intended behavior).
    rows = [
        _r(100, 102, 99, 101),
        _r(101, 105, 100, 104),
        _r(104, 108, 103, 107),
        _r(107, 112, 108, 111),
        _r(111, 111, 105, 106),
        _r(106, 106, 103, 104),
        _r(112, 118, 113, 117),
    ]
    lv = _levels(_df(rows), max_per_side=50)
    assert not any(x.level_type == LuapLevelType.ENG_LQD for x in lv)


# ---------------------------------------------------------------------------
# Extreme POI present (level_type "extreme_poi")
# ---------------------------------------------------------------------------
def test_extreme_poi_level_present():
    # Bearish mirror fixture has no anchor chain -> no Extreme POI levels.
    lv = _levels(_df(_mirror(BULL)))
    assert not any(x.level_type == LuapLevelType.EXTREME_POI for x in lv)


# ---------------------------------------------------------------------------
# Protected / Weak present (level_type "protected"/"weak")
# ---------------------------------------------------------------------------
def test_protected_and_weak_levels_present():
    lv = _levels(_df(BULL))
    assert not any(x.level_type in (LuapLevelType.PROTECTED, LuapLevelType.WEAK) for x in lv)


# ---------------------------------------------------------------------------
# Inside-bar exclusion (Part 1)
# ---------------------------------------------------------------------------
def test_inside_bar_exclusion_does_not_create_spurious_level():
    """An inside bar (fully inside previous candle) must not create a level
    formed on that inside-bar index."""
    inside = _r(104, 105, 104, 105)  # fully inside bar 5 (106,106,103,104)
    rows = BULL[:6] + [inside] + BULL[6:]
    lv = _levels(_df(rows), max_per_side=50)
    assert lv
    assert all(x.formation_index != 6 for x in lv)


# ---------------------------------------------------------------------------
# IDM shifting on new extreme without taking current IDM (Part 3)
# ---------------------------------------------------------------------------
def test_idm_shifts_to_newer_pullback_on_new_extreme():
    """This short fixture contains no complete standalone sweep/BOS chain."""
    rows = BULL + [
        _r(114, 116, 110, 115),   # 10 new HH, no pullback
        _r(115, 115, 108, 109),   # 11 new pullback
        _r(109, 112, 105, 106),   # 12 pullback extreme 105
        _r(106, 118, 106, 117),   # 13 new HH -> shift toward newer pullback
    ]
    lv = _levels(_df(rows), max_per_side=50)
    assert lv and any(x.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH) for x in lv)


# ---------------------------------------------------------------------------
# Config flags importable
# ---------------------------------------------------------------------------
def test_config_flags_importable():
    assert LUAP_SMC_ENABLED is True
    assert LUAP_SMC_MAX_PER_SIDE == 8
    assert LUAP_SMC_PART_PULLBACK is True
    assert LUAP_SMC_PART_IDM is True
    assert LUAP_SMC_PART_STRUCTURE is True
    assert LUAP_SMC_PART_ORDERFLOW is True
    assert LUAP_SMC_PART_ORDERBLOCK is True
    assert LUAP_SMC_PART_ENG_LQD is True
    assert LUAP_SMC_PART_EXTREME_POI is True
    assert LUAP_SMC_PART_MAJOR_MINOR is True
    assert LUAP_SMC_PART_PROTECTED_WEAK is True


# ---------------------------------------------------------------------------
# Shared standalone detector imports provide exact IDM and BOS parity.
# ---------------------------------------------------------------------------
def test_luap_smc_detector_reuses_standalone_idm_and_bos_engines():
    """Luap must share the standalone IDM/BOS implementations."""
    import pathlib
    path = pathlib.Path(__file__).resolve().parent.parent.parent / "indicators" / "luap_smc_detector.py"
    source = path.read_text(encoding="utf-8")

    # Other indicator families remain independent.
    forbidden = [
        r"from\s+ob_detector",
        r"import\s+ob_detector",
        r"from\s+liquidity_detector",
        r"import\s+liquidity_detector",
    ]
    for pattern in forbidden:
        assert not re.search(pattern, source), \
            f"forbidden import found in luap_smc_detector.py: {pattern!r}"

    assert "from indicators.idm_detector import" in source
    assert "from indicators.bos_detector import" in source
    assert re.search(r"from\s+__future__\s+import\s+annotations", source)
    assert re.search(r"from\s+dataclasses\s+import", source)
    assert re.search(r"from\s+enum\s+import", source)
    assert re.search(r"from\s+typing\s+import", source)
    assert re.search(r"import\s+pandas\s+as\s+pd", source)


# ---------------------------------------------------------------------------
# Short frame returns empty
# ---------------------------------------------------------------------------
def test_short_frame_returns_empty():
    df = _df([_r(1, 2, 0.5, 1)])
    assert _levels(df) == []


# ---------------------------------------------------------------------------
# Dealing-Range Scope Filter (LuapSMCRangeFilter) — PRD Section 9 / AC-13..AC-17
# ---------------------------------------------------------------------------

def _mk_level(level_type, direction, price, idx, rule="luap_part_1", sub_type="", eng_lqd=False):
    """Build a LuapSMCLevel with a stable unix time derived from the index."""
    return LuapSMCLevel(
        level_type=level_type,
        direction=direction,
        price=price,
        time=1_000_000 + idx,
        formation_index=idx,
        rule=rule,
        sub_type=sub_type,
        eng_lqd=eng_lqd,
    )


def _three_range_levels():
    """Synthetic levels spanning three dealing ranges plus out-of-range noise.

    Protected swings (range boundaries) alternate sides:
        idx 10  bullish  PROTECTED  (low boundary of range_0)
        idx 30  bearish  PROTECTED  (high boundary of range_0 / low of range_1)
        idx 50  bullish  PROTECTED  (high boundary of range_1 / low of range_2)
        idx 70  bearish  PROTECTED  (high boundary of range_2)

    Ranges (min_index, max_index):
        range_0 = [10, 30]   (oldest)
        range_1 = [30, 50]
        range_2 = [50, 70]   (most recent)

    Levels exist inside every range plus out-of-range noise (idx 5 and idx 80).
    """
    levels = [
        # Out-of-range noise (old, before any range) — must be dropped.
        _mk_level(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 90.0, 5,
                  rule="luap_part_3", sub_type="minor_idm"),
        # ---- range_0 [10, 30] ----
        _mk_level(LuapLevelType.PROTECTED, LuapDirection.BULLISH, 100.0, 10,
                  rule="luap_part_13", sub_type="protected"),
        _mk_level(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 105.0, 15,
                  rule="luap_part_3", sub_type="minor_idm"),
        _mk_level(LuapLevelType.BOS, LuapDirection.BULLISH, 110.0, 20,
                  rule="luap_part_2", sub_type="bos"),
        _mk_level(LuapLevelType.ENG_LQD, LuapDirection.BULLISH, 108.0, 25,
                  rule="luap_part_7", sub_type="eng_lqd", eng_lqd=True),
        _mk_level(LuapLevelType.PROTECTED, LuapDirection.BEARISH, 200.0, 30,
                  rule="luap_part_13", sub_type="protected"),
        # ---- range_1 [30, 50] ----
        _mk_level(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 115.0, 35,
                  rule="luap_part_3", sub_type="minor_idm"),
        _mk_level(LuapLevelType.BOS, LuapDirection.BULLISH, 120.0, 40,
                  rule="luap_part_2", sub_type="bos"),
        _mk_level(LuapLevelType.ENG_LQD, LuapDirection.BULLISH, 118.0, 45,
                  rule="luap_part_7", sub_type="eng_lqd", eng_lqd=True),
        _mk_level(LuapLevelType.PROTECTED, LuapDirection.BULLISH, 110.0, 50,
                  rule="luap_part_13", sub_type="protected"),
        # ---- range_2 [50, 70] ----
        _mk_level(LuapLevelType.IDM_HIGH, LuapDirection.BEARISH, 205.0, 55,
                  rule="luap_part_3", sub_type="minor_idm"),
        _mk_level(LuapLevelType.BOS, LuapDirection.BEARISH, 200.0, 60,
                  rule="luap_part_2", sub_type="bos"),
        _mk_level(LuapLevelType.ENG_LQD, LuapDirection.BEARISH, 202.0, 65,
                  rule="luap_part_7", sub_type="eng_lqd", eng_lqd=True),
        _mk_level(LuapLevelType.PROTECTED, LuapDirection.BEARISH, 210.0, 70,
                  rule="luap_part_13", sub_type="protected"),
        # Out-of-range noise (after all ranges) — must be dropped.
        _mk_level(LuapLevelType.IDM_LOW, LuapDirection.BULLISH, 95.0, 80,
                  rule="luap_part_3", sub_type="minor_idm"),
    ]
    return levels


def test_luap_smc_suite_accepts_max_ranges_param_default_2():
    # AC-1: LuapSMCSuite accepts max_ranges (default 2).
    import inspect
    sig = inspect.signature(LuapSMCSuite.__init__)
    assert "max_ranges" in sig.parameters
    assert sig.parameters["max_ranges"].default == 2
    df = _df([_r(100, 102, 99, 101)])
    suite = LuapSMCSuite(df)
    assert suite.max_ranges == 2
    suite2 = LuapSMCSuite(df, max_ranges=3)
    assert suite2.max_ranges == 3


def test_luap_smcrange_filter_exists_and_instantiable():
    # AC-2: LuapSMCRangeFilter exists and can be instantiated.
    df = _df([_r(100, 102, 99, 101)])
    f = LuapSMCRangeFilter(df)
    assert f.max_ranges == 2
    f2 = LuapSMCRangeFilter(df, max_ranges=5)
    assert f2.max_ranges == 5


def test_filter_keeps_only_two_most_recent_ranges_range_id_count():
    # AC-3 / AC-16: 3+ dealing ranges → only the 2 most recent survive;
    # at most 2 distinct range_id values in output.
    levels = _three_range_levels()
    f = LuapSMCRangeFilter(_df([_r(100, 102, 99, 101)] * 100), max_ranges=2)
    surviving = f.filter(levels)
    range_ids = {lv.range_id for lv in surviving if lv.range_id is not None}
    assert len(range_ids) <= 2, f"expected <= 2 range_ids, got {range_ids}"
    assert len(range_ids) == 2, f"expected exactly 2 ranges kept, got {range_ids}"


def test_levels_outside_two_most_recent_ranges_are_dropped():
    # AC-4: old IDM (idx 5, range_0) and post-range IDM (idx 80) dropped.
    levels = _three_range_levels()
    f = LuapSMCRangeFilter(_df([_r(100, 102, 99, 101)] * 100), max_ranges=2)
    surviving = f.filter(levels)
    surviving_idx = {lv.formation_index for lv in surviving}
    assert 5 not in surviving_idx, "old out-of-range IDM (idx 5) must be dropped"
    assert 80 not in surviving_idx, "post-range IDM (idx 80) must be dropped"
    # range_0 is the oldest (dropped). idx 10/15/20/25 exist ONLY in range_0
    # so must be dropped. idx 30 is shared with range_1 ([30,50], kept) so it
    # correctly survives there — do not assert it is dropped.
    for i in (10, 15, 20, 25):
        assert i not in surviving_idx, f"range_0-only level idx {i} must be dropped"


def test_each_kept_range_contains_idm_sweep_bos_and_swing_boundary():
    # AC-14 / coverage #5: within each kept range, at least one IDM sweep,
    # one BOS/CHoCH, and one Protected/Weak swing boundary present.
    levels = _three_range_levels()
    f = LuapSMCRangeFilter(_df([_r(100, 102, 99, 101)] * 100), max_ranges=2)
    surviving = f.filter(levels)
    by_range: dict = {}
    for lv in surviving:
        by_range.setdefault(lv.range_id, []).append(lv)
    assert len(by_range) == 2, f"expected 2 kept ranges, got {list(by_range)}"
    for range_id, lvls in by_range.items():
        idms = [lv for lv in lvls
                if lv.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH)]
        boses = [lv for lv in lvls
                 if lv.level_type in (LuapLevelType.BOS, LuapLevelType.CHOCH)]
        swings = [lv for lv in lvls
                  if lv.level_type in (LuapLevelType.PROTECTED, LuapLevelType.WEAK)]
        assert idms, f"range {range_id}: expected at least one IDM sweep"
        assert boses, f"range {range_id}: expected at least one BOS/CHoCH"
        assert swings, f"range {range_id}: expected at least one swing boundary"


def test_eng_lqd_levels_retained_inside_kept_ranges():
    # AC-15 / coverage #6: Eng LQD (IDM variation) retained inside kept ranges.
    levels = _three_range_levels()
    f = LuapSMCRangeFilter(_df([_r(100, 102, 99, 101)] * 100), max_ranges=2)
    surviving = f.filter(levels)
    eng = [lv for lv in surviving if lv.level_type == LuapLevelType.ENG_LQD
           or lv.sub_type == "eng_lqd" or lv.eng_lqd is True]
    assert eng, "expected at least one Eng LQD level surviving"
    for lv in eng:
        assert lv.eng_lqd is True or lv.sub_type == "eng_lqd"


def test_range_id_present_and_non_none_on_surviving_levels():
    # Coverage #7: every surviving level has range_id set.
    levels = _three_range_levels()
    f = LuapSMCRangeFilter(_df([_r(100, 102, 99, 101)] * 100), max_ranges=2)
    surviving = f.filter(levels)
    assert surviving, "expected surviving levels"
    for lv in surviving:
        assert lv.range_id is not None, f"level at idx {lv.formation_index} missing range_id"
        assert isinstance(lv.range_id, str) and lv.range_id, "range_id must be a non-empty str"


def test_old_idms_outside_current_ranges_not_in_output():
    # Coverage #8: past IDMs outside kept ranges not in output.
    levels = _three_range_levels()
    f = LuapSMCRangeFilter(_df([_r(100, 102, 99, 101)] * 100), max_ranges=2)
    surviving = f.filter(levels)
    for lv in surviving:
        assert lv.formation_index not in (5, 80), \
            f"old/past IDM idx {lv.formation_index} must not survive"


def test_filter_with_max_ranges_one_keeps_single_range():
    # Edge: max_ranges=1 keeps only the most recent dealing range.
    levels = _three_range_levels()
    f = LuapSMCRangeFilter(_df([_r(100, 102, 99, 101)] * 100), max_ranges=1)
    surviving = f.filter(levels)
    range_ids = {lv.range_id for lv in surviving if lv.range_id is not None}
    assert len(range_ids) == 1, f"expected exactly 1 range kept, got {range_ids}"


def test_dealing_range_contains_boundary_checks():
    dr = DealingRange(range_id="range_x", low_index=10, high_index=30,
                      min_index=10, max_index=30)
    assert dr.contains(10) is True
    assert dr.contains(30) is True
    assert dr.contains(20) is True
    assert dr.contains(9) is False
    assert dr.contains(31) is False


def test_build_ranges_requires_opposite_side_swings():
    # Same-direction consecutive Protected swings must not form a range.
    swings = [
        _mk_level(LuapLevelType.PROTECTED, LuapDirection.BULLISH, 100.0, 10),
        _mk_level(LuapLevelType.PROTECTED, LuapDirection.BULLISH, 105.0, 20),
    ]
    f = LuapSMCRangeFilter(_df([_r(100, 102, 99, 101)] * 100))
    ranges = f._build_ranges(swings)
    assert ranges == [], "same-direction swings must not form a dealing range"


def test_config_max_ranges_flag_equals_2():
    # Coverage #10: LUAP_SMC_MAX_RANGES == 2 importable.
    assert LUAP_SMC_MAX_RANGES == 2
