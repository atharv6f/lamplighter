"""The chat command: talk to one session in the terminal."""

import asyncio
import dataclasses
import logging
import os
import signal
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn, TextIO

from lamplighter.adapters import TerminalChannel
from lamplighter.adapters.socket_terminal import SOCKET_FILE
from lamplighter.app.built_configs import BuiltConfigs
from lamplighter.app.config import Config, Place
from lamplighter.app.config_record import config_record
from lamplighter.app.ctrl_c import CtrlC
from lamplighter.app.model_set import ModelSet
from lamplighter.app.policy_settings import check_rules
from lamplighter.app.progress import progress_lines
from lamplighter.app.single_instance import lock_store
from lamplighter.app.socket_client import attach
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.core import (
    CLAIMS_REF,
    DailyCaps,
    Deps,
    MemorySettings,
    Observers,
    OutOfUse,
    RunningSessions,
    RunSpec,
    TraceProjector,
    TurnParts,
    Wake,
    config_id,
    drive,
    front_texts,
    pass_to_the_end,
    project_while_open,
    run_config_id,
    run_intake,
    session_is_private,
    take,
    unfinished_work,
    unsupported,
    with_memory,
)
from lamplighter.ports import (
    JOBS_CHANNEL,
    BlobStore,
    Check,
    CheckRef,
    Clock,
    Command,
    ConfigStore,
    EffectLedger,
    Event,
    EventLog,
    Executor,
    Failure,
    IdSource,
    Inbox,
    MemoryStore,
    Outbox,
    RolloutLedger,
    ToolEntry,
    ToolProvider,
    TraceCursor,
    TraceSink,
    Undoer,
    config_record_id,
    is_id,
)

_log = logging.getLogger(__name__)

LOCK_HELD = "Another lamplighter process is using this store."
JOB_RUN_WAITS = (
    "A job's run waits to start in this session, and only the service starts"
    " it, with the job's own check and budgets. Start the service with"
    " lamplighter service start service, then run this chat again."
)
UNSETTLED = (
    "Actions whose outcome is not known: {n}."
    " List them with: lamplighter store sessions"
)
NO_WALL = (
    "The sandbox is not available: {message} Commands and searches will fail."
    " File tools and web_fetch still work."
)
WAITING = (
    "Session {id} has unfinished work."
    " Carry it on with: lamplighter chat --session {id}"
)
PRIVATE_LINE = (
    "This session is private: only models on this Mac are used, and web access is off."
)
LEAVING = "Exiting now. The next start carries on from what is saved."
LEAVE_CODE = 130
# The setting is not shown: it failed the rule, so it may hold anything.
OFF_THIS_MAC = (
    "Traces go only to a trace store on this Mac. traces.phoenix_url must be"
    " http://127.0.0.1: and a port, such as http://127.0.0.1:6006."
)
NOT_SENT = (
    "Spans are not being sent: {message} Runs go on, and the spans are sent"
    " once this is cured."
)
SENDING_STOPPED = (
    "Sending spans stopped: {message} This chat sends no more spans."
    " Try: lamplighter traces export"
)
PROJECTOR_RAISED = (
    "Sending spans stopped after an error in the projector. The chat goes on."
)
# The signals that end the chat at once: the terminal closed, or a `kill`.
_ENDINGS = (signal.SIGHUP, signal.SIGTERM)
# The command that brings on the wall's self-test before the first message.
_FIRST_COMMAND = ("/usr/bin/true",)
_FIRST_COMMAND_MS = 5_000
# A frame from the service holds a saved record, and a byte of it takes at
# most six in JSON, as a control character's escape.
_ESCAPED_BYTES = 8


@dataclass(frozen=True)
class Stores:
    """The stores on one opened store file, and how to close that file.

    `looks_secret` is the rule that keeps a secret out of memory: a secret
    in use, which the stores' scan knows, or the shape of one.
    """

    log: EventLog
    inbox: Inbox
    outbox: Outbox
    ledger: EffectLedger
    blobs: BlobStore
    memory: MemoryStore
    looks_secret: Callable[[str], str | None]
    close: Callable[[], None]


@dataclass(frozen=True)
class Tooling:
    """The tools, and the executor that runs their commands behind the wall.

    `undoer` puts back what the tools did in the work folder, for an undo
    you said yes to. Tools that never undo, such as a test's, leave it out.
    `check` runs a job's own check on the work folder, for a job's run
    that the service or a chat on its session carries on. Tools that never
    run a job's session, such as a trial's, leave it out.
    """

    tools: ToolProvider
    executor: Executor
    undoer: Undoer | None = None
    check: Check | None = None


