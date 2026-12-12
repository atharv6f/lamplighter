"""The service's answer to a chat on the socket: its hello's checks, then its lines."""

import asyncio
import dataclasses
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import aclosing
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from lamplighter.adapters.socket_terminal import (
    VERSION,
    CodeAsk,
    CodeOnAsk,
    DiscardAsk,
    Hello,
    HoldersAsk,
    ReviewAsk,
    SocketChannel,
    StatusAsk,
    TerminalConnection,
    UndoAsk,
)
from lamplighter.app.chat import NOT_A_ROOT, PRIVATE_LINE
from lamplighter.app.config import Instance, command_of
from lamplighter.app.session_kind import session_kind
from lamplighter.core import (
    MAC_CHANNEL,
    PHONE_CHANNEL,
    JobSessions,
    OpenQuestions,
    ReplyPlaces,
    RunningSessions,
    SessionRoots,
    result_waiting_line,
    run_intake,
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
    PullAsk,
    WorkspaceAsk,
    WorkspaceRequest,
    is_branch_name,
    is_id,
    session_workspace_id,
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
ON_MAC_APP = "This session is in the Mac app. Carry it on there."
ATTACHED_ELSEWHERE = "Another terminal is attached to this session."
CODING_NOT_PRIVATE = (
    "Session {id} is a coding session that is not private. A private run"
    " would mark its copy private for good, and with it every session that"
    " works in it, so one started on Telegram could no longer answer there."
    " Carry it on without --private, or start a private one with lamplighter"
    " code --private."
)
NO_REPOSITORY = "No repository named {repo} is in your code settings."
NOT_A_BRANCH = "{base!r} is not a branch name git takes."
HOLDERS_UNKNOWN = (
    "The workspaces are not listed until the service has read which runs"
    " hold them, which it does not do in safe mode."
)
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LinkParts:
    """What the link reads and wakes.

    `is_working(session_id)` says whether a worker of either lane is
    carrying that session on now. `status()` gives the status text.
    `refusing`, when set, is the text every hello, undo, code, review,
    holders and discard ask is refused with, as in safe mode. `jobs` tells
    a job's session, whose result waiting for a terminal is named to any
    chat that attaches, with its time in the zone `zone` gives now.
    `undo` answers a connection that asks for an undo, from its plan to its
    end. `holders()` gives each copy an open run holds, by its id, with that
    run's session, or None while that is not known. `discard` answers a
    connection that asks for a copy to be discarded, to its end.
    `copy_for(workspace_id, private)` gives the ask for an existing copy
    that a new session's first line carries, as the copy's record has it,
    or the text that refuses it. `default_branches` gives each repository
    of your code settings its default branch, by its name, which a review
    is made against when its ask names none. `instance` is the service's,
    which the lines that say what to type name.
    """

    log: EventLog
    inbox: Inbox
    outbox: Outbox
    channels: ReplyPlaces
    questions: OpenQuestions
    running: RunningSessions
    ids: IdSource
    wake_worker: Callable[[], None]
    wake_sender: Callable[[], None]
    is_working: Callable[[str], bool]
    status: Callable[[], Awaitable[str]]
    refusing: str | None
    jobs: JobSessions
    zone: Callable[[], ZoneInfo]
    undo: Callable[[TerminalConnection, UndoAsk], Awaitable[None]]
    holders: Callable[[], dict[str, str] | None]
    discard: Callable[[TerminalConnection, DiscardAsk], Awaitable[None]]
    copy_for: Callable[[str, bool], Awaitable[WorkspaceAsk | str]]
    default_branches: Mapping[str, str]
    instance: Instance = "main"


class TerminalLink:
    """The chats attached to the service, at most one for each session.

    Callers can rely on this:

    - A hello is taken only when it passes every check, and only one chat
      at a time is attached to a session.
    - A line is saved before its ack, as `take` saves it.
    - A question the session waits on is shown again to a chat that
      attaches, marked as a possible repeat.
    - A chat that asks to code is attached to a new session, and the
      first line typed in it, and no other, asks for the copy.
    - A `Failure` from a store, or an exception, ends `until_failed`, so
      the service ends with it. An undo's `Failure` is the exception: it
      is said to the chat that asked, as `undo` says.
    """

    def __init__(self, parts: LinkParts) -> None:
        """Start with no chat attached."""
        self._parts = parts
        self._attached: dict[str, _Attached] = {}
        self._failed: asyncio.Future[Failure] | None = None
        # The tasks answering an undo or a discard, each of which waits for
        # the workers' turns to end, so a stop can end them.
        self._between_turns: set[asyncio.Task[object]] = set()

    def channel_of(self, session_id: str) -> Channel | None:
        """Give the chat attached to the session, if one is, for the sender."""
        return self._attached.get(session_id)

    async def show_line(self, session_id: str, text: str) -> None:
        """Show a line of the service's own at the session's chat, if one is there."""
        attached = self._attached.get(session_id)
        if attached is not None:
            await attached.channel.show_line(text)

    async def end_asks_between_turns(self) -> None:
        """End each undo and discard being answered, as a kill would, and wait for it.

        A stop calls it before it ends the workers, so no undo or discard
        begins once the service is asked to stop. What an undo saved is
        carried on by the next start, and a discard cut off is finished by
        the next discard of that copy.
        """
        waiting = set(self._between_turns)
        for task in waiting:
            task.cancel()
        if waiting:
            await asyncio.wait(waiting)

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
        if isinstance(first, HoldersAsk):
            await self._holders(connection)
            return None
        if isinstance(first, UndoAsk):
            await self._between(self._parts.undo(connection, first))
            return None
        if isinstance(first, DiscardAsk):
            await self._between(self._parts.discard(connection, first))
            return None
        return await self._start(connection, first)

    async def _start(
        self,
        connection: TerminalConnection,
        first: Hello | CodeAsk | ReviewAsk | CodeOnAsk,
    ) -> Failure | None:
        # The asks that attach a chat to a session.
        if isinstance(first, CodeAsk):
            return await self._code(connection, first)
        if isinstance(first, ReviewAsk):
            return await self._review(connection, first)
        if isinstance(first, CodeOnAsk):
            return await self._code_on(connection, first)
        return await self._hello(connection, first)

    async def _holders(self, connection: TerminalConnection) -> None:
        holders = self._parts.holders()
        if holders is None:
            await connection.refuse(HOLDERS_UNKNOWN)
        else:
            await connection.answer_holders(holders)

    async def _between(self, answer: Awaitable[None]) -> None:
        # Gives an answer that waits for the workers' turns, kept where a
        # stop can end it.
        task = asyncio.current_task()
        if task is None:
            raise ValueError("a connection is answered in a task")
        self._between_turns.add(task)
        try:
            await answer
        finally:
            self._between_turns.discard(task)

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
            private = hello.private
        else:
            known = await self._known(session_id, hello.private)
            if isinstance(known, Failure):
                return known
            if isinstance(known, str):
                await connection.refuse(known)
                return None
            private = known
        return await self._attach(connection, session_id, private, None, None)

    async def _code(
        self, connection: TerminalConnection, ask: CodeAsk
    ) -> Failure | None:
        # The session is new, so the copy's id worked out from it names no
        # copy yet. Whether the repository is in your settings is for the
        # coding lane to say, as it is for every coding session.
        session_id = self._parts.ids.new_id()
        request = WorkspaceRequest(
            repo=ask.repo,
            base=ask.base,
            head=None,
            mode="code",
            pull=None,
            private=ask.private,
            head_is_own=True,
            job=None,
        )
        workspace = WorkspaceAsk(session_workspace_id(session_id), request)
        return await self._attach(connection, session_id, ask.private, workspace, None)

    async def _review(
        self, connection: TerminalConnection, ask: ReviewAsk
    ) -> Failure | None:
        # The repository is checked here, as its default branch is part of
        # the ask, and the base, so a name git refuses makes no session;
        # whether it has a remote and a GitHub name is for the coding lane
        # to say, as it is for every review. The first line is
        # put for you, as a review needs no words of yours to start.
        default = self._parts.default_branches.get(ask.repo)
        if default is None:
            await connection.refuse(NO_REPOSITORY.format(repo=ask.repo))
            return None
        if ask.base is not None and not is_branch_name(ask.base):
            await connection.refuse(NOT_A_BRANCH.format(base=ask.base))
            return None
        session_id = self._parts.ids.new_id()
        review = PullAsk(ask.repo, ask.pull, default if ask.base is None else ask.base)
        workspace = WorkspaceAsk(session_workspace_id(session_id), None, review)
        first = f"[Review pull request #{ask.pull} of {ask.repo}.]"
        return await self._attach(connection, session_id, False, workspace, first)

    async def _code_on(
        self, connection: TerminalConnection, ask: CodeOnAsk
    ) -> Failure | None:
        # The copy's id and request are its record's, so the coding lane
        # makes no new copy: it hands the new session the one there is.
        copy = await self._parts.copy_for(ask.workspace, ask.private)
        if isinstance(copy, str):
            await connection.refuse(copy)
            return None
        session_id = self._parts.ids.new_id()
        return await self._attach(connection, session_id, ask.private, copy, None)

    async def _attach(
        self,
        connection: TerminalConnection,
        session_id: str,
        private: bool,
        workspace: WorkspaceAsk | None,
        first: str | None,
    ) -> Failure | None:
        # `workspace` is the copy the first line asks for, if any, and
        # `first` that line's text when the service puts it, not you.
        parts = self._parts
        waiting = await self._results_waiting(session_id)
        if isinstance(waiting, Failure):
            return waiting
        # Checked with no wait since, so two hellos for one session cannot
        # both be taken.
        if session_id in self._attached:
            await connection.refuse(ATTACHED_ELSEWHERE)
            return None
        channel = SocketChannel(session_id, private, connection)
        put = None if first is None else channel.line(parts.ids.new_id(), first)
        attached = _Attached(channel, parts, workspace, put)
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
        # One zone for every line: you may change yours while rows are read.
        zone = self._parts.zone()
        for out in due:
            if out.session_id in named:
                continue
            named.add(out.session_id)
            row = await self._parts.jobs.row_of(out.session_id)
            if isinstance(row, Failure):
                return row
            if row is not None and row.deliver_to == "terminal":
                lines.append(result_waiting_line(row, zone))
        return tuple(lines)

    async def _known(self, session_id: str, private: bool) -> str | bool | Failure:
        # Why a terminal may not attach to the session, or else whether
        # the session is private once attached: `private` is whether the
        # chat asks it to be. A line still waiting counts, as its run will
        # be private.
        parts = self._parts
        name = await parts.channels.channel_of(session_id)
        if isinstance(name, Failure):
            return name
        if name == PHONE_CHANNEL:
            return ON_TELEGRAM
        if name == MAC_CHANNEL:
            return ON_MAC_APP
        root = await SessionRoots(parts.log).root_of(session_id)
        if isinstance(root, Failure):
            return root
        if root != session_id:
            # Nothing a child says is shown but in its root's chat.
            return NOT_A_ROOT.format(id=session_id, root=root)
        kind = await session_kind(parts.log, parts.inbox, session_id)
        if isinstance(kind, Failure):
            return kind
        if private and kind.coding and not kind.private:
            # A run made private marks its copy private for good, and other
            # sessions may work in that copy. A coding session that is not
            # private has a copy that is not either, as only a private
            # session's request or run makes a copy private.
            return CODING_NOT_PRIVATE.format(id=session_id)
        return private or kind.private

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
        # A line the service puts starts a run, as one you type would, so the
        # chat shows no prompt: at a prompt Ctrl-C would leave the chat as
        # the run starts, not stop it. The run's reply brings the prompt.
        if not parts.is_working(channel.session_id) and not attached.puts_a_line:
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
    # last message is shown. A coding chat's first message line carries
    # the copy it asks for: that message starts the session's first run.
    # A review's first line is put by the service, before any you type.

    def __init__(
        self,
        channel: SocketChannel,
        parts: LinkParts,
        workspace: WorkspaceAsk | None,
        first: Inbound | None,
    ) -> None:
        self.channel = channel
        self._parts = parts
        self._workspace = workspace
        self._first = first

    @property
    def capabilities(self) -> Capabilities:
        return self.channel.capabilities

    @property
    def puts_a_line(self) -> bool:
        # Whether a line the service puts is still to be given.
        return self._first is not None

    async def receive(self) -> AsyncGenerator[Inbound]:
        if self._first is not None:
            first, self._first = self._first, None
            yield dataclasses.replace(first, workspace=self._workspace)
            self._workspace = None
        async with aclosing(self.channel.receive()) as typed:
            async for inbound in typed:
                if self._workspace is not None and inbound.kind == "message":
                    inbound = dataclasses.replace(inbound, workspace=self._workspace)
                    self._workspace = None
                yield inbound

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
