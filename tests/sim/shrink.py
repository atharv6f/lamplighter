"""Shrinking a failing plan to the faults its failure needs."""

from collections.abc import Callable

from tests.faults.plan import FaultPlan


def shrink(plan: FaultPlan, fails: Callable[[FaultPlan], bool]) -> FaultPlan:
    """Take out the first fault whose loss keeps `fails` true, until none can go.

    The result is 1-minimal: taking out any one more fault makes the run
    pass. Each try calls `fails`, which runs the plan and its checker.
    """
    faults = plan.faults
    while True:
        fewer = (faults[:i] + faults[i + 1 :] for i in range(len(faults)))
        smaller = next((f for f in fewer if fails(FaultPlan(plan.seed, f))), None)
        if smaller is None:
            return FaultPlan(plan.seed, faults)
        faults = smaller
