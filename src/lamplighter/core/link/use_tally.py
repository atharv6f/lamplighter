"""What every run took and where it belongs, read from the log as it is saved.

The Usage page, a chat's Details and the tool that answers questions about
your use all count from here, so they never disagree. A helper's work belongs
to the chat or job that started it. What a deleted chat had spent stays, under
no name.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from lamplighter.core.deleted_use import Spent, spent_before_delete
from lamplighter.core.event_types import (
    PRIVACY_CHANGED,
    SESSION_DELETED,
    SESSION_NAMED,
    SESSION_STARTED,
    SPEND_NOTED,
)
from lamplighter.core.link.project_session import title_of
from lamplighter.core.link.projector import fold
from lamplighter.core.link.session_fold import Outside, SessionFold, new_fold
from lamplighter.core.log_tally import LogTally
from lamplighter.core.use_record import UNNAMED_MODEL, RunUse, in_ms, take_in
from lamplighter.ports import (
    RUN_STARTED,
    USER_MESSAGE,
    Event,
    EventLog,
    Failure,
)

# "comment" is a helper's work on your comments, which no chat started, and
# "other" is work of no chat or job, such as a test of your memory.
type PlaceKind = Literal["chat", "job", "comment", "other", "deleted"]


@dataclass(frozen=True, slots=True)
class Place:
    """Where work belongs. Only a chat and a job have an id."""

    kind: PlaceKind
    id: str = ""


COMMENT = Place("comment")
OTHER = Place("other")
DELETED = Place("deleted")


@dataclass(frozen=True, slots=True)
class PlacedRun:
    """A run and where it belongs. `helper` says that a run of yours started it."""

    place: Place
    helper: bool
    run: RunUse


@dataclass(frozen=True, slots=True)
class PlacedSpend:
    """Money that no run left in the log says was spent, and where it belongs."""

    place: Place
    spent: Spent


@dataclass(frozen=True, slots=True)
class ChatFacts:
    """What a chat is called now, and the marks that say who may be told.

    `outside` says that its title is somebody else's words, such as the start
    of a message you forwarded.
    """

    title: str
    folder: str | None
    private: bool
    outside: bool


@dataclass(slots=True)
class _Session:
    fold: SessionFold
    parent: str | None = None
    parent_run: str | None = None
    job: str | None = None
    once_private: bool = False
    runs: dict[str, RunUse] = field(default_factory=dict[str, RunUse])


class UseTally:
    """A fold over events: what each run took, and what each chat is called."""

    __slots__ = ("_deleted", "_noted", "_sessions")

    def __init__(self) -> None:
        """Start with nothing counted."""
        self._sessions: dict[str, _Session] = {}
        # What each deleted chat had spent, by the chat.
        self._deleted: dict[str, tuple[Spent, ...]] = {}
        # What the service said it spent outside any run.
        self._noted: list[Spent] = []

    def add(self, events: Sequence[Event]) -> None:
        """Take in these events, given in the log's order."""
        for event in events:
            if event.type == SESSION_DELETED:
                gone = str(event.payload["session"])
                self._sessions.pop(gone, None)
                self._deleted[gone] = spent_before_delete(event)
            elif event.type == SPEND_NOTED:
                self._noted.append(_noted(event))
            elif event.type in (SESSION_NAMED, PRIVACY_CHANGED):
                self._set_beside(event)
            else:
                self._in_session(event)

    def runs(self) -> Iterator[PlacedRun]:
        """Give every run left in the log, a session's in their order."""
        for session_id, session in self._sessions.items():
            if session.runs:
                place = self._place_of(session_id)
                helper = session.parent is not None
                for run in session.runs.values():
                    yield PlacedRun(place, helper, run)

    def spends(self) -> Iterator[PlacedSpend]:
        """Give what was spent by deleted chats, and outside any run."""
        for rows in self._deleted.values():
            yield from (PlacedSpend(DELETED, spent) for spent in rows)
        yield from (PlacedSpend(OTHER, spent) for spent in self._noted)

    def model_labels(self) -> dict[str, str]:
        """Give what each model is called now, by its name in the settings.

        A model can be given another label, and each call keeps the one it was
        made under. The newest call's counts for all, so a model is one row.
        """
        calls = [call for placed in self.runs() for call in placed.run.models]
        named = [*calls, *(each.spent for each in self.spends())]
        return {
            each.model.name: each.model.label
            for each in sorted(named, key=lambda each: each.at)
        }

    def chat(self, session_id: str) -> ChatFacts | None:
        """Give what a chat is called, or None for one the log doesn't have."""
        found = self._sessions.get(session_id)
        session = None if found is None else found.fold.session
        if found is None or session is None:
            return None
        first = session.first_words
        theirs = session.name is None and first is not None and first.source != "you"
        return ChatFacts(
            title=title_of(session),
            folder=session.folder,
            private=session.private or found.once_private,
            outside=theirs,
        )

    def parent_run(self, run: RunUse) -> str:
        """Give the run in the chat itself that this one worked for, or its own id."""
        session = self._sessions[run.session]
        while session.parent is not None and session.parent_run is not None:
            above = self._sessions.get(session.parent)
            if above is None or above.parent is None:
                return session.parent_run
            session = above
        return run.run_id

    def answers(self, session_id: str) -> dict[str, tuple[RunUse, ...]]:
        """Give each run of a session with the helpers' runs that worked for it.

        A run is by its own id, and the first of its tuple.
        """
        own = self._sessions.get(session_id)
        found = {} if own is None else {key: [run] for key, run in own.runs.items()}
        for session in self._sessions.values():
            if session.parent is not None:
                # Work for another session's run finds no place here.
                for run in session.runs.values():
                    found.get(self.parent_run(run), []).append(run)
        return {key: tuple(runs) for key, runs in found.items()}

    def _top_of(self, session_id: str) -> str:
        # A helper can start a helper of its own, so its parent is followed up
        # to the session no other started.
        session = self._sessions.get(session_id)
        while session is not None and session.parent is not None:
            session_id = session.parent
            session = self._sessions.get(session_id)
        return session_id

    def _place_of(self, session_id: str) -> Place:
        session_id = self._top_of(session_id)
        session = self._sessions.get(session_id)
        if session_id in self._deleted:
            return DELETED
        if session is None or session.fold.session is None:
            return OTHER
        if session.job is not None:
            return Place("job", session.job)
        kind = session.fold.session.session_kind
        if kind == "helper":
            # A chat's helper was followed up to its chat, so this one works on
            # a comment.
            return COMMENT
        return OTHER if kind == "service" else Place("chat", session_id)

    def _session(self, session_id: str) -> _Session:
        found = self._sessions.get(session_id)
        if found is None:
            found = _Session(new_fold(session_id, Outside()))
            self._sessions[session_id] = found
        return found

    def _set_beside(self, event: Event) -> None:
        # These are in the chat's side log, and may come before the chat's own
        # first event. One of a chat that is gone is of no use.
        named = event.payload.get("session")
        if isinstance(named, str) and named not in self._deleted:
            session = self._session(named)
            session.fold = fold(session.fold, event).fold

    def _in_session(self, event: Event) -> None:
        if event.type == SESSION_STARTED:
            session = self._session(event.session_id)
            session.fold = fold(session.fold, event).fold
            session.parent, session.parent_run = _parent(event)
            return
        session = self._sessions.get(event.session_id)
        if session is None:
            return
        if event.type == USER_MESSAGE:
            _first_message(session, event)
        elif event.type == RUN_STARTED and event.payload.get("private") is True:
            session.once_private = True
        take_in(session.runs, event)


