"""Which runs had each fact, read from the log as it is saved.

A run has a fact when the index its session was given at its start lists
it, or when a recall in the run gave it. The index is saved once, as the
session's `memory_snapshot` in its first run, and every later run of the
session starts with the same index, so each of those runs had the fact
too. A chat whose Private you turned on or off has one for its private
runs and one for its others.
"""

from collections.abc import Sequence
from typing import cast

from lamplighter.core.event_types import MEMORY_SNAPSHOT, SESSION_DELETED, TOOL_RESULT
from lamplighter.ports import RUN_STARTED, Event, EventLog, Failure
from lamplighter.ports import owner_records as records

# How many events one read of the log gives while the tally catches up.
_PAGE = 1_000
# The most uses `memory.get` gives for one fact, the newest.
MOST_USES = 200


class FactUseTally:
    """A fold over events: each fact's uses, in the order they were saved."""

    __slots__ = ("_listed", "_uses")

    def __init__(self) -> None:
        """Start with no use counted."""
        # By the session, and whether the index is for its private runs.
        self._listed: dict[tuple[str, bool], tuple[str, ...]] = {}
        self._uses: dict[str, list[records.FactUse]] = {}

    def add(self, events: Sequence[Event]) -> None:
        """Count the uses these events show, given in the log's order."""
        for event in events:
            if event.type == MEMORY_SNAPSHOT:
                listed = _ids(event.payload.get("listed"))
                self._listed[_index_of(event)] = listed
                self._given(event, listed)
            elif event.type == RUN_STARTED:
                # The first run's start comes before its index is saved,
                # so it is counted at the index, above.
                self._given(event, self._listed.get(_index_of(event), ()))
            elif event.type == TOOL_RESULT:
                self._looked_up(event)
            elif event.type == SESSION_DELETED:
                self._forget_session(event.payload.get("session"))

    def uses_of(self, memory_id: str) -> tuple[records.FactUse, ...]:
        """Give the fact's uses, the newest first, at most `MOST_USES`."""
        found = self._uses.get(memory_id, [])
        return tuple(reversed(found[-MOST_USES:]))

    def _given(self, event: Event, listed: Sequence[str]) -> None:
        for memory_id in listed:
            self._add(memory_id, event, looked_up=False)

    def _looked_up(self, event: Event) -> None:
        memory = event.payload.get("memory")
        if not isinstance(memory, dict):
            return
        for memory_id in _ids(memory.get("item_ids")):
            self._add(memory_id, event, looked_up=True)

    def _add(self, memory_id: str, event: Event, looked_up: bool) -> None:
        if event.run_id is None:
            return
        use = records.FactUse(
            session=event.session_id, run=event.run_id, at=event.at, looked_up=looked_up
        )
        uses = self._uses.setdefault(memory_id, [])
        # A run that looked a fact up twice, or had it at its start and
        # looked it up too, is one run that had it: the first is kept.
        if any(each.run == use.run for each in uses[-MOST_USES:]):
            return
        uses.append(use)
        # Only the newest are ever given, so no more are kept.
        del uses[:-MOST_USES]

    def _forget_session(self, session_id: object) -> None:
        # A deleted session's runs are named nowhere again.
        if not isinstance(session_id, str):
            return
        for private in (True, False):
            self._listed.pop((session_id, private), None)
        for memory_id, uses in self._uses.items():
            self._uses[memory_id] = [use for use in uses if use.session != session_id]


def _index_of(event: Event) -> tuple[str, bool]:
    # An index and the start of a run it is given to both say `private`.
    return event.session_id, event.payload.get("private") is True


class FactUses:
    """Each fact's uses, read from every session's events as they are saved.

    Each call reads the events saved since the last. A `Failure` from the
    log is returned as it is, and the next call reads from where the last
    whole page ended.
    """

    __slots__ = ("_after", "_log", "_tally")

    def __init__(self, log: EventLog) -> None:
        """Count from the start of the log, at the first call."""
        self._log = log
        self._tally = FactUseTally()
        self._after = 0

    async def of(self, memory_id: str) -> tuple[records.FactUse, ...] | Failure:
        """Give the fact's uses, newest first, after reading what was saved since."""
        while True:
            events = await self._log.tail(self._after, _PAGE)
            if isinstance(events, Failure):
                return events
            if not events:
                break
            self._tally.add(events)
            self._after = events[-1].pos
        return self._tally.uses_of(memory_id)


def _ids(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(each for each in cast(list[object], value) if isinstance(each, str))
