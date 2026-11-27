"""Tests for the durable context store (spec phase 0 acceptance criteria).

Round-trip, atomic persistence, caps, expiries, dedupe and the leash. Plus the
structural guard: the store holds intent and metadata, never detector output.
"""
import json
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from agentic import store as store_mod
from agentic.models import StoreState, SubscriptionKind, SubscriptionState
from agentic.store import (
    DEFAULT_STATE_DIR,
    CapExceeded,
    ContextStore,
    LeashExceeded,
    StoreError,
)

ROOT_FIELDS = {
    "version",
    "symbol",
    "created_at",
    "updated_at",
    "view",
    "subscriptions",
    "thesis",
    "turns",
    "proposals",
    "budget",
    "agent",
    "drawings",
}


class FakeClock:
    def __init__(self, start: str = "2026-10-17T06:00:00+00:00"):
        self.now = datetime.fromisoformat(start)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kw) -> datetime:
        self.now = self.now + timedelta(**kw)
        return self.now


def _store(tmp_path=None, clock=None) -> ContextStore:
    state_dir = str(tmp_path) if tmp_path is not None else None
    return ContextStore("XAUUSDm", state_dir=state_dir, clock=clock or FakeClock())


# --------------------------------------------------------------------------- #
# persistence
# --------------------------------------------------------------------------- #

def test_round_trips_through_json(tmp_path):
    store = _store(tmp_path)
    store.set_view(timeframe="H2", bars=50)
    store.add_subscription("pin", params={"family": "fvg", "timeframe": "H2", "price": 4152.86})
    store.add_subscription("watch", "price_crosses", {"price": 4160.0})
    store.set_thesis(bias="bullish", storyline="continuation", invalidation="below 4130")
    store.add_proposal(bias="bullish", entry=4152.0, sl=4140.0, tp=4180.0)
    store.record_turn("boot")

    raw = store.to_dict()
    assert json.loads(json.dumps(raw)) == raw  # every value is JSON-safe
    assert StoreState.from_dict(raw).to_dict() == raw


def test_saves_and_reloads_atomically(tmp_path):
    store = _store(tmp_path)
    store.set_view(timeframe="H2", bars=50)
    store.add_subscription("pin", params={"family": "fvg", "timeframe": "H2", "price": 4152.86})
    path = store.save()
    assert Path(path).name == "XAUUSDm.json"
    assert not Path(path + ".tmp").exists()

    again = ContextStore.load("XAUUSDm", state_dir=str(tmp_path))
    assert again.to_dict() == store.to_dict()


def test_concurrent_saves_never_corrupt_the_file(tmp_path):
    """Two threads saving the same store must not interleave into bad JSON.

    The watchdog thread and a request thread can both persist the same store; a
    shared ``path + '.tmp'`` let their writes mix and published a corrupt file.
    """
    store = _store(tmp_path)
    errors = []

    def writer(n):
        try:
            for _ in range(25):
                store.set_view(bars=30 + n, timeframe="M15")
                store.save()
        except Exception as exc:  # pragma: no cover — the assertion below is the point
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors
    with open(store.path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)  # a corrupt/interleaved file fails here
    assert raw["symbol"] == "XAUUSDm"
    # every per-thread temp file was cleaned up (none linger)
    assert [p for p in Path(tmp_path).iterdir() if p.name.endswith(".tmp")] == []


def test_load_or_new_starts_fresh_when_absent(tmp_path):
    fresh = ContextStore.load_or_new("XAUUSDm", state_dir=str(tmp_path))
    assert fresh.data.symbol == "XAUUSDm"
    assert fresh.data.subscriptions == []


def test_default_state_dir_is_inside_the_package():
    assert DEFAULT_STATE_DIR.endswith("state")
    assert Path(DEFAULT_STATE_DIR).parent.name == "agentic"


def test_store_holds_intent_not_detector_output(tmp_path):
    """Guard for P1: levels are recomputed by the feed, never stored here."""
    assert set(_store(tmp_path).to_dict()) == ROOT_FIELDS


