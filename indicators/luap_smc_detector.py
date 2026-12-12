"""Luap SMC suite. IDM and BOS/CHoCH reuse the established standalone detector
engines so their detection logic and lifecycle match the dedicated chart layers.
Other Luap SMC parts remain implemented in this module.
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple

import pandas as pd

from indicators.bos_detector import BOSDetector, BOSDirection, BOSLevel
from indicators.idm_detector import (
    IDMDetector, IDMDirection, IDMType, RefCandleIDMDetector,
)


# ===========================================================================
# Enums
# ===========================================================================

class LuapLevelType(Enum):
    IDM_LOW = "idm_low"
    IDM_HIGH = "idm_high"
    BOS = "bos"
    CHOCH = "choch"
    ORDERFLOW = "orderflow"
    ORDERBLOCK = "orderblock"
    ENG_LQD = "eng_lqd"
    EXTREME_POI = "extreme_poi"
    PROTECTED = "protected"
    WEAK = "weak"


class LuapDirection(Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"


class LuapState(Enum):
    ACTIVE = "ACTIVE"
    SWEPT = "SWEPT"
    BROKEN = "BROKEN"


# ===========================================================================
# LuapSMCLevel dataclass
# ===========================================================================

@dataclass
class LuapSMCLevel:
    level_type: LuapLevelType
    direction: LuapDirection
    price: float
    time: int
    formation_index: int
    confirm_index: Optional[int] = None
    end_index: Optional[int] = None
    end_kind: str = "active"
    state: str = "ACTIVE"
    tier: str = "minor"
    sub_type: str = ""
    rule: str = ""
    eng_lqd: bool = False
    forming_candle_indices: List[int] = field(default_factory=list)
    box_top: Optional[float] = None
    box_bottom: Optional[float] = None
    label: str = ""
    desc: str = ""
    range_id: Optional[str] = None


# ===========================================================================
# Helpers
# ===========================================================================

def _bar_time(df: pd.DataFrame, i: int) -> int:
    """Unix time (seconds) for bar i, from the 'time' column or the index."""
    if "time" in df.columns:
        try:
            v = df["time"].iloc[i]
            return int(v)
        except (ValueError, TypeError):
            pass
    idx = df.index[i]
    try:
        return int(idx.value // 1_000_000_000)  # ns -> seconds
    except (AttributeError, ValueError):
        return int(i)


def _is_inside_bar(df: pd.DataFrame, i: int) -> bool:
    """True if candle i's entire range is inside candle i-1's range."""
    if i < 1:
        return False
    h = df["high"].values
    l = df["low"].values
    return bool(h[i] <= h[i - 1] and l[i] >= l[i - 1])


def _round3(v: float) -> float:
    return round(float(v), 3)


def _atr14(df: pd.DataFrame) -> list:
    """Wilder ATR(14) as a list — mirrors BOSDetector._compute_atr."""
    h = df["high"]
    l = df["low"]
    c = df["close"]
    prev_c = c.shift(1)
    tr = pd.concat([h - l, (h - prev_c).abs(), (l - prev_c).abs()],
                   axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / 14, min_periods=1, adjust=False).mean().tolist()


def _mitigation_search_from(idm: "LuapSMCLevel") -> int:
    """First bar index to search for an IDM's mitigation.

    Pre-break IDMs (H1 family) carry a stored mitigation strictly before
    their confirm (anchoring BOS) bar — searching from their formation finds
    it. All other IDMs are resolved from their confirm bar onwards; a breach
    between formation and confirm there is leg-internal price action (the
    pullback itself), not a mitigation.
    """
    available = (idm.confirm_index if idm.confirm_index is not None
                 else idm.formation_index)
    if (idm.end_index is not None and idm.end_kind in ("swept", "broken")
            and idm.end_index < available):
        return idm.formation_index + 1
    return available + 1


def _cap_per_side(levels: List[LuapSMCLevel], max_per_side: int) -> List[LuapSMCLevel]:
    """Keep at most max_per_side levels per direction — newest kept."""
    groups: Dict[str, List[LuapSMCLevel]] = {}
    for lv in levels:
        groups.setdefault(lv.direction.value, []).append(lv)
    result: List[LuapSMCLevel] = []
    cap = max(1, int(max_per_side))
    for group in groups.values():
        group.sort(key=lambda lv: lv.formation_index, reverse=True)
        result.extend(group[:cap])
    result.sort(key=lambda lv: lv.formation_index)
    return result


def _make_level(
    level_type: LuapLevelType,
    direction: LuapDirection,
    price: float,
    idx: int,
    df: pd.DataFrame,
    rule: str,
    sub_type: str,
    label: str,
    desc: str,
    indices: Optional[List[int]] = None,
    box_top: Optional[float] = None,
    box_bottom: Optional[float] = None,
    tier: str = "minor",
    eng_lqd: bool = False,
    confirm_index: Optional[int] = None,
    end_index: Optional[int] = None,
    end_kind: str = "active",
    state: str = "ACTIVE",
) -> LuapSMCLevel:
    return LuapSMCLevel(
        level_type=level_type,
        direction=direction,
        price=_round3(price),
        time=_bar_time(df, idx),
        formation_index=idx,
        confirm_index=confirm_index,
        end_index=end_index,
        end_kind=end_kind,
        state=state,
        tier=tier,
        sub_type=sub_type,
        rule=rule,
        eng_lqd=eng_lqd,
        forming_candle_indices=list(indices or [idx]),
        box_top=_round3(box_top) if box_top is not None else None,
        box_bottom=_round3(box_bottom) if box_bottom is not None else None,
        label=label,
        desc=desc,
    )


# ===========================================================================
# Part 1 — LuapPullbackDetector  (valid pullback identification)
# ===========================================================================

class LuapPullbackDetector:
    """Part 1: Valid Pullback Identification.

    Scans for HH (bullish) / LL (bearish) target candles. Inside bars are
    excluded. A pullback is valid when a subsequent candle's wick OR body
    breaks the target candle's opposite extreme (Low for bullish, High for
    bearish). If the target's same extreme is broken first, the target shifts.
    """

    def __init__(self, df: pd.DataFrame, ignore_inside_bars: bool = True):
        self.df = df
        self.ignore_inside_bars = bool(ignore_inside_bars)

    def detect(self) -> List[LuapSMCLevel]:
        h = self.df["high"].values
        l = self.df["low"].values
        n = len(h)
        levels: List[LuapSMCLevel] = []
        i = 1

        while i < n:
            # ----- Bullish target: new Higher High -----
            if h[i] > h[i - 1] and not (self.ignore_inside_bars and _is_inside_bar(self.df, i)):
                ti = i
                tl = l[i]
                th = h[i]
                j = i + 1
                found = False
                while j < n:
                    if self.ignore_inside_bars and _is_inside_bar(self.df, j):
                        j += 1
                        continue
                    if h[j] > th:  # new HH without pullback → target shifts
                        ti, th, tl = j, h[j], l[j]
                        j += 1
                        continue
                    if l[j] < tl:  # pullback: break of target's low
                        seg = l[ti + 1:j + 1]
                        pbi = ti + 1 + int(min(range(len(seg)), key=lambda k: seg[k]))
                        levels.append(_make_level(
                            LuapLevelType.IDM_LOW, LuapDirection.BULLISH,
                            float(seg.min()), pbi, self.df, "luap_part_1",
                            "minor_idm", "Pullback",
                            "Luap SMC: valid bullish pullback (Part 1)",
                            indices=[ti, pbi, j],
                        ))
                        found = True
                        i = j + 1
                        break
                    j += 1
                if not found:
                    i += 1
                continue

            # ----- Bearish target: new Lower Low -----
            if l[i] < l[i - 1] and not (self.ignore_inside_bars and _is_inside_bar(self.df, i)):
                ti = i
                tl = l[i]
                th = h[i]
                j = i + 1
                found = False
                while j < n:
                    if self.ignore_inside_bars and _is_inside_bar(self.df, j):
                        j += 1
                        continue
                    if l[j] < tl:  # new LL without pullback → target shifts
                        ti, th, tl = j, h[j], l[j]
                        j += 1
                        continue
                    if h[j] > th:  # pullback: break of target's high
                        seg = h[ti + 1:j + 1]
                        pbi = ti + 1 + int(max(range(len(seg)), key=lambda k: seg[k]))
                        levels.append(_make_level(
                            LuapLevelType.IDM_HIGH, LuapDirection.BEARISH,
                            float(seg.max()), pbi, self.df, "luap_part_1",
                            "minor_idm", "Pullback",
                            "Luap SMC: valid bearish pullback (Part 1)",
                            indices=[ti, pbi, j],
                        ))
                        found = True
                        i = j + 1
                        break
                    j += 1
                if not found:
                    i += 1
                continue

            i += 1

        return levels


# ===========================================================================
# Part 3 — LuapIDMDetector  (inducement + shift-on-extreme)
# ===========================================================================

class LuapIDMDetector:
    """Part 3: Inducement (IDM).

    Takes pullbacks from LuapPullbackDetector. The first valid pullback extreme
    becomes the IDM. If price creates a new extreme without taking the current
    IDM, the IDM shifts to the newer pullback ("IDM Shifting").
    """

    def __init__(
        self,
        df: pd.DataFrame,
        pullbacks: Optional[List[LuapSMCLevel]] = None,
    ):
        self.df = df
        self.pullbacks = list(pullbacks or [])

    def detect(self) -> List[LuapSMCLevel]:
        h = self.df["high"].values
        l = self.df["low"].values
        n = len(h)
        levels: List[LuapSMCLevel] = []

        if not self.pullbacks:
            return levels

        pbs = sorted(self.pullbacks, key=lambda x: x.formation_index)
        # current_idm: (price, index, direction, formation_index)
        current_idm: Optional[Tuple[float, int, LuapDirection, int]] = None

        for pb in pbs:
            pb_price = pb.price
            pb_idx = pb.formation_index
            pb_dir = pb.direction

            if current_idm is None:
                current_idm = (pb_price, pb_idx, pb_dir, pb_idx)
                levels.append(self._idm_level(pb, "luap_part_3"))
                continue

            idm_price, idm_idx, idm_dir, _ = current_idm

            # Has the current IDM been taken (swept) between idm_idx and pb_idx?
            taken = False
            for k in range(idm_idx + 1, min(pb_idx + 1, n)):
                if idm_dir == LuapDirection.BULLISH and l[k] < idm_price:
                    taken = True
                    break
                if idm_dir == LuapDirection.BEARISH and h[k] > idm_price:
                    taken = True
                    break

            if taken:
                # IDM was taken → this pullback becomes the new IDM
                current_idm = (pb_price, pb_idx, pb_dir, pb_idx)
                levels.append(self._idm_level(pb, "luap_part_3"))
                continue

            # IDM not taken: check if a new extreme was made without taking IDM
            # → IDM shifts to the newer pullback
            shifted = False
            for k in range(idm_idx + 1, min(pb_idx + 1, n)):
                if idm_dir == LuapDirection.BULLISH and h[k] > h[idm_idx]:
                    shifted = True
                    break
                if idm_dir == LuapDirection.BEARISH and l[k] < l[idm_idx]:
                    shifted = True
                    break

            if shifted:
                current_idm = (pb_price, pb_idx, pb_dir, pb_idx)
                levels.append(self._idm_level(pb, "luap_part_3"))
            # else: IDM stays, this pullback is not promoted

        return levels

    def _idm_level(self, pb: LuapSMCLevel, rule: str) -> LuapSMCLevel:
        return LuapSMCLevel(
            level_type=pb.level_type,
            direction=pb.direction,
            price=pb.price,
            time=_bar_time(self.df, pb.formation_index),
            formation_index=pb.formation_index,
            confirm_index=None,
            end_index=None,
            end_kind="active",
            state="ACTIVE",
            tier=pb.tier,
            sub_type=pb.sub_type,
            rule=rule,
            eng_lqd=False,
            forming_candle_indices=list(pb.forming_candle_indices or [pb.formation_index]),
            box_top=None,
            box_bottom=None,
            label="IDM" + (" (bullish)" if pb.direction == LuapDirection.BULLISH else " (bearish)"),
            desc=f"Luap SMC: IDM ({pb.direction.value}) {rule}",
        )


# ===========================================================================
# Part 2 — LuapStructureDetector  (BOS / CHoCH after IDM sweep)
# ===========================================================================

class LuapStructureDetector:
    """Map external swing candidates only after the active leg's IDM is taken.

    A strict wick breach counts as mitigation, including a close through the
    level. Each accepted BOS/CHoCH consumes that leg's IDM; later pivot or range
    candidates must wait for a newly formed and mitigated IDM. The standalone
    BOS detector's behavior remains unchanged.
    """

    def __init__(
        self,
        df: pd.DataFrame,
        idms: Optional[List[LuapSMCLevel]] = None,
        swing_length: int = 25,
        internal_length: int = 3,
        swing_tol_atr: float = 0.05,
        synthesize_confirmed_swings: bool = False,
    ):
        self.df = df
        self.idms = list(idms or [])
        self.swing_length = max(1, int(swing_length))
        self.internal_length = max(1, int(internal_length))
        self.swing_tol_atr = max(0.0, float(swing_tol_atr))
        self.synthesize_confirmed_swings = bool(synthesize_confirmed_swings)

    def _with_confirmed_swing_candidates(self, candidates, high, low):
        """Add breaks of IDM-confirmed swings the BOS engine never emitted.

        Mitigating an IDM confirms the leg's opposite extreme formed before
        the mitigation (lowest low for a bearish IDM, highest high for a
        bullish IDM). The standalone swing engine can lose that range extreme
        when an intervening unconfirmed break re-bases its range state —
        e.g. H4 swing-12 clears the 3869.928 low on the 336/354 bullish
        breaks, so no candidate ever breaks 3869.928 (first wick break at
        370). Synthesize that candidate (flagged ``from_range``) so the
        normal IDM-gating/range-preference logic can emit it. Skipped when
        the engine already emitted a candidate for the same swing, when the
        extreme is the IDM bar itself, or when price never breaks it.
        """
        existing_extremes = {
            c.extreme_index for c in candidates if not c.internal
        }
        existing_candidates = [c for c in candidates if not c.internal]
        atr = _atr14(self.df)
        synthesized = []
        for idm in self.idms:
            if idm.level_type not in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH):
                continue
            mitigation = None
            for k in range(_mitigation_search_from(idm), len(high)):
                if idm.direction == LuapDirection.BULLISH and low[k] < idm.price:
                    mitigation = k
                    break
                if idm.direction == LuapDirection.BEARISH and high[k] > idm.price:
                    mitigation = k
                    break
            if mitigation is None:
                continue
            if idm.direction == LuapDirection.BEARISH:
                seg = low[idm.formation_index:mitigation + 1]
                extreme_index = idm.formation_index + int(seg.argmin())
                price = float(low[extreme_index])
                break_index = next(
                    (k for k in range(mitigation + 1, len(low)) if low[k] < price),
                    None,
                )
                direction = BOSDirection.BEARISH
            else:
                seg = high[idm.formation_index:mitigation + 1]
                extreme_index = idm.formation_index + int(seg.argmax())
                price = float(high[extreme_index])
                break_index = next(
                    (k for k in range(mitigation + 1, len(high)) if high[k] > price),
                    None,
                )
                direction = BOSDirection.BULLISH
            if (break_index is None
                    or extreme_index == idm.formation_index
                    or extreme_index in existing_extremes
                    or any(
                        abs(extreme_index - c.extreme_index) <= self.swing_length
                        and abs(price - c.price) <= 0.05 * atr[c.extreme_index]
                        for c in existing_candidates
                    )):
                continue
            synth = BOSLevel(
                direction, price, extreme_index, break_index,
                self.df.index[break_index],
                is_choch=False, internal=False, from_range=True,
                forming_candle_indices=[extreme_index, break_index],
            )
            synthesized.append(synth)
            existing_candidates.append(synth)
            existing_extremes.add(extreme_index)
        if not synthesized:
            return candidates
        # Stable sort: engine candidates keep priority on a shared break bar.
        return sorted([*candidates, *synthesized], key=lambda c: c.break_index)

    def detect(self) -> List[LuapSMCLevel]:
        if len(self.df) < 2:
            return []
        candidates = BOSDetector(
            self.df,
            swing_length=self.swing_length,
            internal_length=self.internal_length,
            show_internal=False,
            swing_tol_atr=self.swing_tol_atr,
            break_on_wick=True,
        ).detect_all()
        high = self.df["high"].values
        low = self.df["low"].values
        if self.synthesize_confirmed_swings:
            candidates = self._with_confirmed_swing_candidates(
                candidates, high, low
            )
        levels: List[LuapSMCLevel] = []
        last_break_index = -1
        candidate_index = 0

        def qualifying_idm(candidate, after_break, force_expected=None):
            if candidate.internal or candidate.kind.startswith("I-"):
                return None
            event_direction = (LuapDirection.BULLISH
                               if candidate.direction == BOSDirection.BULLISH
                               else LuapDirection.BEARISH)
            # For CHoCH, the mitigated IDM belongs to the bias being reversed.
            # When the event continues the last EMITTED bias (it will emit
            # as BOS), the authorizer is in the event direction even if the
            # engine flagged it CHOCH via a gated intermediate candidate
            # (e.g. M30 BOS 3822.94: engine flipped at gated CHOCH
            # 3747@1866, but vs emitted BOS 3778 it is a BOS authorized by
            # bullish IDM 3754.95 mit@1775, not bearish 3797.94 mit@1847).
            if force_expected is not None:
                expected_idm_direction = force_expected
            elif levels and event_direction == levels[-1].direction:
                expected_idm_direction = event_direction
            elif candidate.is_choch:
                expected_idm_direction = (
                    LuapDirection.BEARISH if event_direction == LuapDirection.BULLISH
                    else LuapDirection.BULLISH
                )
            else:
                expected_idm_direction = event_direction
            break_index = candidate.break_index

            # <= break_index (not <): a pre-break IDM is anchored on this very
            # break bar (confirm == break) but mitigated strictly before it
            # (e.g. H1 IDM 3754.952, mitigated 394, authorizing BOS 3823.158
            # at 459). The mitigation guard below rejects avail == break
            # when the mitigation is on/after the break bar.
            # Eligibility is by MITIGATION segment (mitigation must fall
            # after the previous break — enforced below), not by confirm
            # bar: an IDM confirming just before the previous BOS but
            # mitigating after it belongs to this segment (e.g. H2 IDM
            # 4084.30 conf213 < BOS4146@214, mitigated@220, authorizes
            # CHOCH 4026@224).
            leg_idms = [
                idm for idm in self.idms
                if idm.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH)
                and idm.direction == expected_idm_direction
                and (idm.confirm_index if idm.confirm_index is not None
                     else idm.formation_index) <= break_index
            ]
            if not leg_idms:
                return None

            # The FIRST mitigated IDM in the segment authorizes the break
            # (sequential rule: once an IDM mitigates and confirms the
            # swing, later IDMs in the range are locked out). Collect every
            # qualifying (idm, mitigation) pair and return the earliest
            # mitigation — e.g. H4 BOS 3869 is authorized by IDM 4082.907
            # (mitigated 335, formed 28 Oct 20:00), not by the later
            # IDM 4146.864 (mitigated 353).
            ordered = sorted(leg_idms, key=lambda item: (
                item.confirm_index if item.confirm_index is not None
                else item.formation_index,
                item.formation_index,
            ))
            best = None
            for idm in ordered:
                # A candidate whose broken swing is this IDM itself is not a
                # BOS/CHoCH: breaking that level merely mitigates the IDM,
                # which confirms the leg's opposite swing. Only a break of a
                # confirmed swing (a different point) can be a structure
                # event, so this IDM must stay available for that later break
                # (e.g. H4 IDM_HIGH 4082.907 mitigated at its own level, then
                # authorizing the bearish BOS at the confirmed swing low).
                if (candidate.extreme_index == idm.formation_index
                        and abs(candidate.price - idm.price) < 1e-6):
                    continue
                available_index = (idm.confirm_index if idm.confirm_index is not None
                                   else idm.formation_index)
                mitigation_index = None
                # Search start per _mitigation_search_from: pre-break IDMs
                # (stored mitigation before confirm, e.g. H1 3754.952
                # mitigated at 394, confirm 459) are searched from formation;
                # all others from confirm, so a leg-internal breach between
                # formation and confirm does not masquerade as mitigation.
                # Same-bar mitigation still counts for a distinct broken
                # swing when the IDM was already available before the break
                # bar (self-level candidates are excluded above); an IDM
                # confirmed on the break bar itself must have been mitigated
                # strictly before it. The broken swing must also have been
                # formed at/before the mitigation — mitigation confirms a
                # swing that already exists.
                for k in range(_mitigation_search_from(idm), break_index + 1):
                    if idm.direction == LuapDirection.BULLISH and low[k] < idm.price:
                        mitigation_index = k
                        break
                    if idm.direction == LuapDirection.BEARISH and high[k] > idm.price:
                        mitigation_index = k
                        break
                if (mitigation_index is not None
                        and mitigation_index > after_break
                        and candidate.extreme_index <= mitigation_index
                        and not (available_index == break_index
                                 and mitigation_index == break_index)):
                    if (best is None
                            or mitigation_index < best[1]
                            or (mitigation_index == best[1]
                                and idm.formation_index < best[0].formation_index)):
                        best = (idm, mitigation_index, event_direction,
                                expected_idm_direction)
            return best

        # A plain pivot can break before the confirmed range extreme, producing
        # two BOS candidates for one leg. If the same IDM mitigation confirms a
        # later range-extreme candidate, use that candidate as the structure
        # level and suppress the interim pivot. This preserves the swing that
        # was established before IDM mitigation (for example, the Oct 7 H4 low).
        while candidate_index < len(candidates):
            candidate = candidates[candidate_index]
            # A synthesized/range swing must be confirmed (swing_length
            # bars after its extreme) before its break can print — a
            # break inside the confirmation window is not a BOS/CHOCH
            # (e.g. H2 BOS 3801.49: extreme@461, break@473 < 461+24).
            if (candidate.from_range
                    and len(self.df) > 2 * self.swing_length
                    and candidate.break_index
                    < candidate.extreme_index + self.swing_length):
                candidate_index += 1
                continue
            qualified = qualifying_idm(candidate, last_break_index)
            if qualified is None:
                candidate_index += 1
                continue
            idm, mitigation_index, event_direction, expected_idm_direction = qualified
            selected_candidate = candidate
            selected_index = candidate_index

            # Range preference scan (any candidate): a later break of a
            # deeper swing under the SAME authorizer mitigation is the
            # segment breakout; the first interim pivot is skipped.
            for future_index in range(candidate_index + 1, len(candidates)):
                future = candidates[future_index]
                future_qualified = qualifying_idm(future, last_break_index)
                # Twins share the candidate's authorizer expectation: the
                # engine flips its own bias on the first twin's break, so
                # the deeper twin's is_choch flag (and thus its expected
                # IDM direction) cannot be trusted. Forced-expected
                # qualifying is used only to accept an immediate twin
                # swap below, never for scan ordering.
                _forced_twin = False
                if future_qualified is None:
                    future_qualified = qualifying_idm(
                        future, last_break_index, expected_idm_direction,
                    )
                    _forced_twin = future_qualified is not None
                if future_qualified is None:
                    continue
                future_idm, future_mitigation, future_direction, _ = future_qualified
                # Engine is_choch flags differ between twin candidates
                # (the engine flips bias on the first break), but CHOCH
                # is recomputed against emitted bias at emit time, so
                # flag equality must not block the range preference.
                same_event = (
                    future_direction == event_direction
                    and future_idm.formation_index == idm.formation_index
                )
                if not same_event:
                    if _forced_twin:
                        continue
                    # A different qualified event comes first and keeps
                    # the one-event-per-mitigation ordering intact.
                    break
                # Prefer the deepest range swing broken under the same
                # mitigation (bearish: lower price; bullish: higher):
                # e.g. M30 CHOCH 4054.11 (interim higher low@860) vs
                # range low 4026.71@842 under IDM 4084.30 mit@926;
                # M30 BOS 3978.05 synth vs range swing 3975.42@386.
                _deeper = (
                    (event_direction == LuapDirection.BEARISH
                     and future.price < candidate.price)
                    or (event_direction == LuapDirection.BULLISH
                        and future.price > candidate.price)
                )
                # For from_range candidates only immediate twins may swap:
                # same mitigation bar and a break within swing/5 bars
                # (e.g. M30 4054.11@934 -> 4026.71@939, gap 5), or the
                # future swing is the older range extreme under the same
                # mitigation (e.g. M30 interim 3646.80@1392 break@1510 ->
                # range high 3689.47@1349 break@1540, both under IDM
                # 3530.37 mit@1449). Distant deeper futures from later
                # segments must not be pulled into this mitigation
                # (e.g. M30 4039@741 -> 4082@770, W1 4402 twin swaps).
                _twin_ok = (
                    (not candidate.from_range and not _forced_twin)
                    or ((future.break_index - candidate.break_index
                         <= max(1, self.swing_length // 5)
                         or future.extreme_index < candidate.extreme_index)
                        and future_mitigation == mitigation_index)
                )
                if (_deeper and _twin_ok
                        and future.extreme_index <= future_mitigation
                        and future.break_index > mitigation_index):
                    selected_candidate = future
                    selected_index = future_index
                    break

            candidate = selected_candidate
            break_index = candidate.break_index

            # Interim-pivot suppression: if a later break breaks a swing
            # that existed before an earlier mitigation, while this
            # candidate's swing formed after that mitigation, this pivot
            # is not the segment breakout — the earlier mitigation already
            # confirmed the range swing (e.g. H1 BOS 3677 pivot@310 formed
            # after IDM 3615 mitigated 288; BOS 3704 breaks swing@275 <=
            # 288). Skip this candidate without consuming the segment.
            _interim = False
            for _fi in range(selected_index + 1, len(candidates)):
                _future = candidates[_fi]
                if _future.break_index <= break_index:
                    continue
                _fq = qualifying_idm(_future, last_break_index)
                if _fq is None:
                    continue
                _fmit = _fq[1]
                if (_fmit < mitigation_index
                        and _future.extreme_index <= _fmit
                        and candidate.extreme_index > _fmit):
                    _interim = True
                    break
            if _interim:
                candidate_index = selected_index + 1
                continue

            # Dealing-range re-formation: the broken swing must form after
            # the previous emitted event's swing. A leftover extreme from
            # an older range is not the new segment's breakout (e.g. M30
            # BOS 3869.93 swing@626 and synth 3890.95@695 after CHOCH
            # 4026.71 swing@842 — the segment after CHOCH 4026 breaks
            # BOS 3832.24 swing@1102 instead; same on H2, swing@140 after
            # CHOCH 4026 swing@197). Skip without consuming the segment.
            if levels and candidate.extreme_index <= levels[-1].formation_index:
                candidate_index = selected_index + 1
                continue

            # Safety net: never print two events for the same swing on the
            # same bar (engine candidate + synthesized twin).
            if levels and levels[-1].confirm_index == break_index:
                _atr = _atr14(self.df)
                if abs(candidate.price - levels[-1].price) <= 0.05 * _atr[candidate.extreme_index]:
                    candidate_index = selected_index + 1
                    continue

            # CHOCH is defined against the last EMITTED bias, not the
            # engine candidate's internal bias (which flips on gated-out
            # candidates — e.g. W1 BOS 4274@262 follows emitted BOS
            # 2790 bullish, so it is a CHOCH even though the engine
            # already flipped bias on the gated 4402 candidate).
            _is_choch = (
                levels[-1].direction != event_direction
                if levels else candidate.is_choch
            )
            tag = "COCH" if _is_choch else "BOS"
            level_type = LuapLevelType.CHOCH if _is_choch else LuapLevelType.BOS
            levels.append(_make_level(
                level_type,
                event_direction,
                candidate.price,
                candidate.extreme_index,
                self.df,
                "luap_part_2",
                "choch" if _is_choch else "bos",
                tag,
                f"{tag}: {event_direction.value.upper()} after IDM mitigation",
                indices=[*candidate.forming_candle_indices, mitigation_index],
                confirm_index=break_index,
                end_index=break_index,
                end_kind="active",
                state="FRESH",
            ))
            # Consume the mitigation: a second swing/range candidate cannot
            # print another event until a new IDM forms and is mitigated.
            last_break_index = break_index
            candidate_index = selected_index + 1

        return levels


class LuapOrderFlowDetector:
    """Part 4: OrderFlows (OF).

    For each BOS, finds the entire last opposite move before the break and
    draws a zone from the first-candle extreme to the last-candle extreme of
    that sequence. Checks mitigation (price returning to the zone).
    """

    def __init__(
        self,
        df: pd.DataFrame,
        bos_events: Optional[List[LuapSMCLevel]] = None,
    ):
        self.df = df
        self.bos_events = list(bos_events or [])

    def detect(self) -> List[LuapSMCLevel]:
        h = self.df["high"].values
        l = self.df["low"].values
        n = len(h)
        levels: List[LuapSMCLevel] = []

        for bos in self.bos_events:
            bos_idx = (bos.confirm_index if bos.confirm_index is not None
                       else bos.formation_index)
            bos_dir = bos.direction  # direction of the break

            # The opposite move precedes the BOS.
            # Bullish BOS → last bearish (down) move before the break.
            # Bearish BOS → last bullish (up) move before the break.
            if bos_dir == LuapDirection.BULLISH:
                # Find last consecutive bearish candles before bos_idx
                start = self._last_opposite_move(bos_idx, bearish=True)
            else:
                start = self._last_opposite_move(bos_idx, bearish=False)

            if start is None:
                continue

            # OF box: from first-candle extreme to last-candle extreme of the sequence
            if bos_dir == LuapDirection.BULLISH:
                # Bearish move: box top = high of first candle, box bottom = low of last candle
                box_top = float(h[start])
                box_bottom = float(min(l[start:bos_idx + 1]))
                price = box_bottom
            else:
                # Bullish move: box bottom = low of first candle, box top = high of last candle
                box_bottom = float(l[start])
                box_top = float(max(h[start:bos_idx + 1]))
                price = box_top

            # Mitigation: price has returned to the zone since formation
            mitigated = self._is_mitigated(box_top, box_bottom, bos_idx, n, h, l)

            levels.append(_make_level(
                LuapLevelType.ORDERFLOW, bos_dir,
                price, bos_idx, self.df, "luap_part_4",
                "orderflow", "OrderFlow",
                f"Luap SMC: OrderFlow ({bos_dir.value}) (Part 4)",
                indices=list(range(start, bos_idx + 1)),
                box_top=box_top,
                box_bottom=box_bottom,
                tier="major",
                eng_lqd=False,
                state="SWEPT" if mitigated else "ACTIVE",
                end_kind="mitigated" if mitigated else "active",
                end_index=bos_idx if mitigated else None,
            ))

        return levels

    def _last_opposite_move(self, bos_idx: int, bearish: bool) -> Optional[int]:
        """Return the start index of the last consecutive opposite-colored move before bos_idx."""
        h = self.df["high"].values
        l = self.df["low"].values
        c = self.df["close"].values
        o = self.df["open"].values
        i = bos_idx - 1
        # Find the first candle of the opposite move
        start = None
        while i >= 0:
            is_bear = c[i] < o[i]
            if bearish and not is_bear:
                break
            if not bearish and is_bear:
                break
            start = i
            i -= 1
        return start

    def _is_mitigated(self, top: float, bottom: float, start_i: int, n: int,
                      h, l) -> bool:
        """True if any candle after start_i touches the zone [bottom, top]."""
        for k in range(start_i + 1, n):
            if l[k] <= top and h[k] >= bottom:
                return True
        return False


# ===========================================================================
# Parts 5-6 — LuapOrderBlockDetector  (OrderBlock rectangles)
# ===========================================================================

class LuapOrderBlockDetector:
    """Parts 5-6: OrderBlocks (OB).

    Finds the last opposite candle before the move within each OrderFlow.
    Validates: FVG gap (imbalance) + liquidity-grab wick.
    Marks mitigated if price has touched the OB since creation.
    Extreme OB (at start of move) vs Decisional OB (near IDM).
    """

    def __init__(
        self,
        df: pd.DataFrame,
        orderflows: Optional[List[LuapSMCLevel]] = None,
    ):
        self.df = df
        self.orderflows = list(orderflows or [])

    def detect(self) -> List[LuapSMCLevel]:
        h = self.df["high"].values
        l = self.df["low"].values
        c = self.df["close"].values
        o = self.df["open"].values
        n = len(h)
        levels: List[LuapSMCLevel] = []

        for of in self.orderflows:
            of_indices = of.forming_candle_indices
            if not of_indices:
                continue
            of_dir = of.direction
            of_start = of_indices[0]
            of_end = of_indices[-1]

            # The OB is the last opposite candle before the impulsive move.
            # Bullish OF → last bearish candle before the up move.
            # Bearish OF → last bullish candle before the down move.
            ob_idx = None
            if of_dir == LuapDirection.BULLISH:
                # Last bearish candle in/of before the OF start
                for k in range(of_start, max(of_start - 10, -1), -1):
                    if c[k] < o[k]:
                        ob_idx = k
                        break
            else:
                for k in range(of_start, max(of_start - 10, -1), -1):
                    if c[k] > o[k]:
                        ob_idx = k
                        break

            if ob_idx is None:
                continue

            # Validate FVG gap: gap between OB candle and the 3rd candle in the move
            fvg_ok = self._has_fvg_gap(ob_idx, of_dir, h, l, c, o)
            # Validate liquidity-grab wick: OB swept previous candle's extreme
            sweep_ok = self._has_liquidity_grab_wick(ob_idx, h, l)

            if not (fvg_ok and sweep_ok):
                continue  # invalid OB per Luap Parts 5-6

            # OB box = the OB candle's range
            box_top = float(h[ob_idx])
            box_bottom = float(l[ob_idx])
            price = (box_top + box_bottom) / 2.0

            # Mitigation: price touched the OB since formation
            mitigated = False
            end_idx = None
            end_kind = "active"
            state = "ACTIVE"
            for k in range(ob_idx + 1, n):
                if l[k] <= box_top and h[k] >= box_bottom:
                    mitigated = True
                    end_idx = k
                    end_kind = "mitigated"
                    state = "BROKEN"
                    break

            # Sub-type: Extreme OB (at start of move) vs Decisional OB (near IDM)
            sub_type = "orderblock"
            label = "OB"
            if ob_idx == of_start:
                label = "Extreme OB"
            else:
                label = "Decisional OB"

            levels.append(_make_level(
                LuapLevelType.ORDERBLOCK, of_dir,
                price, ob_idx, self.df, "luap_part_5",
                sub_type, label,
                f"Luap SMC: {label} ({of_dir.value}) (Parts 5-6)",
                indices=[ob_idx],
                box_top=box_top,
                box_bottom=box_bottom,
                tier="major",
                eng_lqd=False,
                state=state,
                end_kind=end_kind,
                end_index=end_idx,
            ))

        return levels

    def _has_fvg_gap(self, ob_i: int, direction: LuapDirection,
                     h, l, c, o) -> bool:
        """True if there is a gap (FVG) between the OB candle and the 3rd candle."""
        # Look at candle ob_i+1 and ob_i+2 (the move after the OB)
        if ob_i + 2 >= len(h):
            return False
        # FVG: low of candle ob_i+2 > high of candle ob_i (bullish FVG above bearish OB)
        # or high of candle ob_i+2 < low of candle ob_i (bearish FVG below bullish OB)
        if direction == LuapDirection.BULLISH:
            # Bearish OB followed by bullish move: FVG above the OB
            return l[ob_i + 2] > h[ob_i]
        else:
            return h[ob_i + 2] < l[ob_i]

    def _has_liquidity_grab_wick(self, ob_i: int, h: "np_array", l: "np_array") -> bool:
        """True if the OB candle swept the previous candle's extreme (liquidity grab)."""
        if ob_i < 1:
            return False
        # OB's wick extends beyond previous candle's high/low
        prev_h = h[ob_i - 1]
        prev_l = l[ob_i - 1]
        # Long upper wick sweeping prev high, or long lower wick sweeping prev low
        return bool(h[ob_i] > prev_h or l[ob_i] < prev_l)


