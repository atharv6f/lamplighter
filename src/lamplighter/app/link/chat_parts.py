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
    `ask_stop` raises a session's stop flag, once its stop is saved.
    `day` is today's use against the caps. `max_record_bytes` is the
    inbox's bound on one row.
    """

    wake_lanes: Callable[[], None]
    ask_stop: Callable[[str], None]
    day: DayUse
    max_record_bytes: int