@dataclass(frozen=True)
class ChatParts:
    """What a chat is built from beside the settings. A test gives its own.

    The store, the tools and the terminal are given as functions, because
    the store is opened only once the folder is locked, the tools are made
    only once their folders are, with the store's blobs, and the terminal is
    made only once the session id is known. The chat sends the spans of
    the log to `sink` and keeps how far it got in `cursor`. `code_revision`
    names the code this process runs, and every run saves it. `models`
    builds a config's model clients and their health checks. `tooling`
    builds a config's tools, and `private_tooling` the same tools with web
    access closed, for a private session. `rollout` is the rollout ledger,
    read before each turn, for the config a run that starts takes, and
    before each step of a run, so a run on a config taken out of use ends.
    `configs` holds each stored config, which `place` turns into settings
    for this Mac.
    """

    models: Callable[[Config], ModelSet]
    tooling: Callable[[Config, BlobStore], Tooling]
    private_tooling: Callable[[Config, BlobStore], Tooling]
    clock: Clock
    ids: IdSource
    open_stores: Callable[[Path], Stores | Failure]
    terminal: Callable[[str], TerminalChannel]
    writer: TextIO
    errors: TextIO
    sink: TraceSink
    cursor: TraceCursor
    code_revision: str
    rollout: RolloutLedger
    configs: ConfigStore
    place: Place


def chat(
    config: Config, session_id: str | None, parts: ChatParts, private: bool = False
) -> int:
    """Talk to one session until the input ends, and give the exit code.

    With no session id a new session is started. When the service runs,
    the chat attaches to it through the socket in the store, and the
    service carries the session on. Otherwise a trace store that is not
    on this Mac is refused before anything is made. The store folder is
    made and locked before the store is opened, so a second process is
    refused before it touches anything. `private` keeps every call of the
    session on this Mac. A session that was private once stays so, with or
    without it.
    """
    if session_id is not None and not is_id(session_id):
        return _refused(f"The session id {session_id!r} breaks the id rule.", parts)
    folder = Path(config.store.dir)
    attached = asyncio.run(
        attach(
            folder / SOCKET_FILE,
            session_id,
            private,
            parts.terminal,
            parts.writer,
            parts.errors,
            _ESCAPED_BYTES * config.store.max_record_bytes,
        )
    )
    if attached is not None:
        return attached
    if parts.sink.leaves_this_mac:
        return _refused(OFF_THIS_MAC, parts)
    held = lock_store(folder)
    if held is None:
        return _refused(LOCK_HELD, parts)
    try:
        return _open_and_serve(config, folder, session_id, private, parts)
    finally:
        # The process ends straight after, which would free the lock too.
        # Freeing it here lets a test hold more than one chat in a process.
        os.close(held)


def _open_and_serve(
    config: Config,
    folder: Path,
    session_id: str | None,
    private: bool,
    parts: ChatParts,
) -> int:
    stores = parts.open_stores(folder)
    if isinstance(stores, Failure):
        return _refused(stores.message, parts)
    try:
        refused = make_tool_folders(config.tools)
        if refused is not None:
            return _refused(refused, parts)
        # Read before the tools are built, so a private session never gets
        # the web, even for a moment.
        was_private = asyncio.run(_was_private(stores, session_id))
        if isinstance(was_private, Failure):
            return _refused(was_private.message, parts)
        private = private or was_private
        build = parts.private_tooling if private else parts.tooling
        tooling = _checked_tooling(config, build(config, stores.blobs))
        if isinstance(tooling, Failure):
            return _refused(tooling.message, parts)
        served = _serve(config, stores, tooling, session_id, private, parts)
        return asyncio.run(served)
    finally:
        stores.close()


def _checked_tooling(config: Config, tooling: Tooling) -> Tooling | Failure:
    """Give `tooling`, or a failure when the settings' rules do not fit its tools.

    Raises ValueError for a tool whose schema the argument check cannot read.
    """
    check_schemas(tooling.tools)
    try:
        check_rules(config.policy.rules, listed(tooling.tools, config.memory))
    except ValueError as wrong:
        # A rule that fits no tool, or a tool with a memory tool's name,
        # is a mistake in the settings file.
        return Failure(
            kind="invalid_input", effect="none", message=str(wrong), source="config"
        )
    return tooling


async def _was_private(stores: Stores, session_id: str | None) -> bool | Failure:
    if session_id is None:
        return False
    events = await stores.log.read(session_id, 0)
    return events if isinstance(events, Failure) else session_is_private(events)