# ===========================================================================
# Parts 7/10 — LuapEngLQDDetector  (Engineering Liquidity zones)
# ===========================================================================

class LuapEngLQDDetector:
    """Parts 7/10: Engineering Liquidity (Eng LQD).

    Finds valid pullbacks formed between an IDM and the Extreme POI.
    These are "engineered" liquidity zones that retail traders mistake for
    real structure. Sets eng_lqd=True.
    """

    def __init__(
        self,
        df: pd.DataFrame,
        idms: Optional[List[LuapSMCLevel]] = None,
        extreme_pois: Optional[List[LuapSMCLevel]] = None,
    ):
        self.df = df
        self.idms = list(idms or [])
        self.extreme_pois = list(extreme_pois or [])

    def detect(self) -> List[LuapSMCLevel]:
        h = self.df["high"].values
        l = self.df["low"].values
        n = len(h)
        levels: List[LuapSMCLevel] = []

        for poi in self.extreme_pois:
            poi_idx = poi.formation_index
            poi_dir = poi.direction
            poi_price = poi.price

            # Find IDMs on the same side that are before the Extreme POI
            for idm in self.idms:
                idm_idx = idm.formation_index
                idm_dir = idm.direction
                idm_price = idm.price
                if idm_dir != poi_dir:
                    continue
                if idm_idx >= poi_idx:
                    continue

                # Eng LQD: valid pullback between IDM and Extreme POI.
                # Look for a pullback extreme between idm_idx and poi_idx.
                if poi_dir == LuapDirection.BULLISH:
                    # Pullback low between IDM and POI
                    seg_l = l[idm_idx + 1:poi_idx + 1]
                    if len(seg_l) == 0:
                        continue
                    pull_idx = idm_idx + 1 + int(min(range(len(seg_l)), key=lambda k: seg_l[k]))
                    pull_price = float(seg_l.min())
                    box_top = poi_price
                    box_bottom = pull_price
                else:
                    seg_h = h[idm_idx + 1:poi_idx + 1]
                    if len(seg_h) == 0:
                        continue
                    pull_idx = idm_idx + 1 + int(max(range(len(seg_h)), key=lambda k: seg_h[k]))
                    pull_price = float(seg_h.max())
                    box_bottom = poi_price
                    box_top = pull_price

                levels.append(_make_level(
                    LuapLevelType.ENG_LQD, poi_dir,
                    pull_price, pull_idx, self.df, "luap_part_7",
                    "eng_lqd", "Eng LQD",
                    f"Luap SMC: Eng LQD zone ({poi_dir.value}) (Parts 7/10)",
                    indices=[idm_idx, pull_idx, poi_idx],
                    box_top=box_top,
                    box_bottom=box_bottom,
                    tier="major",
                    eng_lqd=True,
                    state="ACTIVE",
                    end_kind="active",
                ))

        return levels