class OwnUse:
    """What every run took, read from every session's events as they are saved."""

    __slots__ = ("_tally",)

    def __init__(self, log: EventLog) -> None:
        """Count from the start of the log, at the first call."""
        self._tally = LogTally(log, UseTally)

    async def caught_up(self) -> UseTally | Failure:
        """Give the tally, after reading what was saved since the last call."""
        return await self._tally.caught_up()


def _first_message(session: _Session, event: Event) -> None:
    # The first message gives the chat its title, and says which job's it is.
    shown = session.fold.session
    if shown is None or shown.first_words is not None:
        return
    job = event.payload.get("job_id")
    if isinstance(job, str):
        session.job = job
    session.fold = fold(session.fold, event).fold


def _parent(started: Event) -> tuple[str | None, str | None]:
    parent = started.payload.get("parent")
    if not isinstance(parent, dict):
        return None, None
    session, run = parent.get("session_id"), parent.get("run_id")
    return (
        session if isinstance(session, str) else None,
        run if isinstance(run, str) else None,
    )


def _noted(event: Event) -> Spent:
    cost, runs = event.payload.get("micro_dollars"), event.payload.get("runs")
    spent = Spent(in_ms(event.at), UNNAMED_MODEL)
    return replace(
        spent,
        micro_dollars=cost if type(cost) is int else 0,
        unpriced=int(type(cost) is not int),
        runs=runs if type(runs) is int else 0,
    )
