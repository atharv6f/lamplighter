"""The port that reads what you put off until later."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure


@dataclass(frozen=True, slots=True)
class PutOffRow:
    """One thing that needs you, put off until a time.

    `entry_id` is its id in the attention list and `since` is when that
    entry said it began. The same thing happening again keeps the id and
    moves the time, so a row can be told to be about the time before.
    """

    entry_id: str
    since: str
    until: str
    v: int = 1


class PutOffStore(Protocol):
    """Reads what you put off. It is written only by the act store, with an act.

    Callers can rely on this:
    - `after` gives each thing put off until later than `now`, by its id.
    - An expected failure is returned, never raised.
    """

    async def after(self, now: str) -> tuple[PutOffRow, ...] | Failure:
        """Give each thing still put off at `now`."""
        ...