# ===========================================================================
# Part 11 — LuapExtremePOIDetector  (Extreme POI hierarchy)
# ===========================================================================

class LuapExtremePOIDetector:
    """Part 11: Extreme POI Mitigation.

    Builds the OF → OB → wick hierarchy at the extreme:
    1. Extreme OrderFlow (unmitigated) → primary zone
    2. Extreme OrderBlock (unmitigated) → secondary zone
    3. Unmitigated wick shadow → refinement
    """

    def __init__(
        self,
        df: pd.DataFrame,
        orderflows: Optional[List[LuapSMCLevel]] = None,
        orderblocks: Optional[List[LuapSMCLevel]] = None,
    ):
        self.df = df
        self.orderflows = list(orderflows or [])
        self.orderblocks = list(orderblocks or [])

    def detect(self) -> List[LuapSMCLevel]:
        h = self.df["high"].values
        l = self.df["low"].values
        n = len(h)
        levels: List[LuapSMCLevel] = []

        # Group orderflows and orderblocks by direction
        for of in self.orderflows:
            of_dir = of.direction
            of_idx = of.formation_index
            of_top = of.box_top
            of_bottom = of.box_bottom

            # Skip mitigated OFs (they shift to OB/wick refinement)
            of_mitigated = (of.state == "BROKEN" or of.end_kind == "mitigated")

            if of_top is None or of_bottom is None:
                continue

            # Extreme POI from OrderFlow (primary, if unmitigated)
            if not of_mitigated:
                price = of_top if of_dir == LuapDirection.BEARISH else of_bottom
                levels.append(_make_level(
                    LuapLevelType.EXTREME_POI, of_dir,
                    price, of_idx, self.df, "luap_part_11",
                    "extreme_poi", "Extreme POI (OF)",
                    f"Luap SMC: Extreme POI — OrderFlow ({of_dir.value}) (Part 11)",
                    indices=of.forming_candle_indices,
                    box_top=of_top,
                    box_bottom=of_bottom,
                    tier="major",
                    eng_lqd=False,
                    state="ACTIVE",
                    end_kind="active",
                ))
                continue  # OF takes priority; don't also emit OB/wick for this extreme

            # OF mitigated → look for unmitigated OB inside the OF
            ob_used = False
            for ob in self.orderblocks:
                if ob.direction != of_dir:
                    continue
                ob_idx = ob.formation_index
                # OB must be inside the OF range
                if not (of_idx - 20 <= ob_idx <= of_idx + 5):
                    continue
                if ob.state == "BROKEN" or ob.end_kind == "mitigated":
                    continue
                ob_top = ob.box_top
                ob_bottom = ob.box_bottom
                if ob_top is None or ob_bottom is None:
                    continue
                price = (ob_top + ob_bottom) / 2.0
                levels.append(_make_level(
                    LuapLevelType.EXTREME_POI, of_dir,
                    price, ob_idx, self.df, "luap_part_11",
                    "extreme_poi", "Extreme POI (OB)",
                    f"Luap SMC: Extreme POI — OrderBlock ({of_dir.value}) (Part 11)",
                    indices=ob.forming_candle_indices,
                    box_top=ob_top,
                    box_bottom=ob_bottom,
                    tier="major",
                    eng_lqd=False,
                    state="ACTIVE",
                    end_kind="active",
                ))
                ob_used = True
                break

            if not ob_used:
                # Everything mitigated → refine to the extreme wick shadow
                # The extreme wick = the highest high / lowest low in the OF region
                if of_dir == LuapDirection.BULLISH:
                    extreme_price = float(of_top)
                else:
                    extreme_price = float(of_bottom)
                levels.append(_make_level(
                    LuapLevelType.EXTREME_POI, of_dir,
                    extreme_price, of_idx, self.df, "luap_part_11",
                    "extreme_poi", "Extreme POI (Wick)",
                    f"Luap SMC: Extreme POI — Wick shadow ({of_dir.value}) (Part 11)",
                    indices=[of_idx],
                    box_top=extreme_price,
                    box_bottom=extreme_price,
                    tier="minor",
                    eng_lqd=False,
                    state="ACTIVE",
                    end_kind="active",
                ))

        return levels


