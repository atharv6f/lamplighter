"""Whether a chat may offer to keep going now, by the offers it made before. Pure.

An offer nobody asked for costs a little each time, so there are few: one a
day in all the chats, never twice for the same request, and none for four
weeks after three noes in a row.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from lamplighter.core.event_types import REPEAT_DECLINED, REPEAT_OFFERED
from lamplighter.core.offer_reasons import WeeklyHabit, similar
from lamplighter.ports import USER_MESSAGE, Event, JsonObject

BETWEEN_OFFERS = timedelta(days=1)
QUIET_AFTER_NOES = timedelta(weeks=4)
_NOES = 3


def offered_payload(
    session_id: str, run_id: str, habit: WeeklyHabit, until: str | None
) -> JsonObject:
    """Give what an offer is saved as. `asked` is the request it is about."""
    return {
        "session": session_id,
        "run": run_id,
        "weekday": habit.weekday,
        "times": habit.times,
        "until": until,
        "asked": habit.requests[-1],
    }


@dataclass(slots=True)
class OffersMade:
    """The offers made so far, gathered from the log, one event at a time."""

    _asked: list[str] = field(default_factory=list[str])
    _ids: set[str] = field(default_factory=set[str])
    _last_at: datetime | None = None
    _noes: int = 0
    _last_no_at: datetime | None = None

    def count(self, event: Event) -> None:
        """Take the next event of the log."""
        if event.type == REPEAT_OFFERED:
            self._ids.add(event.event_id)
            self._asked.append(str(event.payload.get("asked")))
            self._last_at = datetime.fromisoformat(event.at)
        elif event.type == REPEAT_DECLINED:
            self._noes += 1
            self._last_no_at = datetime.fromisoformat(event.at)
        elif event.type == USER_MESSAGE and event.payload.get("answers") in self._ids:
            self._noes = 0

    def allow(self, request: str, now: datetime) -> bool:
        """Say whether this request may get an offer now."""
        if self._last_at is not None and now - self._last_at < BETWEEN_OFFERS:
            return False
        if (
            self._noes >= _NOES
            and self._last_no_at is not None
            and now - self._last_no_at < QUIET_AFTER_NOES
        ):
            return False
        return not any(similar(asked, request) for asked in self._asked)
