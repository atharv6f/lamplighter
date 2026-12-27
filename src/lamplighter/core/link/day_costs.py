"""What each day spent and started, for the usage page.

A day is counted as the day's caps count it (`core/day_tally.py`): the
priced model calls and summaries, those with no price, the runs started
but a shadow trial's, and the spend the service noted outside a run. A
call's model is the one its run asked last, so each day's cost is also
split by model. Spend noted outside a run names no model and is in the
day's sum only.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from lamplighter.core.counted_runs import counts_as_a_run
from lamplighter.core.day_tally import local_day
from lamplighter.core.event_types import (
    COMPACTION,
    COMPACTION_REQUEST,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    SPEND_NOTED,
)
from lamplighter.ports import RUN_STARTED, Event
from lamplighter.ports.owner_records import DayCost


@dataclass
class _Day:
    micro_dollars: int = 0
    unpriced: int = 0
    runs: int = 0
    by_model: dict[str, int] = field(default_factory=dict[str, int])


class DayCosts:
    """A fold over each session's events in turn, counting the days asked for.

    `days` are dates such as 2026-11-26, in `zone`, the zone whose midnight
    starts a day. An event of any other day is left out.
    """

    def __init__(self, days: Sequence[str], zone: ZoneInfo) -> None:
        """Count `days`, each with nothing yet."""
        self._zone = zone
        self._days = {day: _Day() for day in days}

    def add(self, events: Sequence[Event]) -> None:
        """Count one session's events, in the order they were saved."""
        asked: dict[str | None, str] = {}
        for event in events:
            if event.type in (MODEL_REQUEST, COMPACTION_REQUEST):
                model = event.payload.get("model_name")
                if isinstance(model, str):
                    asked[event.run_id] = model
                continue
            day = self._days.get(local_day(event.at, self._zone))
            if day is None:
                continue
            if event.type in (MODEL_RESPONSE, COMPACTION):
                _called(
                    day,
                    event.payload.get("cost_micro_dollars"),
                    asked.get(event.run_id),
                )
            elif event.type == RUN_STARTED and counts_as_a_run(event.payload):
                day.runs += 1
            elif event.type == SPEND_NOTED:
                _called(day, event.payload.get("micro_dollars"), None)
                runs = event.payload.get("runs")
                day.runs += runs if type(runs) is int else 0

    def costs(self) -> tuple[DayCost, ...]:
        """Give each day counted, newest first."""
        return tuple(
            DayCost(
                day=name,
                cost=day.micro_dollars,
                unpriced_calls=day.unpriced,
                runs=day.runs,
                by_model=dict(day.by_model),
            )
            for name, day in sorted(self._days.items(), reverse=True)
        )


def _called(day: _Day, cost: object, model: str | None) -> None:
    # A call with no price is in no sum, and never counted as free.
    if type(cost) is not int:
        day.unpriced += 1
        return
    day.micro_dollars += cost
    if model is not None:
        day.by_model[model] = day.by_model.get(model, 0) + cost