# ===========================================================================
# Part 12 — LuapMajorMinorIDMDetector  (Major vs Minor IDM tiering)
# ===========================================================================

class LuapMajorMinorIDMDetector:
    """Part 12: Major vs Minor IDM.

    Tags each IDM as Major (formed after a BOS) or Minor (formed before a BOS).
    Major IDM = pullback after price broke structure. Minor IDM = pullback
    within the leg before any BOS.
    """

    def __init__(
        self,
        df: pd.DataFrame,
        idms: Optional[List[LuapSMCLevel]] = None,
        bos_events: Optional[List[LuapSMCLevel]] = None,
    ):
        self.df = df
        self.idms = list(idms or [])
        self.bos_events = list(bos_events or [])

    def detect(self) -> List[LuapSMCLevel]:
        h = self.df["high"].values
        l = self.df["low"].values
        n = len(h)
        levels: List[LuapSMCLevel] = []

        # Sorted BOS indices
        bos_indices = sorted(
            b.confirm_index if b.confirm_index is not None else b.formation_index
            for b in self.bos_events
        )

        for idm in self.idms:
            idm_idx = idm.formation_index
            idm_dir = idm.direction

            # Major if any BOS occurred before this IDM was formed
            major = any(b_idx < idm_idx for b_idx in bos_indices)
            tier = "major" if major else "minor"
            sub_type = "major_idm" if major else "minor_idm"
            label = ("Major IDM" if major else "Minor IDM") + (
                " (bullish)" if idm_dir == LuapDirection.BULLISH else " (bearish)"
            )

            levels.append(LuapSMCLevel(
                level_type=idm.level_type,
                direction=idm.direction,
                price=idm.price,
                time=_bar_time(self.df, idm.formation_index),
                formation_index=idm.formation_index,
                confirm_index=idm.confirm_index,
                end_index=idm.end_index,
                end_kind=idm.end_kind,
                state=idm.state,
                tier=tier,
                sub_type=sub_type,
                rule=idm.rule,
                eng_lqd=idm.eng_lqd,
                forming_candle_indices=list(idm.forming_candle_indices or [idm.formation_index]),
                box_top=idm.box_top,
                box_bottom=idm.box_bottom,
                label=idm.label or label,
                desc=idm.desc or f"IDM: {idm.level_type.value.upper()} {idm_dir.value.upper()}",
            ))

        return levels


# ===========================================================================
# Part 13 — LuapProtectedWeakDetector  (Protected vs Weak highs/lows)
# ===========================================================================

class LuapProtectedWeakDetector:
    """Part 13: Protected vs Weak highs/lows + single-leg trap.

    - Protected: swing point that successfully caused a BOS.
    - Weak: swing point that failed to take Inducement / failed to cause BOS.
    - Single-leg: move that never breaks a previous candle's extreme.
    """

    def __init__(
        self,
        df: pd.DataFrame,
        swing_points: Optional[List[LuapSMCLevel]] = None,
        bos_events: Optional[List[LuapSMCLevel]] = None,
    ):
        self.df = df
        self.swing_points = list(swing_points or [])
        self.bos_events = list(bos_events or [])

    def detect(self) -> List[LuapSMCLevel]:
        h = self.df["high"].values
        l = self.df["low"].values
        c = self.df["close"].values
        n = len(h)
        levels: List[LuapSMCLevel] = []

        # BOS indices by direction
        bos_bullish = sorted(b.formation_index for b in self.bos_events if b.direction == LuapDirection.BULLISH)
        bos_bearish = sorted(b.formation_index for b in self.bos_events if b.direction == LuapDirection.BEARISH)

        for sp in self.swing_points:
            sp_idx = sp.formation_index
            sp_dir = sp.direction
            sp_price = sp.price

            # Did this swing point cause a BOS?
            caused_bos = False
            if sp_dir == LuapDirection.BULLISH:
                # Bullish swing (low) → look for bullish BOS (body close above a high)
                for b_idx in bos_bullish:
                    if b_idx > sp_idx and b_idx <= sp_idx + 50:
                        caused_bos = True
                        break
            else:
                for b_idx in bos_bearish:
                    if b_idx > sp_idx and b_idx <= sp_idx + 50:
                        caused_bos = True
                        break

            if caused_bos:
                sub_type = "protected"
                label = "Protected"
                state = "ACTIVE"
                desc = f"Luap SMC: Protected {sp_dir.value} swing (caused BOS) (Part 13)"
            else:
                sub_type = "weak"
                label = "Weak"
                state = "ACTIVE"
                desc = f"Luap SMC: Weak {sp_dir.value} swing (failed BOS) (Part 13)"

            levels.append(_make_level(
                LuapLevelType.PROTECTED if caused_bos else LuapLevelType.WEAK,
                sp_dir,
                sp_price, sp_idx, self.df, "luap_part_13",
                sub_type, label,
                desc,
                indices=[sp_idx],
                tier="major" if caused_bos else "minor",
                eng_lqd=False,
                state=state,
                end_kind="active",
            ))

        return levels


# ===========================================================================
# Dealing-Range Scope Filter (Parts 14-15 concept, single-timeframe)
# ===========================================================================

@dataclass
class DealingRange:
    """A dealing range bounded by two confirmed Protected swing points.

    A dealing range spans from one Protected swing to the next Protected swing
    on the opposite side (low-high or high-low) in bar-index space.
    """

    range_id: str
    low_swing: Optional[LuapSMCLevel] = None
    high_swing: Optional[LuapSMCLevel] = None
    low_index: int = 0
    high_index: int = 0
    min_index: int = 0
    max_index: int = 0

    def contains(self, formation_index: int) -> bool:
        """True if ``formation_index`` falls within [min_index, max_index]."""
        return self.min_index <= formation_index <= self.max_index


class LuapSMCRangeFilter:
    """Keeps only the levels inside the two most recent dealing ranges.

    Per retained dealing range the following survive: the most recent IDM
    sweep, the BOS/CHoCH prior to the swing point, the swing-point boundary
    (Protected/Weak), the dealing range boundaries themselves, and IDM
    variations (Eng LQD). Everything outside the kept ranges is dropped.
    """

    def __init__(self, df: pd.DataFrame, max_ranges: int = 2):
        self.df = df
        self.max_ranges = max(1, int(max_ranges))

    def filter(self, levels: List[LuapSMCLevel]) -> List[LuapSMCLevel]:
        """Filter levels to the two most recent dealing ranges and annotate."""
        # Collect confirmed Protected swing points (range boundaries).
        protected_swings = sorted(
            [lv for lv in levels if lv.level_type == LuapLevelType.PROTECTED],
            key=lambda lv: lv.formation_index,
        )

        # Build dealing ranges from consecutive opposite-side Protected swings.
        ranges = self._build_ranges(protected_swings)

        # Keep only the `max_ranges` most recent dealing ranges.
        kept = self._keep_recent_ranges(ranges, self.max_ranges)

        # If no dealing ranges exist (fewer than two Protected swing pairs),
        # return all levels unchanged so the indicator still surfaces levels
        # instead of an empty list.
        if not kept:
            return levels

        # Annotate surviving levels with range_id; drop everything else.
        surviving: List[LuapSMCLevel] = []
        kept_ranges_by_id = {dr.range_id: dr for dr in kept}
        for dr in kept:
            in_range = self._levels_in_range(levels, dr)
            kept_levels = self._select_survivors(in_range, dr)
            for lv in kept_levels:
                lv.range_id = dr.range_id
                surviving.append(lv)

        surviving.sort(key=lambda lv: lv.formation_index)
        return surviving

    def _build_ranges(
        self, protected_swings: List[LuapSMCLevel]
    ) -> List[DealingRange]:
        """Pair consecutive opposite-side Protected swings into dealing ranges."""
        ranges: List[DealingRange] = []
        for i in range(len(protected_swings) - 1):
            a = protected_swings[i]
            b = protected_swings[i + 1]
            # Only opposite-side swings bound a dealing range (low-high or high-low).
            if a.direction == b.direction:
                continue
            low = a if a.direction == LuapDirection.BULLISH else b
            high = a if a.direction == LuapDirection.BEARISH else b
            low_index = low.formation_index
            high_index = high.formation_index
            range_id = f"range_{len(ranges)}"
            ranges.append(
                DealingRange(
                    range_id=range_id,
                    low_swing=low,
                    high_swing=high,
                    low_index=low_index,
                    high_index=high_index,
                    min_index=min(low_index, high_index),
                    max_index=max(low_index, high_index),
                )
            )
        return ranges

    def _keep_recent_ranges(
        self, ranges: List[DealingRange], n: int
    ) -> List[DealingRange]:
        """Keep only the `n` most recent dealing ranges (by formation_index desc)."""
        ordered = sorted(ranges, key=lambda dr: dr.max_index, reverse=True)
        return ordered[:n]

    def _levels_in_range(
        self, levels: List[LuapSMCLevel], dr: DealingRange
    ) -> List[LuapSMCLevel]:
        """Return levels whose formation_index falls within the dealing range."""
        return [lv for lv in levels if dr.contains(lv.formation_index)]

    def _select_survivors(
        self, in_range: List[LuapSMCLevel], dr: DealingRange
    ) -> List[LuapSMCLevel]:
        """Per range, keep only the allowed level types (capping IDMs to most recent)."""
        survivors: List[LuapSMCLevel] = []

        idm_levels = [
            lv
            for lv in in_range
            if lv.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH)
        ]
        bos_levels = [
            lv for lv in in_range if lv.level_type in (LuapLevelType.BOS, LuapLevelType.CHOCH)
        ]
        swing_levels = [
            lv
            for lv in in_range
            if lv.level_type in (LuapLevelType.PROTECTED, LuapLevelType.WEAK)
        ]
        eng_lqd_levels = [
            lv
            for lv in in_range
            if lv.level_type == LuapLevelType.ENG_LQD or lv.sub_type == "eng_lqd"
        ]

        # IDM sweep: keep only the most recent IDM within the dealing range.
        if idm_levels:
            idm_levels.sort(key=lambda lv: lv.formation_index, reverse=True)
            survivors.append(idm_levels[0])

        # BOS/CHoCH prior to the swing point — keep all inside the range.
        survivors.extend(bos_levels)
        # Swing boundary (Protected/Weak) — the range boundaries themselves.
        survivors.extend(swing_levels)
        # Eng LQD — IDM variation, retained inside the active dealing range.
        survivors.extend(eng_lqd_levels)

        return survivors


