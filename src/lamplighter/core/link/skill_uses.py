"""When each skill was used and where, read from the log as it is saved.

A run uses a skill when it loads it. A helper's use is told as one of the
chat or job that started the helper, which is where you can see what came
of it. A rehearsal's run is no use: nobody asked for its result.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from lamplighter.core.event_types import SESSION_DELETED, SESSION_STARTED, USER_MESSAGE
from lamplighter.core.skill_loads import SkillLoads
from lamplighter.ports import RUN_END, RUN_STARTED, Event, EventLog, Failure
from lamplighter.ports import owner_records as records

# How many events one read of the log gives while the tally catches up.
_PAGE = 1_000


@dataclass(slots=True)
class _OpenRun:
    # What the tally keeps of a run until it ends. `used` holds the skills
    # counted already, since a run that loads one twice used it once.
    rehearsal: bool
    loads: SkillLoads = field(default_factory=SkillLoads)
    used: set[str] = field(default_factory=set[str])


class SkillUseTally:
    """A fold over events: each skill's uses, in the order they were saved."""

    __slots__ = ("_named", "_of_jobs", "_open", "_parents", "_uses")

    def __init__(self) -> None:
        """Start with no use counted."""
        self._open: dict[str, _OpenRun] = {}
        # The skills your messages named, by the session, until its run ends.
        self._named: dict[str, set[str]] = {}
        # The session that started each helper's.
        self._parents: dict[str, str] = {}
        self._uses: dict[str, list[records.SkillUse]] = {}
        self._of_jobs: set[str] = set()

    def add(self, events: Sequence[Event]) -> None:
        """Count the uses these events show, given in the log's order."""
        for event in events:
            if event.type == SESSION_STARTED:
                self._started_by(event)
            elif event.type == USER_MESSAGE:
                skill = event.payload.get("skill")
                if isinstance(skill, str):
                    self._named.setdefault(event.session_id, set()).add(skill)
            elif event.type == SESSION_DELETED:
                self._forget_session(event.payload.get("session"))
            elif event.run_id is not None:
                self._in_run(event, event.run_id)

    def uses_of(self, name: str) -> tuple[records.SkillUse, ...]:
        """Give the skill's uses, the newest first."""
        return tuple(reversed(self._uses.get(name, [])))

    def chats_of(self, name: str) -> int:
        """Count the chats that used the skill. A session a job started is none."""
        used = {use.session for use in self._uses.get(name, [])}
        return len(used - self._of_jobs)

    def _in_run(self, event: Event, run_id: str) -> None:
        if event.type == RUN_STARTED:
            rehearsal = event.payload.get("trigger") == "shadow"
            self._open[run_id] = _OpenRun(rehearsal)
            return
        if event.type == RUN_END:
            self._open.pop(run_id, None)
            self._named.pop(event.session_id, None)
            return
        run = self._open.get(run_id)
        skill = None if run is None else run.loads.add(event)
        if run is None or skill is None or run.rehearsal or skill in run.used:
            return
        run.used.add(skill)
        use = records.SkillUse(
            session=self._seen_in(event.session_id),
            at=event.at,
            asked=skill in self._named.get(event.session_id, ()),
        )
        self._uses.setdefault(skill, []).append(use)

    def _started_by(self, event: Event) -> None:
        if isinstance(event.payload.get("job"), str):
            self._of_jobs.add(event.session_id)
        parent = event.payload.get("parent")
        found = parent.get("session_id") if isinstance(parent, dict) else None
        if isinstance(found, str):
            self._parents[event.session_id] = found

    def _seen_in(self, session_id: str) -> str:
        # A helper can start a helper of its own, so its parent is followed
        # up to the session no other started.
        while session_id in self._parents:
            session_id = self._parents[session_id]
        return session_id

    def _forget_session(self, session_id: object) -> None:
        # A deleted session is named nowhere again.
        for name, uses in self._uses.items():
            self._uses[name] = [use for use in uses if use.session != session_id]


class SkillUses:
    """Each skill's uses, read from every session's events as they are saved.

    Each call reads the events saved since the last. A `Failure` from the
    log is returned as it is, and the next call reads from where the last
    whole page ended.
    """

    __slots__ = ("_after", "_log", "_tally")

    def __init__(self, log: EventLog) -> None:
        """Count from the start of the log, at the first call."""
        self._log = log
        self._tally = SkillUseTally()
        self._after = 0

    async def caught_up(self) -> SkillUseTally | Failure:
        """Give the tally, after reading what was saved since the last call."""
        while True:
            events = await self._log.tail(self._after, _PAGE)
            if isinstance(events, Failure):
                return events
            if not events:
                return self._tally
            self._tally.add(events)
            self._after = events[-1].pos
