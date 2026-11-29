"""The service's one worker: carries on one ready session at a time, chats first."""

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from lamplighter.core.approval_step import Waiting
from lamplighter.core.chat_session import Wake
from lamplighter.core.open_questions import OpenQuestions
from lamplighter.core.progress_text import finished_line, open_run_id, working_line
from lamplighter.core.recovery import unfinished_work
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_ending import TurnEnd
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_turn import run_turn
from lamplighter.core.sender import Sender
from lamplighter.core.session_channels import SessionChannels
from lamplighter.core.session_privacy import session_is_private
from lamplighter.core.worker_queue import ReadySessions, place_of
from lamplighter.ports import Channel, Failure, Inbound, utc_text

# The longest the worker waits for a wake before it looks again, so a
# parked session whose question has closed is taken up within this.
LOOK_S = 15.0
# When the first progress line of a run is shown, and how often after.
FIRST_PROGRESS_S = 10.0
PROGRESS_EVERY_S = 15.0
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkerParts:
    """What the worker runs sessions with.

    `deps` and `spec(private)` are for an ordinary session. `private_deps`
    has the web closed, for a session that is private. `pick` gives the
    channel to show a session's progress through, as the sender's does.
    `zone` is the one your times are shown in.
    """

    deps: Deps
    private_deps: Deps
    spec: Callable[[bool], RunSpec]
    ready: ReadySessions
    questions: OpenQuestions
    channels: SessionChannels
    sender: Sender
    pick: Callable[[str, str], Channel | None]
    zone: ZoneInfo


