"""Tests of the undo plans the service keeps as shown: how many, and how long."""

from lamplighter.app.link.shown_plans import SHOWN_PLAN_S, SHOWN_PLANS_KEPT, ShownPlans
from lamplighter.core import UndoPlan, UndoScope, plan_hash
from tests.fake_clock import FakeClock

SESSION = "sess-a"


def _plan(run: int, session_id: str = SESSION) -> UndoPlan:
    scope = UndoScope(run=run, and_later=False, effect_id=None)
    return UndoPlan(session_id=session_id, scope=scope, items=())


def test_a_kept_plan_is_found_by_its_hash_for_its_own_session() -> None:
    shown = ShownPlans(FakeClock())
    plan = _plan(1)
    kept = shown.keep(plan)
    assert kept == plan_hash(plan)
    assert shown.find(SESSION, kept) == plan
    assert shown.find("sess-b", kept) is None
    assert shown.find(SESSION, plan_hash(_plan(2))) is None


def test_a_plan_is_kept_ten_minutes_and_no_longer() -> None:
    clock = FakeClock()
    shown = ShownPlans(clock)
    kept = shown.keep(_plan(1))
    clock.seconds += SHOWN_PLAN_S
    assert shown.find(SESSION, kept) is not None
    clock.seconds += 0.001
    assert shown.find(SESSION, kept) is None


def test_past_sixteen_plans_the_oldest_is_dropped() -> None:
    clock = FakeClock()
    shown = ShownPlans(clock)
    hashes = [shown.keep(_plan(run)) for run in range(1, SHOWN_PLANS_KEPT + 2)]
    assert shown.find(SESSION, hashes[0]) is None
    assert all(shown.find(SESSION, kept) for kept in hashes[1:])


def test_a_plan_shown_again_is_kept_as_the_newest() -> None:
    clock = FakeClock()
    shown = ShownPlans(clock)
    first = shown.keep(_plan(1))
    clock.seconds += SHOWN_PLAN_S - 1
    for run in range(2, SHOWN_PLANS_KEPT + 1):
        shown.keep(_plan(run))
    assert shown.keep(_plan(1)) == first
    # Shown again, it outlives its first ten minutes, and the next plan
    # past sixteen drops plan 2, now the oldest, in its place.
    clock.seconds += 2
    assert shown.find(SESSION, first) is not None
    shown.keep(_plan(SHOWN_PLANS_KEPT + 1))
    assert shown.find(SESSION, first) is not None
    assert shown.find(SESSION, plan_hash(_plan(2))) is None
