"""The service's answer to a chat on the socket: its hello's checks, then its lines."""

import asyncio
import dataclasses
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from lamplighter.adapters.socket_terminal import (
    VERSION,
    Hello,
    SocketChannel,
    StatusAsk,
    TerminalConnection,
    UndoAsk,
)
from lamplighter.app.chat import NOT_A_ROOT, PRIVATE_LINE
from lamplighter.app.config import Instance, command_of
from lamplighter.core import (
    JobSessions,
    OpenQuestions,
    RunningSessions,
    SessionChannels,
    SessionRoots,
    result_waiting_line,
    run_intake,
    session_is_private,
)
from lamplighter.ports import (
    Capabilities,
    Channel,
    DeliveryReceipt,
    EventLog,
    Failure,
    IdSource,
    Inbound,
    Inbox,
    Outbound,
    Outbox,
    is_id,
)


def other_version(instance: Instance) -> str:
    """Give the refusal of a chat whose program is not the service's version.

    The trial shares your clone, so it is updated with your settings and
    then restarted with its own.
    """
    said = "The service runs a different version of this program."
    if instance == "main":
        return f"{said} Run lamplighter service update, or stop the service."
    restart = f"{command_of(instance)} service restart"
    return f"{said} Run lamplighter service update, then {restart}."


OTHER_VERSION = other_version("main")
BAD_ID = "The session id {session_id!r} breaks the id rule."
ON_TELEGRAM = "This session is on Telegram. Carry it on there."
ATTACHED_ELSEWHERE = "Another terminal is attached to this session."
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LinkParts:
    """What the link reads and wakes.

    `is_working(session_id)` says whether the worker is carrying that
    session on now. `status()` gives the status text. `refusing`, when
    set, is the text every hello is refused with, as in safe mode. `jobs`
    tells a job's session, whose result waiting for a terminal is named
    to any chat that attaches, with its time in `zone`. `undo` answers a
    connection that asks for an undo, from its plan to its end. `instance`
    is the service's, which the lines that say what to type name.
    """

    log: EventLog
    inbox: Inbox
    outbox: Outbox
    channels: SessionChannels
    questions: OpenQuestions
    running: RunningSessions
    ids: IdSource
    wake_worker: Callable[[], None]
    wake_sender: Callable[[], None]
    is_working: Callable[[str], bool]
    status: Callable[[], Awaitable[str]]
    refusing: str | None
    jobs: JobSessions
    zone: ZoneInfo
    undo: Callable[[TerminalConnection, UndoAsk], Awaitable[None]]
    instance: Instance = "main"


