"""Says whether a change of a check can only make it tell you more. Pure.

Such a change is made with no yes of yours. Any other asks: one that reads what it
did not read before, and one that could keep something from you. A mail that talks a
model into a change can then never quietly silence a check.
"""

from collections.abc import Sequence
from datetime import datetime

from lamplighter.core.job_state import job_state
from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Every,
    NightRule,
    ScheduledJob,
    Start,
    Topic,
    Until,
    Watch,
)

_DAY = 24 * 60
# From the one that tells you least.
_QUIETEST_FIRST: tuple[NightRule, ...] = ("nothing", "due_next_day", "anything")


def only_tells_more(before: ScheduledJob, after: ScheduledJob, now: datetime) -> bool:
    """Say whether the changed check tells all it did, no later, from no new source."""
    if before.watch is None or after.watch is None:
        raise ValueError("only a check has something to watch")
    return (
        _still_on(before, after, now)
        and _same_sources(before.watch, after.watch)
        and _all_topics_kept(before.watch, after.watch)
        and _QUIETEST_FIRST.index(after.watch.at_night)
        >= _QUIETEST_FIRST.index(before.watch.at_night)
        and _moments(after.starts) >= _moments(before.starts)
        and _lasts(before.until, after.until)
    )


def _still_on(before: ScheduledJob, after: ScheduledJob, now: datetime) -> bool:
    return job_state(after, now) in ("on", job_state(before, now))


def _same_sources(before: Watch, after: Watch) -> bool:
    ats = [{one.at.casefold() for one in watch.looks_at} for watch in (before, after)]
    return before.account == after.account and ats[0] == ats[1]


def _all_topics_kept(before: Watch, after: Watch) -> bool:
    # With no topic a check tells what can't wait, which no list of topics covers.
    if not before.tells or not after.tells:
        return before.tells == after.tells
    return all(any(_covers(new, old) for new in after.tells) for old in before.tells)


def _covers(new: Topic, old: Topic) -> bool:
    # At another time of the day a thing could reach you later than it did.
    return new.about == old.about and new.tell_at in (None, old.tell_at)


def _moments(starts: Sequence[Start]) -> frozenset[int]:
    # The minutes of a week at which pages are looked at. Email starts a look when
    # it comes, so it has none.
    found: set[int] = set()
    for start in starts:
        if isinstance(start, Every):
            found.update(range(0, 7 * _DAY, start.minutes))
        if isinstance(start, AtTimes):
            for day in start.days:
                first = WEEKDAYS.index(day) * _DAY
                found.update(first + _minute(at) for at in start.times)
    return frozenset(found)


def _minute(at: str) -> int:
    hours, _, minutes = at.partition(":")
    return int(hours) * 60 + int(minutes)


def _lasts(before: Until | None, after: Until | None) -> bool:
    # Whether it goes on at least as long. Each of a day and words can end it.
    if after is None:
        return True
    was = before or Until()
    day = after.date is None or (was.date is not None and after.date >= was.date)
    return day and after.words in (None, was.words)