class Worker:
    """Picks the next ready session and carries it on, until a store fails.

    Callers can rely on this:

    - One session is carried on at a time, and the next is picked by the
      queue's rules each time, from the inbox as it is then.
    - A session with a message waiting is ready, even a parked one.
    - A run that waits for your answer parks its session until the
      question closes or a message comes, and its question is put in the
      map of open questions. A question this process has not shown is
      shown again, once, marked as a repeat.
    - The sender is woken after every turn.
    - A `Failure` from a store ends `run` and is returned.
    """

    def __init__(self, parts: WorkerParts) -> None:
        """Start with its wake flag down."""
        self._parts = parts
        self._working_channel: str | None = None
        # The run whose progress was shown, by session, while it waits for
        # an answer: its end is shown by the turn that ends it.
        self._shown_runs: dict[str, str] = {}
        self.wake = Wake()

    def working_session(self, channel: str) -> str | None:
        """Give the session being carried on, when its messages are of `channel`."""
        working = self._parts.ready.working
        return working if self._working_channel == channel else None

    async def mark_unfinished(self) -> Failure | None:
        """Make ready each session with a run or undo open, or an effect unsettled."""
        work = await unfinished_work(self._parts.deps.log, self._parts.deps.ledger)
        if isinstance(work, Failure):
            return work
        now = utc_text(self._parts.deps.clock.now())
        for open_ in work.sessions:
            self._parts.ready.mark_ready(open_.session.session_id, now)
        for effect in work.other_effects:
            self._parts.ready.mark_ready(effect.action.session_id, now)
        return None

    async def run(self) -> Failure:
        """Carry sessions on, one at a time, until a store fails."""
        clock = self._parts.deps.clock
        while True:
            self.wake.clear()
            picked = await self._pick()
            if isinstance(picked, Failure):
                return picked
            if picked is None:
                if not self.wake.raised:
                    await self.wake.wait_at_most(LOOK_S, clock)
                continue
            failed = await self._carry_on(*picked)
            if failed is not None:
                return failed

    async def _pick(self) -> tuple[str, Sequence[Inbound]] | None | Failure:
        ready = self._parts.ready
        now = utc_text(self._parts.deps.clock.now())
        ready.wake_parked(now)
        pending = await self._parts.deps.inbox.pending()
        if isinstance(pending, Failure):
            return pending
        rows: dict[str, list[Inbound]] = {}
        for entry in pending:
            session_id = entry.inbound.conversation
            rows.setdefault(session_id, []).append(entry.inbound)
            # A pending row is work for its session, even a parked one.
            ready.mark_ready(session_id, now)
        found = ready.next_session(
            lambda session_id, ready_at: place_of(
                rows.get(session_id, ()), None, ready_at
            )
        )
        return None if found is None else (found, rows.get(found, ()))

    async def _carry_on(
        self, session_id: str, rows: Sequence[Inbound]
    ) -> Failure | None:
        parts = self._parts
        events = await parts.deps.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        private = session_is_private(events) or any(row.private for row in rows)
        deps = parts.private_deps if private else parts.deps
        name = await parts.channels.channel_of(session_id)
        if isinstance(name, Failure):
            return name
        if name is None:
            # A session's first message starts it in this turn.
            name = rows[0].channel if rows else None
        progress = None if private else self._progress_channel(session_id, name)
        parts.ready.begin(session_id)
        self._working_channel = name
        shown = self._shown_runs.pop(session_id, None)
        showing = (
            None if progress is None else _Progress(session_id, progress, parts, shown)
        )
        task = None if showing is None else asyncio.ensure_future(showing.show())
        try:
            turned = await run_turn(session_id, parts.spec(private), deps)
        finally:
            parts.ready.end()
            self._working_channel = None
            if task is not None:
                task.cancel()
                await asyncio.wait([task])
        if showing is not None:
            await showing.finish()
            if showing.shown is not None:
                self._shown_runs[session_id] = showing.shown
        return await self._after(session_id, turned)

    def _progress_channel(self, session_id: str, name: str | None) -> Channel | None:
        if name is None:
            return None
        through = self._parts.pick(name, session_id)
        if through is None or not through.capabilities.edits:
            return None
        return through

    async def _after(
        self, session_id: str, turned: TurnEnd | Waiting | Failure | None
    ) -> Failure | None:
        parts = self._parts
        if isinstance(turned, Failure):
            _log.error("Session %s failed: %s", session_id[:8], turned.kind)
            return turned
        parts.sender.wake.wake()
        if isinstance(turned, Waiting):
            return await self._park(session_id, turned)
        parts.questions.remove(session_id)
        # A message still waiting makes it ready again at the next pick.
        parts.ready.drop(session_id)
        return None

    async def _park(self, session_id: str, waiting: Waiting) -> Failure | None:
        parts = self._parts
        parts.ready.park(session_id, waiting.until)
        name = await parts.channels.channel_of(session_id)
        if isinstance(name, Failure):
            return name
        if name is not None:
            parts.questions.put(session_id, name, waiting.question)
        rows = await parts.deps.outbox.rows_of(session_id)
        if isinstance(rows, Failure):
            return rows
        if any(
            row.out_id == waiting.question.out_id and row.state == "sent"
            for row in rows
        ):
            # Sent before this process started, or a question the sender
            # has not got to yet would still be due.
            return await parts.sender.show_again(waiting.question)
        return None


class _Progress:
    # Shows how one turn's run is going, on a channel that can edit what it
    # showed: first some seconds in, then every few seconds, then its end.

    def __init__(
        self,
        session_id: str,
        channel: Channel,
        parts: WorkerParts,
        shown: str | None,
    ) -> None:
        self._session_id = session_id
        self._channel = channel
        self._parts = parts
        # The run whose working line is showing, from this turn or one before.
        self.shown = shown

    async def show(self) -> None:
        clock = self._parts.deps.clock
        await clock.sleep(FIRST_PROGRESS_S)
        while True:
            events = await self._parts.deps.log.read(self._session_id, 0)
            if not isinstance(events, Failure):
                run_id = open_run_id(events)
                if run_id is not None:
                    line = working_line(events, run_id, self._parts.zone)
                    await self._channel.show_progress(run_id, line)
                    self.shown = run_id
            await clock.sleep(PROGRESS_EVERY_S)

    async def finish(self) -> None:
        # Shows the end of the run shown, once it has ended. One still open
        # keeps `shown`, for the turn that carries it on.
        if self.shown is None:
            return
        events = await self._parts.deps.log.read(self._session_id, 0)
        if isinstance(events, Failure) or open_run_id(events) == self.shown:
            return
        line = finished_line(events, self.shown, self._parts.zone)
        await self._channel.show_progress(self.shown, line)
        self.shown = None