def test_missing_symbol_is_rejected():
    with pytest.raises(StoreError) as exc:
        ContextStore("   ")
    assert exc.value.reason == "missing_symbol"


# --------------------------------------------------------------------------- #
# caps and expiries
# --------------------------------------------------------------------------- #

def test_pins_are_capped(tmp_path):
    store = _store(tmp_path)
    for i in range(store_mod.MAX_PINS):
        _, created = store.add_subscription(
            "pin", params={"family": "fvg", "timeframe": "H2", "price": 4000.0 + i, "tolerance": 0.5}
        )
        assert created
    with pytest.raises(CapExceeded) as exc:
        store.add_subscription("pin", params={"family": "fvg", "timeframe": "H2", "price": 9999.0})
    assert exc.value.reason == "max_pins"


def test_open_subscriptions_are_capped(tmp_path):
    store = _store(tmp_path)
    for i in range(store_mod.MAX_OPEN_SUBSCRIPTIONS):
        store.add_subscription("watch", "price_crosses", {"price": 4100.0 + i})
    with pytest.raises(CapExceeded) as exc:
        store.add_subscription("watch", "price_crosses", {"price": 9999.0})
    assert exc.value.reason == "max_open_subscriptions"


def test_released_subscriptions_free_a_slot(tmp_path):
    store = _store(tmp_path)
    for i in range(store_mod.MAX_OPEN_SUBSCRIPTIONS):
        store.add_subscription("watch", "price_crosses", {"price": 4100.0 + i})
    first = store.open_subscriptions()[0]
    store.release_subscription(first.id)
    sub, created = store.add_subscription("watch", "price_crosses", {"price": 9999.0})
    assert created and sub.state is SubscriptionState.ARMED


def test_every_subscription_gets_an_expiry(tmp_path):
    store = _store(tmp_path)
    pin, _ = store.add_subscription("pin", params={"family": "fvg", "timeframe": "H2", "price": 4152.86})
    assert pin.expires_at - pin.starts_at == timedelta(hours=store_mod.PIN_TTL_DEFAULT_HOURS)

    watch, _ = store.add_subscription("watch", "price_crosses", {"price": 4160.0}, ttl_hours=1.5)
    assert watch.expires_at - watch.starts_at == timedelta(hours=1.5)


