"""Shrinking a failing plan, with a made-up run in place of the simulation."""

from tests.faults.plan import Fault, FaultPlan
from tests.sim.shrink import shrink

# More tries than any shrink below needs, so it runs to its end.
ENOUGH = 100


def _faults(count: int) -> tuple[Fault, ...]:
    return tuple(Fault("sleep", 100.0 * n, size=60.0) for n in range(count))


def test_a_plan_of_one_needed_fault_and_eight_others_shrinks_to_that_fault() -> None:
    faults = _faults(9)
    needed = faults[4]
    shrunk = shrink(FaultPlan(7, faults), lambda plan: needed in plan.faults, ENOUGH)
    assert shrunk == FaultPlan(7, (needed,))


def test_two_faults_needed_together_are_both_kept_in_order() -> None:
    faults = _faults(6)
    first, second = faults[1], faults[5]

    def fails(plan: FaultPlan) -> bool:
        return first in plan.faults and second in plan.faults

    assert shrink(FaultPlan(7, faults), fails, ENOUGH).faults == (first, second)


def test_each_try_is_one_fault_fewer_than_the_plan_it_shrinks() -> None:
    # Taking out one fault at a time is what makes the result 1-minimal: a
    # shrink that took out two would pass over a plan that needs either.
    # The last try is the plan with none, which shows the one left is needed.
    faults = _faults(3)
    tried: list[int] = []

    def fails(plan: FaultPlan) -> bool:
        tried.append(len(plan.faults))
        return faults[0] in plan.faults or faults[2] in plan.faults

    shrunk = shrink(FaultPlan(7, faults), fails, ENOUGH)
    assert len(shrunk.faults) == 1
    assert tried == [2, 1, 0]


def test_a_plan_that_fails_with_no_fault_shrinks_to_none() -> None:
    plan = FaultPlan(7, _faults(4))
    assert shrink(plan, lambda plan: True, ENOUGH) == FaultPlan(7, ())


def test_a_shrink_stops_at_its_last_try_with_the_last_plan_that_failed() -> None:
    # Only the last fault is needed, so each try takes out the first one
    # left. Four tries take out four, and the shrink stops there.
    faults = _faults(9)
    tried: list[FaultPlan] = []

    def fails(plan: FaultPlan) -> bool:
        tried.append(plan)
        return faults[-1] in plan.faults

    assert shrink(FaultPlan(7, faults), fails, 4) == FaultPlan(7, faults[4:])
    assert len(tried) == 4


def test_a_shrink_whose_tries_all_pass_gives_the_plan_it_was_given() -> None:
    # Every fault is needed, so no try fails: the plan stays whole, and the
    # shrink stops at its last try though a pass has faults left to try.
    plan = FaultPlan(7, _faults(9))
    tried: list[FaultPlan] = []

    def fails(fewer: FaultPlan) -> bool:
        tried.append(fewer)
        return fewer == plan

    assert shrink(plan, fails, 4) == plan
    assert len(tried) == 4