async def _serve(
    config: Config,
    stores: Stores,
    tooling: Tooling,
    session_id: str | None,
    private: bool,
    parts: ChatParts,
) -> int:
    waiting = await _waiting_elsewhere(stores, session_id)
    if isinstance(waiting, Failure):
        return _refused(waiting.message, parts)
    refusal = await _job_run_waits(stores, session_id)
    if refusal is not None:
        return _refused(refusal, parts)
    unsettled, others = waiting
    for line in config.own.refused:
        parts.errors.write(line + "\n")
    if session_id is None:
        session_id = parts.ids.new_id()
        parts.writer.write(f"Session {session_id}\n")
    terminal = parts.terminal(session_id)
    if private:
        terminal.show_line(PRIVATE_LINE)
    if unsettled:
        terminal.show_line(UNSETTLED.format(n=unsettled))
    for other in others:
        terminal.show_line(WAITING.format(id=other))
    no_wall = await _wall_is_down(config, tooling.executor)
    if no_wall is not None:
        terminal.show_line(NO_WALL.format(message=no_wall.message))
    runs = ChatConfigs(stores, private, parts, progress_lines(terminal.show_line))
    first = runs.start_on(config, tooling)
    projector = TraceProjector(stores.log, parts.sink, parts.cursor)
    failed = await _talk(
        session_id, first.deps, runs, terminal, runs.kill_all, projector
    )
    return 0 if failed is None else _refused(failed.message, parts)


class ChatConfigs:
    """The spec and parts a chat's runs take on each config, each built once.

    A run takes the config `run_config_id` gives. Every config shares the
    chat's stores, its running sessions and its daily caps, which are about
    your day and not about one config. `kill_all` ends the commands of the
    tools of every config built.
    """

    def __init__(
        self,
        stores: Stores,
        private: bool,
        parts: ChatParts,
        observers: Observers,
    ) -> None:
        """Build on `stores` and `parts`, with the web closed when `private`."""
        self._stores = stores
        self._private = private
        self._parts = parts
        self._observers = observers
        self._running = RunningSessions()
        self._caps = DailyCaps(
            stores.log,
            parts.clock,
            parts.place.service.daily_dollars,
            parts.place.service.daily_runs,
        )
        self._toolings: list[Tooling] = []
        self._built = BuiltConfigs(self._build, parts.configs, parts.place)

    def start_on(self, config: Config, tooling: Tooling) -> TurnParts:
        """Keep the parts of the config the chat started on, built on `tooling`."""
        made = self._turn_parts(config, tooling)
        self._built.keep(made.spec.portable_config_id, made)
        return made

    async def __call__(self, events: Sequence[Event]) -> TurnParts | Failure:
        """Give the parts of the next turn of the session whose log is `events`."""
        config_id = await run_config_id(self._parts.rollout, events, None)
        if isinstance(config_id, Failure):
            return config_id
        return await self._built(config_id)

    def kill_all(self) -> None:
        """End the commands of every config's tools."""
        for tooling in self._toolings:
            tooling.executor.kill_all()

    def _build(self, config: Config) -> TurnParts | Failure:
        build = self._parts.private_tooling if self._private else self._parts.tooling
        tooling = _checked_tooling(config, build(config, self._stores.blobs))
        if isinstance(tooling, Failure):
            return tooling
        return self._turn_parts(config, tooling)

    def _turn_parts(self, config: Config, tooling: Tooling) -> TurnParts:
        self._toolings.append(tooling)
        parts = self._parts
        stores = self._stores
        models = parts.models(config)
        deps = Deps(
            log=stores.log,
            inbox=stores.inbox,
            outbox=stores.outbox,
            models=models.clients,
            health=models.health,
            tools=tooling.tools,
            ledger=stores.ledger,
            blobs=stores.blobs,
            memory=stores.memory,
            clock=parts.clock,
            ids=parts.ids,
            observers=self._observers,
            running=self._running,
            looks_secret=stores.looks_secret,
            daily_cap=self._caps,
            undoer=tooling.undoer,
            out_of_use=OutOfUse(parts.rollout),
            # A chat on a job's session may carry on the job's run, which is
            # judged by the job's own check.
            check=tooling.check,
        )
        spec = run_spec(config, tooling, parts.code_revision, self._private)
        return TurnParts(spec, deps)