def test_ttl_must_be_positive_and_within_cap(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(StoreError) as exc:
        store.add_subscription("watch", "price_crosses", {"price": 1.0}, ttl_hours=0)
    assert exc.value.reason == "invalid_ttl"

    with pytest.raises(StoreError) as exc:
        store.add_subscription(
            "watch", "price_crosses", {"price": 2.0}, ttl_hours=store_mod.WATCH_TTL_MAX_HOURS + 1
        )
    assert exc.value.reason == "ttl_beyond_max"


def test_duplicate_subscriptions_dedupe(tmp_path):
    store = _store(tmp_path)
    first, created = store.add_subscription("watch", "price_crosses", {"price": 4160.0})
    second, created_again = store.add_subscription("watch", "price_crosses", {"price": 4160.0})
    assert created is True
    assert created_again is False
    assert second.id == first.id
    assert len(store.open_subscriptions()) == 1


def test_expire_due_retires_and_reports_once(tmp_path):
    clock = FakeClock()
    store = _store(tmp_path, clock)
    watch, _ = store.add_subscription("watch", "price_crosses", {"price": 4160.0}, ttl_hours=1)

    clock.advance(hours=2)
    expired = store.expire_due()
    assert [s.id for s in expired] == [watch.id]
    assert store.get_subscription(watch.id).state is SubscriptionState.EXPIRED
    assert store.expire_due() == []


def test_expired_subscription_cannot_be_released(tmp_path):
    clock = FakeClock()
    store = _store(tmp_path, clock)
    watch, _ = store.add_subscription("watch", "price_crosses", {"price": 4160.0}, ttl_hours=1)
    clock.advance(hours=2)
    store.expire_due()
    with pytest.raises(StoreError) as exc:
        store.release_subscription(watch.id)
    assert exc.value.reason == "not_releasable"


def test_one_shot_watch_retires_on_fire_but_repeating_stays_armed(tmp_path):
    store = _store(tmp_path)
    one_shot, _ = store.add_subscription("watch", "price_crosses", {"price": 4160.0})
    store.mark_fired(one_shot.id)
    assert store.get_subscription(one_shot.id).state is SubscriptionState.FIRED

    repeating, _ = store.add_subscription("watch", "bos_forms", {"timeframe": "M15"}, one_shot=False)
    store.mark_fired(repeating.id)
    refreshed = store.get_subscription(repeating.id)
    assert refreshed.state is SubscriptionState.ARMED
    assert refreshed.fire_count == 1


def test_mark_evaluated_advances_the_window_for_armed_subs(tmp_path):
    clock = FakeClock()
    store = _store(tmp_path, clock)
    created = clock()

    first, _ = store.add_subscription("watch", "price_crosses", {"price": 4160.0})
    second, _ = store.add_subscription("watch", "price_crosses", {"price": 4161.0})
    assert first.last_evaluated_at == created

    clock.advance(minutes=5)
    store.mark_evaluated(second.id)  # a single id is accepted
    assert store.get_subscription(second.id).last_evaluated_at == clock()
    assert store.get_subscription(first.id).last_evaluated_at == created

    clock.advance(minutes=5)
    store.mark_evaluated([first.id, second.id])  # an iterable of ids
    assert store.get_subscription(first.id).last_evaluated_at == clock()
    assert store.get_subscription(second.id).last_evaluated_at == clock()

    store.mark_evaluated("sub_nope")  # unknown ids are ignored, not an error


def test_mark_evaluated_leaves_a_fired_subscription_alone(tmp_path):
    clock = FakeClock()
    store = _store(tmp_path, clock)
    watch, _ = store.add_subscription("watch", "price_crosses", {"price": 4160.0})

    store.mark_fired(watch.id)
    fired_at = clock()
    clock.advance(hours=1)
    store.mark_evaluated(watch.id)

    marked = store.get_subscription(watch.id)
    assert marked.state is SubscriptionState.FIRED
    assert marked.last_evaluated_at == fired_at


def test_pin_starts_live_with_its_key(tmp_path):
    store = _store(tmp_path)
    key = "fvg:H2:bullish:4152.86:2026-10-16T14:00"
    pin, _ = store.add_subscription("pin", params={"level_key": key})
    assert pin.kind is SubscriptionKind.PIN
    assert pin.condition == "level_alive"
    assert pin.level_key == key
    assert pin.status.value == "live"


# --------------------------------------------------------------------------- #
# view
# --------------------------------------------------------------------------- #

def test_view_rejects_unknown_dials(tmp_path):
    with pytest.raises(StoreError) as exc:
        _store(tmp_path).set_view(colour="red")
    assert exc.value.reason == "unknown_view_field"


def test_view_validates_its_values(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(StoreError) as exc:
        store.set_view(timeframe="fifteen minutes")
    assert exc.value.reason == "invalid_timeframe"

    with pytest.raises(StoreError) as exc:
        store.set_view(layout="grid")
    assert exc.value.reason == "invalid_layout"

    with pytest.raises(StoreError) as exc:
        store.set_view(chart_type="heikin")
    assert exc.value.reason == "invalid_chart_type"

    with pytest.raises(StoreError) as exc:
        store.set_view(bars=5)
    assert exc.value.reason == "invalid_bars"

    with pytest.raises(StoreError) as exc:
        store.set_view(bars=181)  # a view is a screenshot; MAX_BARS is the ceiling
    assert exc.value.reason == "invalid_bars"


def test_view_accepts_a_derived_timeframe_and_coerces_enums(tmp_path):
    view = _store(tmp_path).set_view(
        timeframe="H2", chart_type="line", layout="split", panes=["H2", "M15"], bars=50
    )
    assert view.timeframe == "H2"
    assert view.chart_type.value == "line"
    assert view.layout.value == "split"
    assert view.panes == ["H2", "M15"]


def test_view_offset_is_accepted_and_validated(tmp_path):
    store = _store(tmp_path)
    assert store.set_view(offset=25).offset == 25
    assert store.set_view(offset=0).offset == 0
    with pytest.raises(StoreError) as exc:
        store.set_view(offset=-1)
    assert exc.value.reason == "invalid_offset"
    with pytest.raises(StoreError) as exc:
        store.set_view(offset="later")
    assert exc.value.reason == "invalid_offset"
    with pytest.raises(StoreError) as exc:
        store.set_view(offset=store_mod.MAX_OFFSET + 1)
    assert exc.value.reason == "invalid_offset"


def test_view_status_filter_defaults_to_fresh_ts_crt_and_is_validated(tmp_path):
    # Spec 2026-10-20 + amendment: the *default* perception hides dead levels
    # only for TS/CRT (via FRESH_ONLY_FAMILIES); "live" is strictly fresh
    # everywhere; "all" is the dead-history escape hatch.
    store = _store(tmp_path)
    assert store.data.view.status_filter == "default"
    assert store.set_view(status_filter="all").status_filter == "all"
    assert store.set_view(status_filter="LIVE").status_filter == "live"
    assert store.set_view(status_filter="Default").status_filter == "default"
    with pytest.raises(StoreError) as exc:
        store.set_view(status_filter="fresh")
    assert exc.value.reason == "invalid_status_filter"
    with pytest.raises(StoreError) as exc:
        store.set_view(status_filter="")
    assert exc.value.reason == "invalid_status_filter"


def test_split_requires_exactly_two_panes(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(StoreError) as exc:
        store.set_view(layout="split")
    assert exc.value.reason == "invalid_split"
    with pytest.raises(StoreError) as exc:
        store.set_view(layout="split", panes=["H2"])
    assert exc.value.reason == "invalid_split"
    with pytest.raises(StoreError) as exc:
        store.set_view(layout="split", panes=["H2", "M15", "M5"])
    assert exc.value.reason == "invalid_split"
    # and a rejected split leaves the view untouched
    assert store.data.view.layout.value == "single"

    view = store.set_view(layout="split", panes=["H2", "M15"])
    assert view.layout.value == "split"
    assert view.panes == ["H2", "M15"]


def test_view_syncs_timeframe_to_the_primary_pane(tmp_path):
    store = _store(tmp_path)
    # a bare panes change adopts panes[0] as the primary timeframe...
    view = store.set_view(panes=["H1", "M5"])
    assert view.timeframe == "H1"
    # ...but an explicitly supplied timeframe that disagrees with panes[0] is
    # refused, so the primary timeframe cannot silently diverge from the pane
    # it names.
    with pytest.raises(StoreError) as exc:
        store.set_view(timeframe="D1", panes=["M15", "M5"])
    assert exc.value.reason == "invalid_split"
    assert store.data.view.timeframe == "H1"  # refused: the view is untouched


def test_split_refuses_duplicate_timeframes(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(StoreError) as exc:
        store.set_view(layout="split", panes=["H2", "H2"])
    assert exc.value.reason == "invalid_split"
    assert "distinct" in str(exc.value)
    assert store.data.view.layout.value == "single"


def test_split_reasserts_the_primary_timeframe_on_every_mutation(tmp_path):
    """A bare dial change must not desync ``timeframe`` from ``panes[0]``."""
    store = _store(tmp_path)
    store.set_view(layout="split", panes=["H2", "M15"])
    assert store.data.view.timeframe == "H2"

    # a bare timeframe change is overridden by the primary pane...
    view = store.set_view(timeframe="M5")
    assert view.timeframe == "H2"
    assert view.panes == ["H2", "M15"]

    # ...and an unrelated dial keeps the sync too.
    assert store.set_view(bars=50).timeframe == "H2"


def test_view_symbol_defaults_to_the_store_symbol(tmp_path):
    assert _store(tmp_path).data.view.symbol == "XAUUSDm"


def test_the_default_view_families_are_not_every_detector():
    """The drift that lost the backtest's turns to a token cap.

    The view once defaulted to *every* detector family instead of the top-down
    set a strategy needs — a fresh M15/300-bar render measured 639 levels
    (≈49k tokens of manifest, re-sent every round) against ≈15k for the six.
    The active strategy (strategies/, STRATEGY_ACTIVE) runs on these six.
    """
    from agentic.models import DEFAULT_FAMILIES

    assert list(DEFAULT_FAMILIES) == ["crt", "bos", "fvg", "ob", "liquidity", "ts"]


def test_the_default_view_is_the_dashboards_crt_toggle():
    """The operator's screenshot IS the default boot render: CRT only.

    The dashboard opens with the CRT toggle on and every other family off —
    13 levels, every word readable. The agent's default view now does the
    same (``DEFAULT_VIEW_FAMILIES = ["crt"]``); the other families stay a
    ``set_view(families=...)`` call away, off but never gone.
    """
    from agentic.models import DEFAULT_FAMILIES, DEFAULT_VIEW_FAMILIES

    assert DEFAULT_VIEW_FAMILIES == ["crt"]
    assert DEFAULT_VIEW_FAMILIES != DEFAULT_FAMILIES
    assert "crt" in DEFAULT_FAMILIES


def test_view_rejects_a_foreign_symbol(tmp_path):
    """One store per symbol, so bias and pins cannot leak across instruments."""
    store = _store(tmp_path)
    assert store.set_view(symbol="XAUUSDm").symbol == "XAUUSDm"
    with pytest.raises(StoreError) as exc:
        store.set_view(symbol="EURUSDm")
    assert exc.value.reason == "symbol_mismatch"


def test_open_subscriptions_accepts_a_string_kind(tmp_path):
    store = _store(tmp_path)
    store.add_subscription("pin", params={"family": "fvg", "timeframe": "H2", "price": 4152.86})
    store.add_subscription("watch", "price_crosses", {"price": 4160.0})
    assert len(store.open_subscriptions("pin")) == 1
    assert len(store.open_subscriptions(SubscriptionKind.PIN)) == 1
    assert len(store.open_subscriptions()) == 2


# --------------------------------------------------------------------------- #
# thesis, proposals
# --------------------------------------------------------------------------- #

def test_thesis_validates_bias(tmp_path):
    store = _store(tmp_path)
    thesis = store.set_thesis(bias="bullish", storyline="sweep then continuation", confidence=0.6)
    assert thesis.bias == "bullish"
    assert thesis.confidence == 0.6
    with pytest.raises(StoreError) as exc:
        store.set_thesis(bias="moon")
    assert exc.value.reason == "invalid_bias"


def test_proposal_lifecycle(tmp_path):
    store = _store(tmp_path)
    proposal = store.add_proposal(
        bias="bullish",
        setup="sweep + choch",
        entry=4152.0,
        sl=4140.0,
        tp=4180.0,
        provenance=["fvg:H2:bullish:4152.86"],
    )
    assert proposal.status.value == "proposed"
    assert store.set_proposal_status(proposal.id, "invalidated").status.value == "invalidated"

    with pytest.raises(StoreError) as exc:
        store.set_proposal_status("prop_nope", "expired")
    assert exc.value.reason == "unknown_proposal"

    with pytest.raises(StoreError) as exc:
        store.set_proposal_status(proposal.id, "vibes")
    assert exc.value.reason == "invalid_status"


# --------------------------------------------------------------------------- #
# the leash
# --------------------------------------------------------------------------- #

def test_leash_enforces_the_minimum_turn_interval(tmp_path):
    clock = FakeClock()
    store = _store(tmp_path, clock)
    store.record_turn("boot")
    with pytest.raises(LeashExceeded) as exc:
        store.record_turn("fire")
    assert exc.value.reason == "min_turn_interval"

    clock.advance(seconds=store_mod.MIN_TURN_INTERVAL_S + 1)
    assert store.record_turn("fire").trigger.value == "fire"


def test_leash_caps_turns_per_hour(tmp_path):
    clock = FakeClock()
    store = _store(tmp_path, clock)
    for _ in range(store_mod.MAX_TURNS_PER_HOUR):
        store.record_turn("schedule")
        clock.advance(seconds=store_mod.MIN_TURN_INTERVAL_S + 1)
    with pytest.raises(LeashExceeded) as exc:
        store.record_turn("schedule")
    assert exc.value.reason == "max_turns_per_hour"


def test_leash_caps_daily_spend(tmp_path):
    clock = FakeClock()
    store = _store(tmp_path, clock)
    store.record_turn("schedule", cost_usd=store_mod.MAX_SPEND_PER_DAY_USD)
    clock.advance(seconds=store_mod.MIN_TURN_INTERVAL_S + 1)
    with pytest.raises(LeashExceeded) as exc:
        store.record_turn("schedule")
    assert exc.value.reason == "max_spend_per_day"


def test_injected_leash_limits_override_the_turn_caps(tmp_path):
    """The service layer retunes the turn-rate leash live; the store obeys.

    Same shape as ``AgentLoop(leash=…)``: the pure store takes a callable
    (``set_leash_limits``), ``config`` never enters this module. A lowered
    ``max_turns_per_hour`` binds even though the shipped constant allows more.
    """
    clock = FakeClock()
    store = _store(tmp_path, clock)
    store.set_leash_limits(lambda: {"max_turns_per_hour": 1, "min_turn_interval_s": 0})
    clock.advance(seconds=1)  # interval disabled (0): the second turn may start right after
    store.record_turn("schedule")
    with pytest.raises(LeashExceeded) as exc:
        store.record_turn("schedule")
    assert exc.value.reason == "max_turns_per_hour"
    assert "1" in str(exc.value)


def test_injected_leash_limits_raise_the_turn_caps(tmp_path):
    """A raised cap is honoured, not clamped to the shipped constant.

    The shipped minimum interval is MIN_TURN_INTERVAL_S (60s); an injected 5s
    shows as genuinely 5s — the second record_turn only needs 5 seconds of wait.
    And a quantity cap above the shipped value permits more turns.
    """
    clock = FakeClock()
    store = _store(tmp_path, clock)
    turns = store_mod.MAX_TURNS_PER_HOUR + 5
    store.set_leash_limits(lambda: {"min_turn_interval_s": 5, "max_turns_per_hour": turns + 10})
    for _ in range(turns):
        store.record_turn("schedule")
        clock.advance(seconds=5.5)
    record = store.record_turn("schedule")
    assert record.trigger.value == "schedule"


def test_missing_injected_leash_keys_fall_back_to_the_constants(tmp_path):
    """An injected dict without a requested key behaves exactly like none at all."""
    clock = FakeClock()
    store = _store(tmp_path, clock)
    store.set_leash_limits(lambda: {})  # a live reader that returned nothing
    store.record_turn("boot")
    with pytest.raises(LeashExceeded) as exc:
        store.record_turn("fire")
    assert exc.value.reason == "min_turn_interval"
    clock.advance(seconds=store_mod.MIN_TURN_INTERVAL_S + 1)
    clock.advance(seconds=store_mod.MIN_TURN_INTERVAL_S + 1)
    assert store.record_turn("schedule").trigger.value == "schedule"


def test_a_throwing_leash_injection_degrades_to_the_constants(tmp_path):
    """A broken injected callable cannot unbound the store — constants rule."""
    clock = FakeClock()
    store = _store(tmp_path, clock)

    def bad():
        raise RuntimeError("broken settings read")

    store.set_leash_limits(bad)
    store.record_turn("boot")
    with pytest.raises(LeashExceeded) as exc:
        store.record_turn("fire")
    assert exc.value.reason == "min_turn_interval"


def test_turn_record_bills_and_snapshots(tmp_path):
    store = _store(tmp_path)
    store.add_subscription("watch", "price_crosses", {"price": 4160.0})
    record = store.record_turn(
        "fire", trigger_detail="price_crosses fired at 4160.00", renders=2, tokens=1234, cost_usd=0.01
    )
    assert record.trigger.value == "fire"
    assert record.trigger_detail.startswith("price_crosses")
    assert len(record.subscriptions) == 1
    assert record.subscriptions[0]["condition"] == "price_crosses"

    budget = store.data.budget
    assert (budget.turns_today, budget.turns_this_hour) == (1, 1)
    assert budget.renders_today == 2
    assert round(budget.spend_usd_today, 4) == 0.01
    assert budget.last_turn_at is not None


def test_unknown_trigger_is_rejected(tmp_path):
    with pytest.raises(StoreError) as exc:
        _store(tmp_path).record_turn("because_i_felt_like_it")


# --------------------------------------------------------------------------- #
# drawings
# --------------------------------------------------------------------------- #

def _drawing(store, *, timeframe="H4", dtype="line", price=4100.0, t=1732000000, ttl=24.0):
    from agentic.models import Drawing
    points = [{"time": t, "price": price}, {"time": t + 900, "price": price + 5.0}] if dtype != "text" else [{"time": t, "price": price}]
    return Drawing(
        type=dtype, timeframe=timeframe, points=points,
        text="test ink" if dtype == "text" else "",
        style={"color": "#2563eb", "width": 2, "dash": True, "ttl_hours": ttl},
        reason="setup invalidation",
    )


def test_add_drawing_round_trips(tmp_path):
    store = _store(tmp_path)
    drawing = store.add_drawing(_drawing(store))
    assert drawing.id.startswith("dr_")
    assert drawing.type == "line"
    assert drawing.timeframe == "H4"
    assert drawing.created_at is not None
    assert drawing.expires_at is not None
    assert len(store.data.drawings) == 1


def test_drawing_cap_evicts_oldest(tmp_path):
    store = _store(tmp_path)
    for i in range(60):
        store.add_drawing(_drawing(store, price=4100.0 + i, t=float(1732000000 + i * 900)))
    assert len(store.data.drawings) == 50


def test_drawing_ttl_default_and_cap(tmp_path):
    store = _store(tmp_path)
    d = store.add_drawing(_drawing(store))
    assert d.expires_at - d.created_at == timedelta(hours=24.0)
    with pytest.raises(StoreError) as exc:
        store.add_drawing(_drawing(store, ttl=200.0))
    assert exc.value.reason == "ttl_beyond_max"


def test_drawing_dedupes_within_5_minutes(tmp_path):
    store = _store(tmp_path)
    first = store.add_drawing(_drawing(store))
    second = store.add_drawing(_drawing(store))
    assert first.id == second.id


def test_remove_drawing_by_id(tmp_path):
    store = _store(tmp_path)
    drawing = store.add_drawing(_drawing(store))
    removed = store.remove_drawing(drawing.id)
    assert removed.id == drawing.id
    assert len(store.data.drawings) == 0


def test_remove_unknown_drawing_raises(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(StoreError) as exc:
        store.remove_drawing("dr_nope")
    assert exc.value.reason == "unknown_drawing"


def test_clear_drawings(tmp_path):
    store = _store(tmp_path)
    store.add_drawing(_drawing(store, price=4100.0))
    store.add_drawing(_drawing(store, price=4200.0))
    assert store.clear_drawings() == 2
    assert len(store.data.drawings) == 0
    assert store.clear_drawings() == 0


def test_open_drawings_excludes_expired(tmp_path):
    store = _store(tmp_path)
    store.add_drawing(_drawing(store, ttl=0.01, price=4100.0))
    store._clock.now = store._clock() + timedelta(hours=1)
    assert len(store.open_drawings()) == 0
