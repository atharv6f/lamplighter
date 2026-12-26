"""Whether the day's caps end at once the run a message from you would go to."""

from lamplighter.core.day_tally import DayCaps, DayCount


def money_is_used_up(used: DayCount, caps: DayCaps) -> bool:
    """Say whether today's spend is at the dollars cap, so no paid call is made.

    A run ends at its next call that costs money. One on a model on this Mac
    goes on.
    """
    return caps.micro_dollars is not None and used.micro_dollars >= caps.micro_dollars


def no_run_may_start(used: DayCount, caps: DayCaps) -> bool:
    """Say whether a run started now would be one too many for the runs cap.

    A run is counted once it starts, so it is when today's started runs are
    already at the cap. A message that joins an open run starts none.
    """
    return caps.runs is not None and used.runs >= caps.runs
