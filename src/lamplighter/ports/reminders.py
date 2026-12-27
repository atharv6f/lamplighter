"""The port for the reminders you keep in your Mac's own reminders app."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure

type RepeatEvery = Literal["day", "week", "month", "year"]


@dataclass(frozen=True, slots=True)
class Reminder:
    """One reminder to add.

    `key` is an id of its own, by which it is found again. `day` is written
    as 2026-12-28 and `time` as 12:30, read in `zone`. With no `time` it is
    for the whole day, and with no `day` it has no time either and never
    rings. `repeats` needs a `day`. `stays_here` says it must go in a list
    that stays on this Mac, and in no list that an account copies elsewhere.
    """

    key: str
    title: str
    day: str | None
    time: str | None
    zone: str
    repeats: RepeatEvery | None
    stays_here: bool


class Reminders(Protocol):
    """Adds reminders, and finds and removes only those it added.

    Callers can rely on this:

    - `add` puts one reminder in, which rings once at its time. A second
      `add` of the same key adds nothing.
    - `has` and `remove` know a reminder by its key alone, also after the
      person changed it or moved it to another list. Nothing here gives
      what any reminder says, and none that was added elsewhere is touched.
    - A reminder that `stays_here` is refused when no list stays on this
      Mac. It is never put in another list instead.
    - The first call may show the person a question from the Mac. A call
      waits about a minute for the answer, then gives `needs_user`.
    - An `add` that is cancelled may still have added the reminder, which
      `has` tells. Once the cancelled call has returned, an `add` that had
      not begun to save does not save.
    - An expected failure is returned, never raised. Its effect is
      "unknown" only when the reminder may have been added or removed.
    """

    async def add(self, reminder: Reminder) -> Failure | None:
        """Add the reminder, or say why it was not added."""
        ...

    async def has(self, key: str) -> bool | Failure:
        """Say whether the reminder added with this key is still there."""
        ...

    async def remove(self, key: str) -> bool | Failure:
        """Remove the reminder of this key. False means there was none."""
        ...