# ===========================================================================
# Anchor-First Detection Pipeline (PRD Section 10)
# ===========================================================================

class LuapRecentAnchorDetector:
    """Anchor-first dealing-range detection pipeline (PRD Section 10).

    Replaces the old collect-all-then-filter order. Detection starts from the
    most recent mitigated (swept) IDM and builds forward:

        Step A — Anchor: most recent mitigated IDM (scan backward from latest candle)
        Step B — Trace forward to BOS caused by the anchor IDM
        Step C — Identify Protected/Weak swing boundaries
        Step D — Secondary elements (OF/OB/Eng LQD/Extreme POI) within bounded ranges

    Only the most recent mitigated IDM chain is followed; all historical
    IDMs/BOS/swing points outside this chain are dropped.
    """

    def __init__(
        self,
        df: pd.DataFrame,
        levels: Optional[List[LuapSMCLevel]] = None,
        max_ranges: int = 2,
    ):
        self.df = df
        self.levels = list(levels or [])
        self.max_ranges = max(1, int(max_ranges))

    def detect_all(self) -> List[LuapSMCLevel]:
        """Run the anchor-first pipeline and return levels within the kept
        dealing range(s), each annotated with ``range_id``."""
        df = self.df
        h = df["high"].values
        l = df["low"].values
        o = df["open"].values
        c = df["close"].values
        n = len(h)

        if n < 2:
            return []

        # ==================================================================
        # Step A — Anchor: most recent mitigated (swept) IDM
        # Scan backward from the latest candle for the most recent IDM whose
        # sweep condition is met (wick through IDM). This IDM is the anchor;
        # range_id assignment starts here. No historical IDMs from past events
        # are used as starting points.
        # ==================================================================
        idm_levels = [
            lv for lv in self.levels
            if lv.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH)
        ]
        idm_levels.sort(key=lambda lv: lv.formation_index, reverse=True)

        anchor = None  # (idm_level, sweep_index, bos_level)
        for idm in idm_levels:
            idm_idx = idm.formation_index
            idm_price = idm.price
            idm_dir = idm.direction
            swept = False
            sweep_idx = None
            if idm.end_kind == "swept" and idm.end_index is not None:
                swept, sweep_idx = True, idm.end_index
            elif idm.end_kind != "broken":
                for k in range(idm_idx + 1, n):
                    if (idm_dir == LuapDirection.BULLISH and l[k] < idm_price
                            and min(o[k], c[k]) > idm_price):
                        swept, sweep_idx = True, k
                        break
                    if (idm_dir == LuapDirection.BEARISH and h[k] > idm_price
                            and max(o[k], c[k]) < idm_price):
                        swept, sweep_idx = True, k
                        break
            if not swept:
                continue
            # A swept IDM is useful as an anchor only when price later confirms
            # a structure break in the same direction. Continue scanning older
            # IDMs when a newer sweep has not produced BOS/CHoCH yet.
            matching_breaks = [
                lv for lv in self.levels
                if lv.level_type in (LuapLevelType.BOS, LuapLevelType.CHOCH)
                and lv.direction == idm_dir
                and (lv.confirm_index if lv.confirm_index is not None
                     else lv.formation_index) > sweep_idx
            ]
            if matching_breaks:
                bos = min(matching_breaks, key=lambda lv: (
                    lv.confirm_index if lv.confirm_index is not None
                    else lv.formation_index
                ))
                anchor = (idm, sweep_idx, bos)
                break

        if anchor is None:
            # No mitigated IDM found — nothing to anchor on.
            return []

        anchor_idm, sweep_idx, anchor_bos = anchor
        anchor_idx = anchor_idm.formation_index

        # ==================================================================
        # Step B — Trace forward to BOS caused by the anchor IDM
        # From the anchor IDM, find the body-close confirmed BOS/CHoCH that
        # the IDM sweep led into (prior to the swing point).
        # ==================================================================
        bos_levels = [
            lv for lv in self.levels
            if lv.level_type in (LuapLevelType.BOS, LuapLevelType.CHOCH)
            and (lv.confirm_index if lv.confirm_index is not None
                 else lv.formation_index) > sweep_idx
        ]
        bos_levels.sort(key=lambda lv: (
            lv.confirm_index if lv.confirm_index is not None else lv.formation_index
        ))

        # ==================================================================
        # Step C — Identify Protected/Weak swing boundaries
        # From the BOS, identify the swing high/low points that bound the
        # dealing range. Label as Protected (caused BOS) or Weak (failed).
        # ==================================================================
        swing_levels = [
            lv for lv in self.levels
            if lv.level_type in (LuapLevelType.PROTECTED, LuapLevelType.WEAK)
        ]
        protected_swings = [
            lv for lv in swing_levels
            if lv.level_type == LuapLevelType.PROTECTED
        ]
        protected_swings.sort(key=lambda lv: lv.formation_index)

        # ==================================================================
        # Build dealing range(s) from the anchor outward
        # A dealing range is bounded by two consecutive opposite-side
        # Protected swings (low-high or high-low) in bar-index space.
        # ==================================================================
        ranges: List[DealingRange] = []
        for i in range(len(protected_swings) - 1):
            a = protected_swings[i]
            b = protected_swings[i + 1]
            if a.direction == b.direction:
                continue  # only opposite-side swings bound a dealing range
            low = a if a.direction == LuapDirection.BULLISH else b
            high = a if a.direction == LuapDirection.BEARISH else b
            min_index = min(low.formation_index, high.formation_index)
            max_index = max(low.formation_index, high.formation_index)
            # Only keep ranges that are forward of (or include) the anchor.
            if max_index < anchor_idx:
                continue
            ranges.append(
                DealingRange(
                    range_id="",
                    low_swing=low,
                    high_swing=high,
                    low_index=low.formation_index,
                    high_index=high.formation_index,
                    min_index=min_index,
                    max_index=max_index,
                )
            )

        # Keep only the most recent dealing range(s) from the anchor forward.
        ranges.sort(key=lambda dr: dr.max_index, reverse=True)
        kept_ranges = ranges[: self.max_ranges]

        if not kept_ranges:
            # Part 2 gives us enough information to construct the active
            # sweep-to-break range directly. The swept wick is the protected
            # HL/LH; the BOS price is the confirmed HH/LL target.
            sweep_price = float(l[sweep_idx]) if anchor_idm.direction == LuapDirection.BULLISH else float(h[sweep_idx])
            protected = _make_level(
                LuapLevelType.PROTECTED,
                anchor_idm.direction,
                sweep_price,
                sweep_idx,
                df,
                "luap_part_13",
                "dealing_range",
                "Dealing Range",
                "Luap SMC: active range from swept liquidity to confirmed structure break",
                indices=[anchor_idx, sweep_idx,
                         anchor_bos.confirm_index or anchor_bos.formation_index],
                tier="major",
                box_top=max(sweep_price, anchor_bos.price),
                box_bottom=min(sweep_price, anchor_bos.price),
                end_index=n - 1,
                end_kind="active",
            )
            derived = DealingRange(
                range_id="range_0",
                low_swing=protected if anchor_idm.direction == LuapDirection.BULLISH else anchor_bos,
                high_swing=anchor_bos if anchor_idm.direction == LuapDirection.BULLISH else protected,
                low_index=sweep_idx if anchor_idm.direction == LuapDirection.BULLISH else (anchor_bos.confirm_index or anchor_bos.formation_index),
                high_index=(anchor_bos.confirm_index or anchor_bos.formation_index) if anchor_idm.direction == LuapDirection.BULLISH else sweep_idx,
                min_index=min(sweep_idx, anchor_bos.confirm_index or anchor_bos.formation_index),
                max_index=max(sweep_idx, anchor_bos.confirm_index or anchor_bos.formation_index),
            )
            kept_ranges = [derived]
        else:
            protected = None

        for i, dr in enumerate(kept_ranges):
            dr.range_id = f"range_{i}"

        # ==================================================================
        # Step D — Secondary elements within bounded ranges
        # Compute OrderFlow/OrderBlock/Eng LQD/Extreme POI only for elements
        # falling inside the bounded dealing range.
        # ==================================================================
        survivors: List[LuapSMCLevel] = []

        def _range_id_for(lv: LuapSMCLevel) -> Optional[str]:
            idx = (lv.confirm_index if lv.level_type in
                   (LuapLevelType.BOS, LuapLevelType.CHOCH)
                   and lv.confirm_index is not None else lv.formation_index)
            for dr in kept_ranges:
                if dr.min_index <= idx <= dr.max_index:
                    return dr.range_id
            return None

        # Keep the anchor chain even when its ray begins just outside the
        # range's time window (the BOS line starts at its original swing).
        anchor_idm.range_id = _range_id_for(anchor_idm) or kept_ranges[0].range_id
        survivors.append(anchor_idm)
        anchor_bos.range_id = _range_id_for(anchor_bos) or kept_ranges[0].range_id
        survivors.append(anchor_bos)
        if protected is not None:
            protected.range_id = kept_ranges[0].range_id
            survivors.append(protected)

        # Keep standalone IDM rays that belong to the retained range, while
        # preserving the exact source rule and swept/broken lifecycle.
        for lv in idm_levels:
            if lv is anchor_idm:
                continue
            rid = _range_id_for(lv)
            if rid is not None:
                lv.range_id = rid
                survivors.append(lv)

        # BOS/CHoCH caused by the anchor (within kept ranges).
        for lv in bos_levels:
            if lv is anchor_bos:
                continue
            rid = _range_id_for(lv)
            if rid is not None:
                lv.range_id = rid
                survivors.append(lv)

        # Swing boundaries (Protected/Weak) within kept ranges.
        for lv in swing_levels:
            rid = _range_id_for(lv)
            if rid is not None:
                lv.range_id = rid
                survivors.append(lv)

        # Secondary elements (OF/OB/Eng LQD/Extreme POI) within kept ranges.
        secondary_types = (
            LuapLevelType.ORDERFLOW,
            LuapLevelType.ORDERBLOCK,
            LuapLevelType.ENG_LQD,
            LuapLevelType.EXTREME_POI,
        )
        for lv in self.levels:
            if lv.level_type in secondary_types:
                rid = _range_id_for(lv)
                if rid is not None:
                    lv.range_id = rid
                    survivors.append(lv)

        # De-duplicate by (level_type, direction, formation_index).
        seen: set = set()
        deduped: List[LuapSMCLevel] = []
        for lv in survivors:
            key = (lv.level_type.value, lv.direction.value, lv.formation_index)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(lv)

        deduped.sort(key=lambda lv: lv.formation_index)
        return deduped


