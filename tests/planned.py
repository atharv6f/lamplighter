"""Plans a request as the context step does on a server that cannot count."""

from collections.abc import Sequence

from lamplighter.core.context_plan import (
    Count,
    Plan,
    PlanInput,
    plan_context,
    plan_counted,
)
from lamplighter.ports import Event, Failure


def planned(events: Sequence[Event], given: PlanInput) -> Plan | Failure:
    """Give the plan, with the estimate where the model is asked for its count."""
    plan = plan_context(events, given)
    if isinstance(plan, Count):
        return plan_counted(events, given, plan, plan.built.estimate)
    return plan
