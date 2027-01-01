"""Which ready session a worker of the service carries on next, in its lane."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from lamplighter.ports import Inbound

# The channels where you are waiting at the screen: the ones you type into.
# A message from one of them goes before anything else, even in a job's
# session.
CHAT_CHANNELS = ("telegram", "terminal", "mac")
UNDO = 0
ANSWERED = 1
GAVE_WAY = 2
CHAT = 3
OTHER = 4
JOB = 5
SHADOW = 6


@dataclass(frozen=True, slots=True, order=True)
class Place:
    """Where a ready session stands in the queue: its group, then a time.

    The groups are `UNDO`, `ANSWERED`, `GAVE_WAY`, `CHAT`, `OTHER`, `JOB` and
    `SHADOW`, in that order. A session whose undo a kill cut off is in `UNDO`, so
    the folder is put back as you said yes to before any run writes in it. One
    whose question you answered is in `ANSWERED`, so the call you said yes to is
    made at once. One that stopped half way for another is in `GAVE_WAY`, so it
    goes on before any that has not begun. A shadow
    session is in `SHADOW`, so a rehearsal is picked after every other
    ready session. The time is in the saved time form, which sorts as text
    in time order.
    """

    group: int
    at: str


def place_of(rows: Sequence[Inbound], due_at: str | None, ready_at: str) -> Place:
    """Give a ready session's place from its pending rows, oldest first.

    `due_at` is the due time of the occurrence a job's session runs, and
    None for any other session. `ready_at` is when the session became
    ready, which places a session with no pending row.
    """
    answers = [row.received_at for row in rows if row.kind == "approval_answer"]
    if answers:
        return Place(ANSWERED, answers[0])
    if rows and rows[0].channel in CHAT_CHANNELS:
        return Place(CHAT, rows[0].received_at)
    if due_at is not None:
        return Place(JOB, due_at)
    return Place(OTHER, rows[0].received_at if rows else ready_at)


class ReadySessions:
    """The ready sessions, the parked ones, and the one that is working.

    Callers can rely on this:

    - A session is ready, parked or neither, never two of them.
    - `next_session` gives the ready session with the least place, and a
      tie goes to the lesser session id, so the same calls give the same
      order every time. One it is told to pass over stays ready.
    - Marking a parked session ready unparks it. Marking a ready session
      ready again keeps the time it first became ready.
    - Nothing here reads a clock or a store: the times are given.
    - `moved` is called each time the worker begins or ends a session, after
      the change, so the owner link can tell its clients.
    """

    __slots__ = ("_line", "_moved", "_parked", "_ready", "_working")

    def __init__(self, moved: Callable[[], None] = lambda: None) -> None:
        """Start with nothing ready, parked or working."""
        self._ready: dict[str, str] = {}
        self._parked: dict[str, str | None] = {}
        self._working: str | None = None
        self._moved = moved
        # The ready sessions in the order the last pick put them in.
        self._line: tuple[str, ...] = ()

    def mark_ready(self, session_id: str, now: str) -> None:
        """Make the session ready, from `now` unless it already was."""
        self._parked.pop(session_id, None)
        self._ready.setdefault(session_id, now)

    def park(self, session_id: str, until: str | None) -> None:
        """Set the session aside until `until`, or until it is marked ready.

        A session parked until None waits only for being marked ready.
        """
        self._ready.pop(session_id, None)
        self._parked[session_id] = until

    def drop(self, session_id: str) -> None:
        """Note that the session has nothing left to do."""
        self._ready.pop(session_id, None)

    def wake_parked(self, now: str) -> tuple[str, ...]:
        """Make ready each parked session whose time has come, and give them."""
        woken = sorted(
            session_id
            for session_id, until in self._parked.items()
            if until is not None and until <= now
        )
        for session_id in woken:
            self.mark_ready(session_id, now)
        return tuple(woken)

    def next_session(
        self,
        place: Callable[[str, str], Place],
        passed_over: Callable[[str], bool] = lambda _session_id: False,
    ) -> str | None:
        """Give the ready session to carry on next, or None when none is ready.

        `place(session_id, ready_at)` gives a session's place. It is asked
        at each pick, since a session's pending rows change. A session that
        `passed_over` names is not given, and stays ready.
        """
        open_ = [found for found in self._ready if not passed_over(found)]
        # The whole order is kept, not only its first, for `ahead`.
        self._line = tuple(
            sorted(open_, key=lambda found: (place(found, self._ready[found]), found))
        )
        return self._line[0] if self._line else None

    def begin(self, session_id: str) -> None:
        """Note the session this lane's worker is carrying on."""
        self._working = session_id
        self._moved()

    def end(self) -> None:
        """Note that this lane's worker carries no session on."""
        self._working = None
        self._moved()

    def ahead(self) -> dict[str, int]:
        """Give, for each session in this lane's line, how many are ahead of it.

        The session the worker carries has 0 ahead. Each other ready session
        comes in the order of the last pick, after the one carried. A
        session made ready since that pick is not in the line until the
        next pick, since only a pick knows each session's place. While the
        worker carries none, between two turns, nothing is given: no
        session has a worker, and the next turn's begin says where each
        stands.
        """
        working = self._working
        if working is None:
            return {}
        line = [
            found for found in self._line if found in self._ready and found != working
        ]
        counts = {found: index + 1 for index, found in enumerate(line)}
        counts[working] = 0
        return counts

    @property
    def working(self) -> str | None:
        """The session this lane's worker is carrying on, if any."""
        return self._working

    @property
    def parked(self) -> dict[str, str | None]:
        """A copy of the parked sessions, each with the time it waits until, if any."""
        return dict(self._parked)

    def is_ready(self, session_id: str) -> bool:
        """Say whether the session is ready."""
        return session_id in self._ready

    def is_parked(self, session_id: str) -> bool:
        """Say whether the session is parked."""
        return session_id in self._parked
