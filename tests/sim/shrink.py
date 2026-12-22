"""Shrinking a failing plan to the faults its failure needs."""

from collections.abc import Callable

from tests.faults.plan import FaultPlan


def shrink(
    plan: FaultPlan, fails: Callable[[FaultPlan], bool], most_tries: int
) -> FaultPlan:
    """Take out the first fault whose loss keeps `fails` true, until none can go.

    Each try calls `fails`, which runs the plan and its checker. A shrink
    that ends within `most_tries` tries is 1-minimal: taking out any one
    more fault makes the run pass. One cut short gives the plan of its
    last try that failed, or `plan` when none did.
    """
    faults = plan.faults
    tries = 0
    while True:
        fewer = None
        for i in range(len(faults)):
            if tries == most_tries:
                return FaultPlan(plan.seed, faults)
            tries += 1
            if fails(FaultPlan(plan.seed, faults[:i] + faults[i + 1 :])):
                fewer = faults[:i] + faults[i + 1 :]
                break
        if fewer is None:
            return FaultPlan(plan.seed, faults)
        faults = fewer