async def _talk(
    session_id: str,
    deps: Deps,
    turn_parts: Callable[[Sequence[Event]], Awaitable[TurnParts | Failure]],
    terminal: TerminalChannel,
    kill_all: Callable[[], None],
    projector: TraceProjector,
) -> Failure | None:
    """Run the intake and the driver, with Ctrl-C handled, until both end.

    A closed terminal or a plain `kill` ends the process at once, as a
    second Ctrl-C does, once the commands still running are killed. The
    projector runs beside them, and makes its last passes while the
    handlers are still in place, so a signal then still ends the process
    the same way.
    """
    wake = Wake()

    async def stop() -> None:
        stopped = await take(
            terminal.stop_message(), deps.inbox, terminal, deps.running, wake.wake
        )
        if stopped is not None:
            terminal.show_line(stopped.message)

    keys = CtrlC(
        session_id,
        deps.running,
        stop,
        wake.end_input,
        lambda: leave_now(terminal, kill_all),
    )
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGINT, keys.pressed)
    for ending in _ENDINGS:
        loop.add_signal_handler(ending, _ended_by, ending, kill_all)
    projecting = _start_projecting(projector, deps.clock, terminal.show_line)
    try:
        intake = asyncio.ensure_future(
            run_intake(terminal, deps.inbox, deps.running, wake.wake, wake.end_input)
        )
        try:
            driven = await drive(
                session_id,
                deps,
                turn_parts,
                terminal,
                wake,
                terminal.show_prompt,
                terminal.show_line,
            )
        finally:
            # The input may still be open, as after Ctrl-C at the prompt.
            intake.cancel()
        await asyncio.wait([intake])
        await _stop_projecting(projecting, projector, deps.clock, terminal.show_line)
    finally:
        projecting.cancel()
        for handled in (signal.SIGINT, *_ENDINGS):
            loop.remove_signal_handler(handled)
    if driven is not None:
        return driven
    return None if intake.cancelled() else intake.result()


def _start_projecting(
    projector: TraceProjector, clock: Clock, show_line: Callable[[str], None]
) -> asyncio.Task[None]:
    """Start sending spans for as long as the chat lives, each failure told once."""

    def first_failure(failure: Failure) -> None:
        show_line(NOT_SENT.format(message=failure.message))

    def ended(failure: Failure) -> None:
        show_line(SENDING_STOPPED.format(message=failure.message))

    loop = project_while_open(projector.run_pass, clock, first_failure, ended)
    return asyncio.ensure_future(_guarded(loop, show_line))


async def _stop_projecting(
    projecting: asyncio.Task[None],
    projector: TraceProjector,
    clock: Clock,
    show_line: Callable[[str], None],
) -> None:
    """Cancel the task, and if it was still alive, send what is left."""
    # A task that ended by itself ended on a failure or a bug, and a last
    # pass would meet the same again.
    alive = not projecting.done()
    projecting.cancel()
    await asyncio.wait([projecting])
    if alive:
        await _guarded(pass_to_the_end(projector.run_pass, clock), show_line)


async def _guarded(work: Awaitable[None], show_line: Callable[[str], None]) -> None:
    # The projector raising is a bug in it, and it must not reach a run.
    try:
        await work
    except Exception:
        _log.exception("The projector raised.")
        show_line(PROJECTOR_RAISED)


def leave_now(terminal: TerminalChannel, kill_all: Callable[[], None]) -> NoReturn:
    """Say so, kill the commands, and leave at once, with no clean-up that could hang.

    The saved state needs none: leaving here is the same as a kill, and the
    next start carries on from what is saved. A command is in a session of
    its own, so nothing else would end it.
    """
    terminal.show_line(LEAVING)
    kill_all()
    os._exit(LEAVE_CODE)


def _ended_by(ending: signal.Signals, kill_all: Callable[[], None]) -> NoReturn:
    # The terminal may be gone, so nothing is shown.
    kill_all()
    os._exit(128 + ending)


async def _waiting_elsewhere(
    stores: Stores, session_id: str | None
) -> tuple[int, list[str]] | Failure:
    """Give the count of unsettled actions and the other sessions with work.

    Work waits in a run or an undo that has not ended, a message not yet
    routed, or a reply not yet sent. An action whose outcome is not known no longer
    stops the start: the loop settles its own session's in its first
    passes, and the count tells the person about the rest.
    """
    work = await unfinished_work(stores.log, stores.ledger)
    if isinstance(work, Failure):
        return work
    unsettled = len(work.other_effects) + sum(
        len(open_.effects) for open_ in work.sessions
    )
    pending = await stores.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    due = await stores.outbox.due()
    if isinstance(due, Failure):
        return due
    waiting = (
        {open_.session.session_id for open_ in work.sessions}
        | {row.inbound.conversation for row in pending}
        | {out.session_id for out in due}
    )
    return unsettled, sorted(waiting - {session_id})


