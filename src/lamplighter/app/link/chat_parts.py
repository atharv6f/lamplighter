"""The parts of the running service that the chat's acts use beside the link's own."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from lamplighter.core.day_tally import DayCount
from lamplighter.ports import Failure


class DayUse(Protocol):
    """Today's use of the paid model, and the caps it is held to."""

    @property
    def caps(self) -> tuple[int, int]:
        """The dollars cap in millionths of a dollar, and the runs cap."""
        ...

    async def used(self) -> DayCount | Failure:
        """Give today's spend and its count of runs started."""
        ...


@dataclass(frozen=True)
class ChatParts:
    """What a message from you needs beside the stores.

    `wake_lanes` wakes both lanes, once a row is saved for them.
    `day` is today's use against the caps. `local_model_up` says whether
    a model on this Mac answers now, by the service's own watch of its
    programs: False also when none is set up. `max_record_bytes` is the
    inbox's bound on one row.
    """

    wake_lanes: Callable[[], None]
    day: DayUse
    local_model_up: Callable[[], bool]
    max_record_bytes: int