class TerminalLink:
    """The chats attached to the service, at most one for each session.

    Callers can rely on this:

    - A hello is taken only when it passes every check, and only one chat
      at a time is attached to a session.
    - A line is saved before its ack, as `take` saves it.
    - A question the session waits on is shown again to a chat that
      attaches, marked as a possible repeat.
    - A `Failure` from a store, or an exception, ends `until_failed`, so
      the service ends with it. An undo's `Failure` is the exception: it
      is said to the chat that asked, as `undo` says.
    """

    def __init__(self, parts: LinkParts) -> None:
        """Start with no chat attached."""
        self._parts = parts
        self._attached: dict[str, _Attached] = {}
        self._failed: asyncio.Future[Failure] | None = None
        # The tasks answering an undo, so a stop can end them.
        self._undoing: set[asyncio.Task[object]] = set()

    def channel_of(self, session_id: str) -> Channel | None:
        """Give the chat attached to the session, if one is, for the sender."""
        return self._attached.get(session_id)

    async def show_line(self, session_id: str, text: str) -> None:
        """Show a line of the service's own at the session's chat, if one is there."""
        attached = self._attached.get(session_id)
        if attached is not None:
            await attached.channel.show_line(text)

    async def end_undos(self) -> None:
        """End each undo being answered, as a kill would, and wait until it has ended.

        A stop calls it before it ends the worker, so no undo begins once
        the service is asked to stop. What an undo saved is carried on by
        the next start.
        """
        undoing = set(self._undoing)
        for task in undoing:
            task.cancel()
        if undoing:
            await asyncio.wait(undoing)

    async def until_failed(self) -> Failure:
        """Wait until a chat's answer meets a store that fails, and give it."""
        return await self._failure()

    async def handle(self, connection: TerminalConnection) -> None:
        """Answer one chat, from its first frame until it leaves."""
        try:
            failed = await self._answer(connection)
        except Exception as error:
            # A bug: the service ends on it, as on one in any of its tasks.
            # The first is kept, so a second does not hide it.
            if not self._failure().done():
                self._failure().set_exception(error)
            return
        if failed is not None and not self._failure().done():
            self._failure().set_result(failed)

    def _failure(self) -> asyncio.Future[Failure]:
        if self._failed is None:
            self._failed = asyncio.get_running_loop().create_future()
        return self._failed

    async def _answer(self, connection: TerminalConnection) -> Failure | None:
        first = await connection.first()
        if first is None:
            return None
        if first.v != VERSION:
            await connection.refuse(other_version(self._parts.instance))
            return None
        if isinstance(first, StatusAsk):
            await connection.answer_status(await self._parts.status())
            return None
        if self._parts.refusing is not None:
            await connection.refuse(self._parts.refusing)
            return None
        if isinstance(first, UndoAsk):
            return await self._undo(connection, first)
        return await self._hello(connection, first)

    async def _undo(self, connection: TerminalConnection, ask: UndoAsk) -> None:
        task = asyncio.current_task()
        if task is None:
            raise ValueError("a connection is answered in a task")
        self._undoing.add(task)
        try:
            await self._parts.undo(connection, ask)
        finally:
            self._undoing.discard(task)

    async def _hello(
        self, connection: TerminalConnection, hello: Hello
    ) -> Failure | None:
        parts = self._parts
        session_id = hello.session
        if session_id is not None and not is_id(session_id):
            await connection.refuse(BAD_ID.format(session_id=session_id))
            return None
        if session_id is None:
            session_id = parts.ids.new_id()
            was_private = False
        else:
            known = await self._known(session_id)
            if isinstance(known, Failure):
                return known
            if isinstance(known, str):
                await connection.refuse(known)
                return None
            was_private = known
        waiting = await self._results_waiting(session_id)
        if isinstance(waiting, Failure):
            return waiting
        # Checked with no wait since, so two hellos for one session cannot
        # both be taken.
        if session_id in self._attached:
            await connection.refuse(ATTACHED_ELSEWHERE)
            return None
        private = hello.private or was_private
        attached = _Attached(SocketChannel(session_id, private, connection), parts)
        self._attached[session_id] = attached
        try:
            lines = (*_first_lines(private), *waiting)
            await connection.attach(session_id, private, lines)
            return await self._serve(attached)
        finally:
            del self._attached[session_id]

    async def _results_waiting(self, attaching: str) -> tuple[str, ...] | Failure:
        # One line for each other job's session whose result waits in the
        # outbox for a terminal.
        due = await self._parts.outbox.due()
        if isinstance(due, Failure):
            return due
        lines: list[str] = []
        named: set[str] = {attaching}
        for out in due:
            if out.session_id in named:
                continue
            named.add(out.session_id)
            row = await self._parts.jobs.row_of(out.session_id)
            if isinstance(row, Failure):
                return row
            if row is not None and row.deliver_to == "terminal":
                lines.append(result_waiting_line(row, self._parts.zone))
        return tuple(lines)

    async def _known(self, session_id: str) -> str | bool | Failure:
        # Why a terminal may not attach to the session, or else whether
        # the session is private.
        parts = self._parts
        name = await parts.channels.channel_of(session_id)
        if isinstance(name, Failure):
            return name
        if name == "telegram":
            return ON_TELEGRAM
        root = await SessionRoots(parts.log).root_of(session_id)
        if isinstance(root, Failure):
            return root
        if root != session_id:
            # Nothing a child says is shown but in its root's chat.
            return NOT_A_ROOT.format(id=session_id, root=root)
        events = await parts.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        return session_is_private(events)

    async def _serve(self, attached: "_Attached") -> Failure | None:
        parts = self._parts
        channel = attached.channel
        shown = await self._question_again(channel)
        if shown is not None:
            return shown
        # Replies that waited for a chat go now, and lines saved before go
        # on being carried.
        parts.wake_sender()
        parts.wake_worker()
        if not parts.is_working(channel.session_id):
            await channel.show_prompt()
        return await run_intake(
            attached,
            parts.inbox,
            parts.log,
            parts.running,
            parts.wake_worker,
            lambda: None,
        )

    async def _question_again(self, channel: SocketChannel) -> Failure | None:
        question = self._parts.questions.of(channel.session_id)
        if question is None:
            return None
        rows = await self._parts.outbox.rows_of(question.session_id)
        if isinstance(rows, Failure):
            return rows
        if not any(r.out_id == question.out_id and r.state == "sent" for r in rows):
            # Not sent yet: the sender sends it to this chat in its turn.
            return None
        sent = await channel.send(dataclasses.replace(question, maybe_duplicate=True))
        if isinstance(sent, Failure):
            _log.warning("A question shown again to a terminal failed: %s", sent.kind)
        return None


def _first_lines(private: bool) -> tuple[str, ...]:
    return (PRIVATE_LINE,) if private else ()


class _Attached:
    # One attached chat as the sender and the intake use it. Satisfies
    # Channel: each message shown is followed by the prompt when the
    # session is not being carried on, so the prompt comes once the run's
    # last message is shown.

    def __init__(self, channel: SocketChannel, parts: LinkParts) -> None:
        self.channel = channel
        self._parts = parts

    @property
    def capabilities(self) -> Capabilities:
        return self.channel.capabilities

    def receive(self) -> AsyncGenerator[Inbound]:
        return self.channel.receive()

    async def ack(self, native_id: str) -> None:
        await self.channel.ack(native_id)

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        sent = await self.channel.send(out)
        if not isinstance(sent, Failure) and not self._parts.is_working(
            self.channel.session_id
        ):
            await self.channel.show_prompt()
        return sent

    async def show_progress(self, run_id: str, text: str) -> None:
        await self.channel.show_progress(run_id, text)