# ===========================================================================
# LuapSMCSuite — orchestrator
# ===========================================================================

class LuapSMCSuite:
    """Luap SMC Suite orchestrator.

    Composes all nine standalone per-part detectors, merges their outputs,
    de-duplicates, runs the dealing-range scope filter (`LuapSMCRangeFilter`),
    caps per side (LUAP_SMC_MAX_PER_SIDE), and returns a unified
    List[LuapSMCLevel] sorted by formation_index.
    """

    def __init__(
        self,
        df: pd.DataFrame,
        max_per_side: int = 8,
        max_ranges: int = 2,
        part_pullback: bool = True,
        part_idm: bool = True,
        part_structure: bool = True,
        part_orderflow: bool = True,
        part_orderblock: bool = True,
        part_eng_lqd: bool = True,
        part_extreme_poi: bool = True,
        part_major_minor: bool = True,
        part_protected_weak: bool = True,
        idm_swing_length: int = 2,
        idm_show_internal: bool = True,
        idm_two_candle_rule: bool = True,
        idm_ref_candle_rule: bool = True,
        idm_ref_candle_only: bool = False,
        idm_combined_union: bool = False,
        idm_pre_break_sweep: bool = False,
        idm_ref_max_bars: int = 500,
        bos_swing_length: int = 25,
        bos_internal_length: int = 3,
        bos_swing_tol_atr: float = 0.05,
    ):
        self.df = df
        self.max_per_side = max(1, int(max_per_side))
        self.max_ranges = max(1, int(max_ranges))
        self.idm_swing_length = max(1, int(idm_swing_length))
        self.idm_show_internal = bool(idm_show_internal)
        self.idm_two_candle_rule = bool(idm_two_candle_rule)
        self.idm_ref_candle_rule = bool(idm_ref_candle_rule)
        self.idm_ref_candle_only = bool(idm_ref_candle_only)
        self.idm_combined_union = bool(idm_combined_union)
        self.idm_pre_break_sweep = bool(idm_pre_break_sweep)
        self.idm_ref_max_bars = max(1, int(idm_ref_max_bars))
        self.bos_swing_length = max(1, int(bos_swing_length))
        self.bos_internal_length = max(1, int(bos_internal_length))
        self.bos_swing_tol_atr = max(0.0, float(bos_swing_tol_atr))
        self.flags = {
            "pullback": part_pullback,
            "idm": part_idm,
            "structure": part_structure,
            "orderflow": part_orderflow,
            "orderblock": part_orderblock,
            "eng_lqd": part_eng_lqd,
            "extreme_poi": part_extreme_poi,
            "major_minor": part_major_minor,
            "protected_weak": part_protected_weak,
        }

    def _map_idm_sources(self, source_levels) -> List[LuapSMCLevel]:
        mapped: List[LuapSMCLevel] = []
        for source in source_levels:
            direction = (LuapDirection.BULLISH
                         if source.direction == IDMDirection.BULLISH
                         else LuapDirection.BEARISH)
            level_type = (LuapLevelType.IDM_LOW
                          if source.idm_type == IDMType.IDM_LOW
                          else LuapLevelType.IDM_HIGH)
            if source.swept:
                state, end_kind, end_index = "SWEPT", "swept", source.sweep_index
            elif source.broken:
                state, end_kind, end_index = "BROKEN", "broken", source.broken_index
            else:
                state, end_kind, end_index = "ACTIVE", "active", None
            suffix = "" if source.rule == "bos" else (" 2C" if source.rule == "two_candle" else " RC")
            if source.rule == "two_candle":
                origin = "valid pullback (2-candle rule)"
            elif source.rule == "ref_candle":
                origin = "candle-1 range (structure-gated)"
            else:
                origin = f"{source.bos_kind or 'BOS'} break"
            mapped.append(LuapSMCLevel(
                level_type=level_type,
                direction=direction,
                price=float(source.price),
                time=_bar_time(self.df, source.formation_index),
                formation_index=source.formation_index,
                confirm_index=(source.bos_break_index if source.rule == "bos"
                               else source.confirm_index),
                end_index=end_index,
                end_kind=end_kind,
                state=state,
                tier=source.tier,
                sub_type="major_idm" if source.tier == "major" else "minor_idm",
                rule=source.rule,
                forming_candle_indices=list(source.forming_candle_indices),
                label=f"{level_type.value.upper()} ({direction.value.upper()}{suffix})",
                desc=f"IDM: {level_type.value.upper()} {direction.value.upper()} after {origin}",
            ))
        return mapped

    def _detect_idm_levels(self) -> List[LuapSMCLevel]:
        """Map the standalone IDM detector's full lifecycle into Luap levels."""
        if not self.flags["idm"] or len(self.df) < 3:
            return []
        if self.idm_combined_union:
            # Unified logic (all timeframes): union of the reference-candle
            # family (leg-extreme gated + per-leg selection, as tuned on H4)
            # and the BOS-family with pre-break sweep (as tuned on H1).
            # Ref levels win duplicates; shifting filter applies to the union.
            ref_sources = RefCandleIDMDetector(
                self.df,
                max_per_side=max(self.max_per_side, len(self.df)),
                max_bars=self.idm_ref_max_bars,
                bos_swing_length=self.bos_swing_length,
                bos_internal_length=self.bos_internal_length,
                show_internal=self.idm_show_internal,
                swing_tol_atr=self.bos_swing_tol_atr,
                bos_break_on_wick=True,
                leg_extreme_only=True,
            ).detect_all()
            mapped_ref = self._map_idm_sources(ref_sources)
            external_events = BOSDetector(
                self.df, swing_length=self.bos_swing_length,
                internal_length=self.bos_internal_length, show_internal=False,
                swing_tol_atr=self.bos_swing_tol_atr, break_on_wick=True,
            ).detect_all()
            structure_events = BOSDetector(
                self.df, swing_length=self.bos_swing_length,
                internal_length=self.bos_internal_length, show_internal=True,
                swing_tol_atr=self.bos_swing_tol_atr, break_on_wick=True,
            ).detect_all()
            # Validity before latest-per-leg selection: an IDM whose
            # Mother high never completed must not displace a valid
            # alternate (M15 3726.36 invalid vs 3720.41 valid).
            _h = self.df["high"].values
            _l = self.df["low"].values
            mapped_ref = [
                x for x in mapped_ref
                if self._mother_high_completed(x, _h, _l)
            ]
            mapped_ref = self._select_latest_h4_idm_per_bias(
                mapped_ref, external_events, structure_events
            )
            bos_sources = IDMDetector(
                self.df,
                swing_length=self.idm_swing_length,
                bos_swing_length=self.bos_swing_length,
                bos_internal_length=self.bos_internal_length,
                show_internal=self.idm_show_internal,
                swing_tol_atr=self.bos_swing_tol_atr,
                max_per_side=self.max_per_side,
                two_candle_rule=False,
                ref_candle_rule=False,
                ref_candle_max_bars=self.idm_ref_max_bars,
                pre_break_sweep=True,
                bos_break_on_wick=True,
            ).detect_all()
            mapped_bos = self._map_idm_sources(bos_sources)
            seen = set()
            union: List[LuapSMCLevel] = []
            for lv in [*mapped_ref, *mapped_bos]:
                key = (lv.level_type.value, lv.direction.value,
                       round(float(lv.price), 3), lv.formation_index)
                if key not in seen:
                    seen.add(key)
                    union.append(lv)
            return self._drop_shifted_idms(self._drop_locked_idms(union))
        # H4 candle-1 patterns can be formed early in a long leg and only
        # become recognizable after both sides of the reference range trade.
        # Don't let the standalone detector's small display-history cap discard
        # those valid patterns before Luap applies its bias/leg selection.
        idm_capacity = (max(self.max_per_side, len(self.df))
                        if self.idm_ref_candle_only else self.max_per_side)
        if self.idm_ref_candle_only:
            # Run the candle-1 family directly. The merged IDMDetector dedupes
            # by (type, formation bar) against its BOS family before Luap can
            # filter to reference candles, which can erase valid H4 levels.
            source_levels = RefCandleIDMDetector(
                self.df,
                max_per_side=idm_capacity,
                max_bars=self.idm_ref_max_bars,
                bos_swing_length=self.bos_swing_length,
                bos_internal_length=self.bos_internal_length,
                show_internal=self.idm_show_internal,
                swing_tol_atr=self.bos_swing_tol_atr,
                bos_break_on_wick=True,
                leg_extreme_only=True,
            ).detect_all()
        else:
            source_levels = IDMDetector(
                self.df,
                swing_length=self.idm_swing_length,
                bos_swing_length=self.bos_swing_length,
                bos_internal_length=self.bos_internal_length,
                show_internal=self.idm_show_internal,
                swing_tol_atr=self.bos_swing_tol_atr,
                max_per_side=idm_capacity,
                two_candle_rule=(self.idm_two_candle_rule and self.flags["pullback"]),
                ref_candle_rule=self.idm_ref_candle_rule,
                ref_candle_max_bars=self.idm_ref_max_bars,
                pre_break_sweep=self.idm_pre_break_sweep,
                bos_break_on_wick=True,
            ).detect_all()
        mapped = self._map_idm_sources(source_levels)
        if self.idm_ref_candle_only:
            external_events = BOSDetector(
                self.df, swing_length=self.bos_swing_length,
                internal_length=self.bos_internal_length, show_internal=False,
                swing_tol_atr=self.bos_swing_tol_atr, break_on_wick=True,
            ).detect_all()
            structure_events = BOSDetector(
                self.df, swing_length=self.bos_swing_length,
                internal_length=self.bos_internal_length, show_internal=True,
                swing_tol_atr=self.bos_swing_tol_atr, break_on_wick=True,
            ).detect_all()
            _h = self.df["high"].values
            _l = self.df["low"].values
            mapped = [
                x for x in mapped
                if self._mother_high_completed(x, _h, _l)
            ]
            mapped = self._select_latest_h4_idm_per_bias(
                mapped, external_events, structure_events
            )
        return self._drop_shifted_idms(self._drop_locked_idms(mapped))

    def _drop_shifted_idms(
        self, idms: List[LuapSMCLevel]
    ) -> List[LuapSMCLevel]:
        """Drop IDMs superseded by a newer pullback (Part 3 shifting).

        A newer same-direction IDM confirmed before the older IDM is
        mitigated replaces it: the older ray must not stretch across later
        structure levels. E.g. M45 IDM_LOW 3726.355 (formed 318, confirmed
        344) was superseded by IDM_LOW 3769.316 (confirmed 435) long before
        its mitigation at 440, yet its ray crossed CHOCH 3637@328,
        CHOCH 3801@435 and BOS 3823@442. An IDM mitigated before the newer
        IDM confirms is kept (its mitigation already happened). H1/H4
        chains contain no shifted IDMs under this rule.
        """
        if len(idms) < 2:
            return idms
        high = self.df["high"].values
        low = self.df["low"].values

        def located(idm):
            available = (idm.confirm_index if idm.confirm_index is not None
                         else idm.formation_index)
            mitigation = None
            for k in range(_mitigation_search_from(idm), len(high)):
                if idm.direction == LuapDirection.BULLISH and low[k] < idm.price:
                    mitigation = k
                    break
                if idm.direction == LuapDirection.BEARISH and high[k] > idm.price:
                    mitigation = k
                    break
            return available, mitigation

        located_idms = [(idm, *located(idm)) for idm in idms]
        kept: List[LuapSMCLevel] = []
        for idm, _avail, mitigation in located_idms:
            # A newer IDM supersedes only from a LATER pullback: it must
            # form at/after the older IDM's confirmation (its pullback
            # completed). A later swing inside the same pullback (e.g.
            # M30 4101.23 form@900 inside 4084.30's pullback conf@901)
            # does not shift out the deeper pullback extreme.
            shifted = any(
                other is not idm
                and other.direction == idm.direction
                and other.formation_index > idm.formation_index
                and other.formation_index > _avail
                and (mitigation is None or other_avail < mitigation)
                for other, other_avail, _other_mit in located_idms
            )
            if not shifted:
                kept.append(idm)
        return kept

    def _mother_high_completed(self, idm, high, low) -> bool:
        """Bullish pullback completion vs Mother (Part 1): the Mother
        high (highest-high bar in the prior 20 bars) must itself break
        before the IDM mitigates. E.g. M15 IDM_LOW 3726.36 form@250:
        Mother@239 H3766.40 breaks@319 > mit@260, so invalid — while
        IDM_LOW 3720.41 form@206 (Mother@205 comp@209 <= mit@261) is
        valid and must not be displaced by 3726 in per-leg selection.
        Applied before selection as well as in the lock filter."""
        if idm.direction != LuapDirection.BULLISH:
            return True
        if idm.rule not in ("bos", "ref_candle", "pre_break_sweep",
                            "two_candle"):
            return True
        f = idm.formation_index
        lo = max(0, f - 20)
        if f - lo < 1:
            return True
        mother = lo + int(high[lo:f].argmax())
        mit = None
        for k in range(_mitigation_search_from(idm), len(high)):
            if low[k] < idm.price:
                mit = k
                break
        if mit is None:
            return True
        comp = next(
            (k for k in range(mother + 1, len(high))
             if high[k] > high[mother]),
            None,
        )
        return comp is not None and comp <= mit

    def _drop_locked_idms(
        self, idms: List[LuapSMCLevel]
    ) -> List[LuapSMCLevel]:
        """Dealing-range lock, sequential by mitigation segment.

        Segments are bounded by emitted BOS/CHOCH breakout bars. An IDM
        belongs to the segment its MITIGATION falls in (mitigations, not
        formations, confirm swings): e.g. H1 IDM 3615.898 formed 268
        (27 Nov 15:00) but mitigates 288, so it prints from 268 and
        authorizes BOS 3704 in the COCH 3689 -> BOS 3704 segment. The
        lock is authorizer-anchored: in each segment, IDMs formed at or
        after the AUTHORIZER's mitigation (and not the authorizer
        itself) are dropped until the segment-ending breakout. The
        pass iterates (lock -> events -> new segment bars) until the
        event bars are stable, because suppressing an interim BOS
        (H1 BOS 3677, whose pivot formed after IDM 3615 mitigated)
        merges segments and re-anchors the lock on the range BOS
        (BOS 3704, gated by IDM 3615's mitigation 288 — which then
        locks out IDM 3645.125 formed 307). Raw engine breaks are NOT
        segment bounds: the BOS ending a range is often emitted only
        via the mitigated IDM itself (H4 BOS 3502 via IDM 3595.287).
        """
        if len(idms) < 2 or not self.flags["structure"]:
            return idms
        high = self.df["high"].values
        low = self.df["low"].values

        # External break bars bound the Mother search window: a Mother from
        # the previous leg (before the last in-window break) must not absorb
        # pullback extremes belonging to the current leg (e.g. M30 IDM_HIGH
        # 3797.94 form@1789: prior-30 lowest low is 3748.58@1759, before
        # BOS 3778@1764; the current leg's Mother is 3752.90@1783).
        _external_breaks = sorted(
            e.break_index for e in BOSDetector(
                self.df, swing_length=self.bos_swing_length,
                internal_length=self.bos_internal_length,
                show_internal=False, swing_tol_atr=self.bos_swing_tol_atr,
                break_on_wick=True,
            ).detect_all()
        )

        def _bf_pullback_started(idm) -> bool:
            """Part-1 RULE-05 start check for BOS-family bullish IDMs:
            a bullish pullback only starts when price breaks the Mother
            candle's low. Mother = highest-high bar in the 30 bars
            before formation; if no bar after it up to formation trades
            below Mother.low, the pullback never started and the IDM is
            invalid (e.g. IDM_LOW 3637.553 on H4/H2 — Mother@455/412
            low 3630.381 never broken by bars 456-458/413-418)."""
            if idm.rule != "bos":
                return True
            f = idm.formation_index
            lo = max(0, f - 30)
            _last_break = max(
                (b for b in _external_breaks if b < f), default=None,
            )
            if _last_break is not None:
                lo = max(lo, _last_break + 1)
            if f - lo < 2:
                return True
            if idm.direction == LuapDirection.BULLISH:
                mother = lo + int(high[lo:f].argmax())
                if not any(low[k] < low[mother]
                           for k in range(mother + 1, f + 1)):
                    return False
                # IDM price must be the pullback's deepest low (Part 1
                # swing-point anchor), not a later higher swing low —
                # e.g. H2 IDM_LOW 4100.36: deepest low is 4084.30@207.
                return abs(float(low[mother:f + 1].min())
                           - float(idm.price)) < 0.01
            mother = lo + int(low[lo:f].argmin())
            if not any(high[k] > high[mother]
                       for k in range(mother + 1, f + 1)):
                return False
            # Bearish mirror: IDM price must be the pullback's highest
            # high, not a later lower swing high — e.g. M30 IDM_HIGH
            # 3687.25: pullback high is 3693.78@62.
            return abs(float(high[mother:f + 1].max())
                       - float(idm.price)) < 0.01

        idms = [x for x in idms if _bf_pullback_started(x)]

        idms = [x for x in idms if self._mother_high_completed(x, high, low)]

        if len(idms) < 2:
            return idms

        def mitigation_of(idm):
            for k in range(_mitigation_search_from(idm), len(high)):
                if idm.direction == LuapDirection.BULLISH and low[k] < idm.price:
                    return k
                if idm.direction == LuapDirection.BEARISH and high[k] > idm.price:
                    return k
            return None

        mitigations = {id(idm): mitigation_of(idm) for idm in idms}

        def event_bars(levels):
            evs = self._detect_bos_events(idms=levels)
            return sorted(
                (e.confirm_index if e.confirm_index is not None
                 else e.break_index)
                for e in evs
            )

        def _events_with_bars(levels):
            evs = self._detect_bos_events(idms=levels)
            evs = sorted(
                evs,
                key=lambda e: (e.confirm_index if e.confirm_index is not None
                               else e.break_index),
            )
            bars = [
                (e.confirm_index if e.confirm_index is not None
                 else e.break_index)
                for e in evs
            ]
            seg_lock: Dict[int, Tuple[int, LuapDirection]] = {}
            for idx, e in enumerate(evs):
                if e.forming_candle_indices and len(e.forming_candle_indices) >= 3:
                    if e.level_type == LuapLevelType.CHOCH:
                        expected = (
                            LuapDirection.BEARISH
                            if e.direction == LuapDirection.BULLISH
                            else LuapDirection.BULLISH
                        )
                    else:
                        expected = e.direction
                    seg_lock[idx] = (e.forming_candle_indices[-1], expected)
            return bars, seg_lock

        bars, seg_lock = _events_with_bars(idms)
        kept = list(idms)
        for _ in range(3):
            # Open segment (no breakout yet): the first-formed IDM whose
            # mitigation falls in the open segment (already pullback-start
            # validated above) prints and locks later formations whose
            # mitigation differs, until a breakout — e.g. H1 IDM_LOW
            # 3717.576 form@454 (09 Dec 19:00, mit@475) locks out IDM
            # 3767.17 form@471 mit@472. On H4 the trigger is 3717.576
            # form@487 mit@493 (3637.553 already filtered above).
            last_bar = bars[-1] if bars else -1
            open_candidates = [
                idm for idm in idms
                if mitigations[id(idm)] is not None
                and mitigations[id(idm)] > last_bar
            ]
            open_trigger = None
            if open_candidates:
                open_trigger = min(
                    open_candidates, key=lambda x: x.formation_index
                )
            open_trigger_form = (
                open_trigger.formation_index if open_trigger else None
            )
            open_trigger_mit = (
                mitigations[id(open_trigger)] if open_trigger else None
            )
            open_first = None
            if open_trigger is None:
                for idm in idms:
                    mit = mitigations[id(idm)]
                    if mit is None:
                        continue
                    if bisect_left(bars, mit) >= len(bars):
                        if open_first is None or mit < open_first:
                            open_first = mit
            new_kept: List[LuapSMCLevel] = []
            for idm in sorted(idms, key=lambda x: x.formation_index):
                mit = mitigations[id(idm)]
                if mit is not None:
                    # Formed on the segment's own breakout bar, in the
                    # authorizer's direction, at/after its mitigation:
                    # locked out (e.g. D1 IDM_HIGH 4355.43 form@23 ==
                    # BOS 4282 break bar, authorizer 4472 mit@14).
                    fseg = bisect_left(bars, idm.formation_index)
                    if fseg < len(bars) and idm.formation_index == bars[fseg]:
                        fl = seg_lock.get(fseg)
                        if (fl is not None
                                and idm.direction == fl[1]
                                and idm.formation_index >= fl[0]
                                and mit != fl[0]):
                            continue
                    seg = bisect_left(bars, mit)
                    if seg < len(bars):
                        _fl = seg_lock.get(seg)
                        lock_mit = _fl[0] if _fl else None
                        if (lock_mit is not None
                                and idm.formation_index >= lock_mit
                                and mit != lock_mit):
                            continue
                    elif open_trigger_form is not None:
                        if (idm.formation_index > open_trigger_form
                                and mit != open_trigger_mit):
                            continue
                    elif (open_first is not None
                            and idm.formation_index >= open_first
                            and mit != open_first):
                        continue
                else:
                    seg = bisect_left(bars, idm.formation_index)
                    if seg >= len(bars) and open_trigger_form is not None:
                        if idm.formation_index > open_trigger_form:
                            continue
                    else:
                        _fl = seg_lock.get(seg) if seg < len(bars) else None
                        lock_mit = (_fl[0] if _fl else None) \
                            if seg < len(bars) else open_first
                        if (lock_mit is not None
                                and idm.formation_index >= lock_mit):
                            continue
                new_kept.append(idm)
            kept = new_kept
            new_bars, new_seg_lock = _events_with_bars(kept)
            if new_bars == bars:
                break
            bars, seg_lock = new_bars, new_seg_lock
        return kept

    @staticmethod
    def _select_latest_h4_idm_per_bias(
        levels: List[LuapSMCLevel], external_events, structure_events,
    ) -> List[LuapSMCLevel]:
        """Keep one active IDM sequence per structure leg.

        A newer valid pullback replaces the current IDM until that IDM is
        mitigated. Once swept or body-broken, lock the dealing range: later
        pullbacks cannot create another IDM until the next external in-bias BOS
        starts a new range. Internal breaks do not unlock IDM tracking.
        Confirmation time, rather than the pullback's wick location, determines
        which range owns the IDM.
        """
        external = sorted(external_events, key=lambda item: item.break_index)
        # Raw CHoCH candidates that break an IDM's own level are IDM
        # mitigations, not Luap structure events (see LuapStructureDetector),
        # so they must not flip the bias segment used here.
        idm_points = {
            (lv.formation_index, round(float(lv.price), 6))
            for lv in levels
            if lv.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH)
        }

        def _is_self_idm_break(event) -> bool:
            return (event.extreme_index, round(float(event.price), 6)) in idm_points

        by_leg: Dict[Tuple[int, LuapLevelType], List[LuapSMCLevel]] = {}
        for level in levels:
            confirmed_at = (level.confirm_index if level.confirm_index is not None
                            else level.formation_index)
            expected = (BOSDirection.BULLISH
                        if level.direction == LuapDirection.BULLISH
                        else BOSDirection.BEARISH)
            ext_segment = sum(
                event.break_index <= confirmed_at for event in external
            )
            last_external_choch = next((event for event in reversed(external)
                                        if event.break_index <= confirmed_at
                                        and event.is_choch
                                        and event.direction == expected
                                        and not _is_self_idm_break(event)), None)
            anchor_bos = next((event for event in reversed(external)
                               if event.break_index <= confirmed_at
                               and event.direction == expected
                               and not event.is_choch
                               and (last_external_choch is None
                                    or event.break_index > last_external_choch.break_index)),
                              None)
            # Drop only pullbacks *formed before* a major reversal: they belong
            # to the pre-reversal bias (e.g. Nov 15 highs beside a Nov 17
            # pullback). A pullback formed after the reversal is the new leg's
            # IDM and may itself authorize the next in-bias BOS, even though
            # no in-bias BOS has printed yet (e.g. H4 IDM 3595.287 formed after
            # the raw 4026.709 CHoCH, mitigated at 411, authorizing BOS
            # 3502.662 at 425).
            if (last_external_choch is not None and anchor_bos is None
                    and level.formation_index < last_external_choch.break_index):
                continue
            segment = anchor_bos.break_index if anchor_bos is not None else -1
            key = (ext_segment * (len(external) + 1) + segment,
                   level.level_type)
            by_leg.setdefault(key, []).append(level)

        selected: List[LuapSMCLevel] = []
        for candidates in by_leg.values():
            candidates.sort(key=lambda level: (
                level.formation_index,
                level.confirm_index if level.confirm_index is not None
                else level.formation_index,
            ))
            current = None
            for candidate in candidates:
                if current is not None and current.end_kind in {"swept", "broken"}:
                    resolved_at = (current.end_index
                                   if current.end_index is not None
                                   else current.confirm_index
                                   if current.confirm_index is not None
                                   else current.formation_index)
                    candidate_at = (candidate.confirm_index
                                    if candidate.confirm_index is not None
                                    else candidate.formation_index)
                    # A candidate confirmed on the same bar as the prior IDM's
                    # mitigation can replace it before the sweep is evaluated.
                    if resolved_at < candidate_at:
                        # A later candidate that itself resolves (swept/
                        # broken) starts a fresh pullback in the same leg:
                        # keep the resolved IDM and continue with the new
                        # candidate instead of locking the whole leg out
                        # (e.g. M30 IDM 4026.11 resolved@379, then 4004.22
                        # resolves@409 authorizing BOS 3975; M30 4122.25
                        # resolved@780, then 4084.30 resolves@926).
                        # A candidate that never resolves stays locked out.
                        if candidate.end_index is None:
                            break
                        selected.append(current)
                        current = None
                # Within the same pullback (candidate formed before the
                # current IDM confirms), keep the deeper extreme — a
                # later higher low / lower high inside the same pullback
                # does not replace it (e.g. M30 4112.81@893 and 4100.36@897
                # inside 4084.30's pullback window form@876 conf@900).
                if current is not None:
                    _cur_at = (current.confirm_index
                               if current.confirm_index is not None
                               else current.formation_index)
                    if candidate.formation_index <= _cur_at and (
                            (candidate.level_type == LuapLevelType.IDM_LOW
                             and candidate.price >= current.price)
                            or (candidate.level_type == LuapLevelType.IDM_HIGH
                                and candidate.price <= current.price)):
                        continue
                current = candidate
            if current is not None:
                selected.append(current)

        return sorted(selected, key=lambda level: level.formation_index)

    def _h4_mitigated_countertrend_idms(
        self, structure_events, external_events,
    ) -> List[LuapSMCLevel]:
        """Turn a taken countertrend CHoCH swing into a mitigated Luap IDM.

        On the H4 chart an opposing internal CHoCH takes the pullback swing's
        liquidity. Count its wick/body break as mitigation, then require price
        to produce another structure break in the external bias before the
        IDM is accepted.
        """
        if not external_events:
            return []
        external = sorted(external_events, key=lambda item: item.break_index)
        ordered = sorted(structure_events, key=lambda item: item.break_index)
        result_by_leg: Dict[Tuple[int, int, LuapLevelType], LuapSMCLevel] = {}
        for event in ordered:
            if not event.internal or not event.is_choch:
                continue
            bias_event = next((item for item in reversed(external)
                               if item.break_index < event.break_index), None)
            if bias_event is None or bias_event.direction == event.direction:
                continue
            continuation = next((item for item in ordered
                                 if item.break_index > event.break_index
                                 and item.direction == bias_event.direction), None)
            next_external = next((item for item in external
                                  if item.break_index > bias_event.break_index), None)
            if continuation is None:
                continue
            if next_external is not None:
                opposing_external = next((item for item in external
                                          if item.break_index > bias_event.break_index
                                          and item.direction != bias_event.direction), None)
                if (opposing_external is not None
                        and continuation.break_index >= opposing_external.break_index):
                    continue

            bearish_bias = bias_event.direction == BOSDirection.BEARISH
            level_type = (LuapLevelType.IDM_HIGH if bearish_bias
                          else LuapLevelType.IDM_LOW)
            direction = (LuapDirection.BEARISH if bearish_bias
                         else LuapDirection.BULLISH)
            level = LuapSMCLevel(
                level_type=level_type,
                direction=direction,
                price=float(event.price),
                time=_bar_time(self.df, event.extreme_index),
                formation_index=event.extreme_index,
                confirm_index=event.break_index,
                end_index=event.break_index,
                end_kind="swept",
                state="SWEPT",
                sub_type="mitigated_pullback",
                rule="luap_pullback",
                forming_candle_indices=[event.extreme_index, event.break_index,
                                        continuation.break_index],
                label=f"{level_type.value.upper()} ({direction.value.upper()})",
                desc=(f"IDM: {level_type.value.upper()} {direction.value.upper()} "
                      "mitigated by countertrend CHoCH before continuation"),
            )
            bias_segment = sum(
                item.break_index <= event.break_index for item in external
            )
            anchor_bos = next((item for item in reversed(ordered)
                               if item.break_index < event.break_index
                               and item.direction == bias_event.direction
                               and not item.is_choch), None)
            leg_anchor = anchor_bos.break_index if anchor_bos else bias_event.break_index
            key = (bias_segment, leg_anchor, level_type)
            previous = result_by_leg.get(key)
            if previous is None or event.break_index > previous.end_index:
                result_by_leg[key] = level
        return sorted(result_by_leg.values(), key=lambda item: item.formation_index)

    def _detect_bos_events(
        self, idms: Optional[List[LuapSMCLevel]] = None,
    ) -> List[LuapSMCLevel]:
        """Map only external structure breaks licensed by an IDM mitigation."""
        if not self.flags["structure"] or len(self.df) < 2:
            return []
        if idms is None:
            idms = self._detect_idm_levels()
        return LuapStructureDetector(
            self.df,
            idms=idms,
            swing_length=self.bos_swing_length,
            internal_length=self.bos_internal_length,
            swing_tol_atr=self.bos_swing_tol_atr,
            # Shared across timeframes: H4 (ref-candle) and H1 (pre-break)
            # spokes both lose confirmed swings in the swing engine.
            synthesize_confirmed_swings=True,
        ).detect()

    def _drop_duplicate_overlap_idms(
        self, idms: List[LuapSMCLevel], bos_events: List[LuapSMCLevel],
    ) -> List[LuapSMCLevel]:
        """Drop an IDM duplicating an emitted BOS/CHOCH level.

        When an IDM's price is within the swing tolerance (0.05·ATR at the
        event's swing bar) of an emitted BOS/CHOCH swing price, their rays
        overlap in time, and the IDM did not authorize that event, the IDM
        is the same swing double-drawn (different swing lengths pick
        adjacent taps of one swing low/high) — show the BOS/CHOCH only.
        E.g. H1 IDM_LOW 3502.885 (form 163, mit 223) vs BOS 3502.662
        (swing 161, conf 223): diff 0.223, overlapping rays, and the IDM
        authorizes nothing (COCH 3689 uses IDM 3575 mit 232).
        """
        if not idms or not bos_events or len(self.df) < 2:
            return idms
        high = self.df["high"].values
        low = self.df["low"].values
        atr = BOSDetector(self.df, atr_period=14)._atr
        kept: List[LuapSMCLevel] = []
        for idm in idms:
            mitigation = None
            for k in range(_mitigation_search_from(idm), len(high)):
                if idm.direction == LuapDirection.BULLISH and low[k] < idm.price:
                    mitigation = k
                    break
                if idm.direction == LuapDirection.BEARISH and high[k] > idm.price:
                    mitigation = k
                    break
            idm_end = mitigation if mitigation is not None else len(high) - 1
            duplicate = False
            for ev in bos_events:
                if abs(idm.price - ev.price) > 0.05 * atr[ev.formation_index]:
                    continue
                if idm_end < ev.formation_index or ev.confirm_index < idm.formation_index:
                    continue
                ev_mitigation = (
                    ev.forming_candle_indices[-1]
                    if len(ev.forming_candle_indices) >= 3 else None
                )
                if mitigation is not None and ev_mitigation == mitigation:
                    continue  # this IDM authorized the event — keep it
                duplicate = True
                break
            if not duplicate:
                kept.append(idm)
        return kept

    def detect_all(self) -> List[LuapSMCLevel]:
        df = self.df
        # The generic swing detector supplies candidates; Luap structure
        # accepts them only after the current leg's IDM has been mitigated.
        idms = self._detect_idm_levels()
        bos_events = self._detect_bos_events(idms=idms)
        orderflows: List[LuapSMCLevel] = []
        if self.flags["orderflow"]:
            orderflows = LuapOrderFlowDetector(df, bos_events=bos_events).detect()

        orderblocks: List[LuapSMCLevel] = []
        if self.flags["orderblock"]:
            orderblocks = LuapOrderBlockDetector(df, orderflows=orderflows).detect()

        tiered_idms = (
            LuapMajorMinorIDMDetector(df, idms=idms, bos_events=bos_events).detect()
            if self.flags["major_minor"] else list(idms)
        )
        tiered_idms = self._drop_duplicate_overlap_idms(tiered_idms, bos_events)

        # Unified pass gate, final check: every emitted BOS/CHOCH must be
        # tied to a mitigation of an IDM that survived the dealing-range
        # lock and is present in the final IDM set. An event whose
        # authorizing IDM was filtered out downstream is dropped here
        # rather than printed untied.
        _h = df["high"].values
        _l = df["low"].values
        _mit_cache: Dict[int, Optional[int]] = {}

        def _mitigation_of(lv) -> Optional[int]:
            key = id(lv)
            if key not in _mit_cache:
                found = None
                for k in range(_mitigation_search_from(lv), len(_h)):
                    if lv.direction == LuapDirection.BULLISH and _l[k] < lv.price:
                        found = k
                        break
                    if lv.direction == LuapDirection.BEARISH and _h[k] > lv.price:
                        found = k
                        break
                _mit_cache[key] = found
            return _mit_cache[key]

        def _authorizes(idm, event) -> bool:
            # Mitigation-bar match only (mirrors _drop_duplicate_overlap_idms):
            # a CHOCH's authorizing IDM can be opposite-direction (bullish
            # COCH 3689 via bearish IDM 3540 mitigated 228), so direction
            # equality must not be required here.
            if not event.forming_candle_indices or len(event.forming_candle_indices) < 3:
                return False
            return _mitigation_of(idm) == event.forming_candle_indices[-1]

        authorizer_ids = {
            id(idm) for idm in tiered_idms
            if any(_authorizes(idm, ev) for ev in bos_events)
        }
        bos_events = [
            ev for ev in bos_events
            if any(_authorizes(idm, ev) for idm in tiered_idms)
        ]

        # Sequential dealing-range verification: segments are bounded by
        # emitted BOS/CHOCH breakouts. Step 1 get the dealing range,
        # step 2 wait for an IDM inside it to mitigate (that mitigation
        # confirms the opposite swing), step 3 wait for the BOS/CHOCH
        # breakout from that swing. In a resolved segment only the IDM
        # that completed the whole chain (the authorizer) is valid;
        # every other IDM in that segment is invalid scatter and is not
        # printed. IDMs in the still-open final segment — formed after
        # the last breakout, or mitigated after it and awaiting their
        # breakout — are pending verification and stay.
        if bos_events:
            last_bar = max(
                (ev.confirm_index if ev.confirm_index is not None
                 else ev.formation_index)
                for ev in bos_events
            )

            def _pending(idm) -> bool:
                if idm.formation_index > last_bar:
                    return True
                mit = _mitigation_of(idm)
                return mit is not None and mit > last_bar

            # A pending BOS-family IDM that authorized nothing is not
            # printed: without a completed breakout it has no verified
            # Part-1 pullback behind it (e.g. H4 IDM_LOW 3637.553 — its
            # pullback never broke the mother low 3630.381@455, so the
            # pullback never started per RULE-05). Ref-candle pending
            # IDMs carry a verified pullback and stay.
            tiered_idms = [
                idm for idm in tiered_idms
                if id(idm) in authorizer_ids
                or (_pending(idm)
                    and not (self.idm_combined_union
                             and idm.rule != "ref_candle"
                             and idm.direction == LuapDirection.BEARISH))
            ]
            # Open segment: only the first-mitigated pending IDM prints;
            # later pending formations are locked out until a breakout
            # (e.g. M15 3653.59 mit@728 behind 3717.58 mit@691).
            _pend = [
                idm for idm in tiered_idms if id(idm) not in authorizer_ids
            ]
            if len(_pend) > 1:
                _first = min(
                    _pend,
                    key=lambda x: (
                        _mitigation_of(x) is None,
                        _mitigation_of(x) or 0,
                        x.formation_index,
                    ),
                )
                tiered_idms = [
                    idm for idm in tiered_idms
                    if id(idm) in authorizer_ids or id(idm) == id(_first)
                ]

        # Only these Luap annotations are returned: IDM, external BOS/CHoCH,
        # and OrderFlow/OrderBlock POIs. No range or swing labels.
        allowed_types = {
            LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH,
            LuapLevelType.BOS, LuapLevelType.CHOCH,
            LuapLevelType.ORDERFLOW, LuapLevelType.ORDERBLOCK,
        }
        all_levels = [
            lv for lv in (*tiered_idms, *bos_events, *orderflows, *orderblocks)
            if lv.level_type in allowed_types
            and not (
                lv.level_type in (LuapLevelType.IDM_LOW, LuapLevelType.IDM_HIGH)
                and lv.end_kind == "broken"
                and id(lv) not in authorizer_ids
                and not self.idm_ref_candle_only
                and not (self.idm_combined_union and lv.rule == "ref_candle")
                # A still-pending IDM in the open segment prints even when
                # its surviving copy is BOS-family (e.g. M30 IDM_LOW
                # 3717.58 form@1902 09 Dec 19:00 after BOS 3822.94).
                and not (bos_events and _pending(lv))
            )
        ]

        seen = set()
        deduped: List[LuapSMCLevel] = []
        for lv in all_levels:
            key = (lv.level_type.value, lv.direction.value, lv.formation_index)
            if key not in seen:
                seen.add(key)
                deduped.append(lv)
        deduped.sort(key=lambda lv: (lv.formation_index, lv.level_type.value))
        return deduped
