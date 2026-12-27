"""What a job's runs used, counted as its limits count, and added up. Pure.

A run's steps and seconds are read from the same view the limits check,
so a job's limits fitted to these numbers stop a run where the numbers
say. Its cost is the sum of its replies' prices and of its sub-runs'.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.run_summary import run_summary, sub_runs_cost
from lamplighter.core.run_view import view_of
from lamplighter.ports import RUN_END, RUN_STARTED, Event, Failure
from lamplighter.ports import owner_records as records

# The runs a job starts in its occurrence's session: its own, and each
# repair of it. Your replies there are runs too, and are not the job's.
JOB_TRIGGERS = ("job", "repair")


@dataclass(frozen=True, slots=True)
class RunUse:
    """What one ended run of a job used.

    `cost` is in millionths of a dollar, or None when a reply of the run
    had no price, such as a reply of the model on this Mac.
    """

    steps: int
    seconds: int
    cost: int | None


def runs_used(events: Sequence[Event]) -> list[RunUse] | Failure:
    """Give what each ended run of a job used in a session, newest first.

    `events` are the session's own events in order from seq 1. A run that
    has not ended is left out, because what it used is not yet known.
    """
    used: list[RunUse] = []
    for place, event in enumerate(events):
        if event.type != RUN_STARTED:
            continue
        if event.payload.get("trigger") not in JOB_TRIGGERS:
            continue
        end = _end_of(events, place)
        if end is None:
            continue
        # Cut just before its end, the run is the open one, whose use the
        # view counts exactly as the limits read it.
        view = view_of(events[:end])
        if isinstance(view, Failure):
            return view
        its_own = [e for e in events[place:end] if e.run_id == event.run_id]
        summary = run_summary(its_own)
        own = None if summary is None else summary.micro_dollars
        used.append(
            RunUse(
                steps=view.counted_steps,
                seconds=view.used_ms // 1000,
                cost=None if own is None else own + sub_runs_cost(its_own),
            )
        )
    used.reverse()
    return used


def _end_of(events: Sequence[Event], start: int) -> int | None:
    # The place of the run's own end. Runs in one session never overlap,
    # so a new start before an end means the run never ended.
    run_id = events[start].run_id
    for place in range(start + 1, len(events)):
        if events[place].type == RUN_STARTED:
            return None
        if events[place].type == RUN_END and events[place].run_id == run_id:
            return place
    return None


@dataclass(frozen=True, slots=True)
class UseSums:
    """The most and the middle of what some runs used.

    A run with no price is in neither cost: `unpriced` says how many there
    were. With no priced run at all, both costs are 0.
    """

    most: records.RunUse
    typical: records.RunUse
    unpriced: int


def use_sums(used: Sequence[RunUse]) -> UseSums:
    """Give the most and the middle of each of the runs' steps, seconds and cost.

    Each field is taken on its own, so the most steps and the most cost can
    come from two runs. The middle of an even count is the lower of the two.
    """
    costs = [run.cost for run in used if run.cost is not None]
    steps = [run.steps for run in used]
    seconds = [run.seconds for run in used]
    return UseSums(
        most=records.RunUse(
            steps=max(steps, default=0),
            seconds=max(seconds, default=0),
            cost=max(costs, default=0),
        ),
        typical=records.RunUse(
            steps=_middle(steps), seconds=_middle(seconds), cost=_middle(costs)
        ),
        unpriced=len(used) - len(costs),
    )


def _middle(values: Sequence[int]) -> int:
    if not values:
        return 0
    return sorted(values)[(len(values) - 1) // 2]