async def _job_run_waits(stores: Stores, session_id: str | None) -> str | None:
    # Why the chat may not start on this session, or None. A chat's spec is
    # its own, so the run a job's brief started here would be judged by the
    # claim check under the chat's budgets.
    if session_id is None:
        return None
    pending = await stores.inbox.pending()
    if isinstance(pending, Failure):
        return pending.message
    waits = any(
        row.inbound.conversation == session_id and row.inbound.channel == JOBS_CHANNEL
        for row in pending
    )
    return JOB_RUN_WAITS if waits else None


async def _wall_is_down(config: Config, executor: Executor) -> Failure | None:
    """Run one command, which brings on the wall's self-test, and say if it failed."""
    first = Command(
        argv=_FIRST_COMMAND,
        cwd=config.tools.work_dir,
        env={},
        profile="read_only",
        wall_ms=_FIRST_COMMAND_MS,
        capture_bytes=1_000,
    )
    ran = await executor.run(first)
    if isinstance(ran, Failure) and ran.kind == "unavailable":
        return ran
    return None


def listed(tools: ToolProvider, memory: MemorySettings) -> dict[str, ToolEntry]:
    """Give the entry of each tool a run lists by its name, memory's with them.

    Raises ValueError when memory is on and a tool has the name of one of
    memory's tools.
    """
    return {entry.spec.name: entry for entry in with_memory(tools.list_tools(), memory)}


def check_schemas(tools: ToolProvider) -> None:
    """Raise ValueError if a tool's schema has a part the argument check cannot read.

    The tools are this repo's own code, so such a schema is a bug, and the
    chat does not start with a check that would pass what it never read.
    """
    for entry in tools.list_tools():
        found = unsupported(entry.spec.arguments_schema)
        if found:
            named = ", ".join(found)
            raise ValueError(
                f"the argument check cannot read the schema of {entry.spec.name}:"
                f" {named}"
            )


def run_spec(
    config: Config,
    tooling: Tooling,
    code_revision: str,
    private: bool,
    check: CheckRef = CLAIMS_REF,
    max_repairs: int = 0,
) -> RunSpec:
    """Build the spec every run of this process keeps, with its two config ids.

    The portable id is the id a stored config is kept under, and for one
    read from the settings file the id its record would be stored under.

    `chat` and a trial of the bench both build their spec here, so one
    settings file gives one front and one tool list in both. `private` says
    the runs may use only models whose calls stay on this Mac. The spec is
    a chat's, with the protected paths of the settings: a trial puts its
    own kind and adds its own paths, neither of which is in a config id.
    `check` is the claim check but for a job's run, which names its own,
    and `max_repairs` is 0 but for a job's run, which may be repaired.
    """
    run = config.run
    wall = tooling.executor.wall()
    tools = tooling.tools.list_tools()
    tool_settings = dataclasses.asdict(config.tools)
    own = config.own
    return RunSpec(
        config_id=config_id(
            config.models,
            config.routes,
            run,
            tools,
            tool_settings,
            wall,
            private,
            config.context,
            own.files,
            config.policy,
            config.memory,
            check,
            max_repairs,
        ),
        portable_config_id=(
            config_record_id(config_record(config))
            if config.stored_as is None
            else config.stored_as
        ),
        code_revision=code_revision,
        models=tuple(entry.named() for entry in config.models),
        routes=config.routes,
        private=private,
        system_texts=front_texts(run.system, own.instructions, own.index()),
        context=config.context,
        max_steps=run.max_steps,
        max_seconds=run.max_seconds,
        max_tokens=run.max_tokens,
        max_micro_dollars=run.max_micro_dollars,
        model_max_output=run.model_max_output,
        model_deadline_ms=run.model_deadline_ms,
        model_retries=run.model_retries,
        cancel_bound_ms=run.cancel_bound_ms,
        wall=wall,
        rules=config.policy.rules,
        approval_ms=config.policy.approval_minutes * 60_000,
        protected=config.protected,
        work_dir=os.path.realpath(config.tools.work_dir),
        kind="chat",
        memory=config.memory if config.memory.enabled else None,
        tool_descriptions=own.tool_descriptions,
        check=check,
        max_repairs=max_repairs,
        wake=None,
    )


def _refused(message: str, parts: ChatParts) -> int:
    parts.errors.write(message + "\n")
    return 1
