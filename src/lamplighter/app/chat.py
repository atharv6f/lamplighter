"""The chat command: talk to one session in the terminal."""

import asyncio
import dataclasses
import logging
import os
import signal
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn, TextIO, cast
from zoneinfo import ZoneInfo

from lamplighter.adapters import TerminalChannel
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app.built_configs import BuiltConfigs, no_servers_read
from lamplighter.app.child_tools import ChildToolsMap, OpenChild
from lamplighter.app.children import session_children
from lamplighter.app.config import Config, Place
from lamplighter.app.config_record import config_record
from lamplighter.app.ctrl_c import CtrlC
from lamplighter.app.folder_handles import undoer_on
from lamplighter.app.held_back import HeldBackNotices
from lamplighter.app.link_chat import (
    NOT_A_ROOT,
    ChatTalk,
    chat_over_link,
)
from lamplighter.app.model_set import ModelSet
from lamplighter.app.model_settings import ModelEntry
from lamplighter.app.opened_folders import UndoInFolders
from lamplighter.app.owner import Owner, day_zone, read_owner, told_zone
from lamplighter.app.policy_settings import check_rules
from lamplighter.app.progress import progress_lines
from lamplighter.app.run_offers import offers_of
from lamplighter.app.session_kind import SessionKind, session_kind
from lamplighter.app.single_instance import lock_store
from lamplighter.app.skills_here import SkillsHere
from lamplighter.app.thinking_levels import with_levels
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.core import (
    ARTIFACT_KINDS,
    CLAIMS_REF,
    FIXED_TEXTS,
    DailyCaps,
    Deps,
    GrantedSet,
    Held,
    Observers,
    OutOfUse,
    RunningSessions,
    RunSpec,
    SessionRoots,
    TraceProjector,
    TurnParts,
    Wake,
    artifact_entries,
    asking_run_spec,
    config_id,
    described_for_accounts,
    drive,
    front_texts,
    pass_to_the_end,
    project_while_open,
    rules_with_accounts,
    run_config_id,
    run_intake,
    run_tools,
    sets_for,
    take,
    unfinished_work,
    unsupported,
    with_artifacts,
)
from lamplighter.core.session_model import starts_on_this_mac
from lamplighter.ports import (
    JOBS_CHANNEL,
    BlobStore,
    ChangesMade,
    Check,
    CheckRef,
    Clock,
    Command,
    Compensator,
    ConfigStore,
    CredentialBroker,
    DeletedStore,
    DiskFolderStore,
    EffectLedger,
    Event,
    EventLog,
    Executor,
    Failure,
    FilesKeptHere,
    FolderStore,
    IdSource,
    Inbox,
    JsonObject,
    Mailbox,
    MemoryStore,
    NameFinder,
    Outbox,
    PlaceNames,
    RolloutLedger,
    SentDocuments,
    ThingName,
    ToolEntry,
    ToolProvider,
    TraceCursor,
    TraceSink,
    Undoer,
    config_record_id,
    is_id,
    to_plain,
)
from lamplighter.ports.owner_records import PermissionMode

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
    " File tools and web tools still work."
)
WAITING = (
    "Session {id} has unfinished work."
    " Carry it on with: lamplighter chat --session {id}"
)
# A deleted session takes no message, so one is refused before it is saved,
# where it would wait for ever.
DELETED = (
    "Session {id} is deleted. Bring it back first, in the app's settings,"
    " under Deleted things."
)
EMPTIED = "Session {id} was deleted for good."
CODING_NEEDS_SERVICE = (
    "Session {id} is a coding session, and only the running service carries"
    " one on, in its copy. Start it with lamplighter service start, then"
    " carry the session on with: lamplighter chat --session {id}"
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


@dataclass(frozen=True)
class Stores:
    """The stores on one opened store file, and how to close that file.

    `looks_secret` is the rule that keeps a secret out of memory: a secret
    in use, which the stores' scan knows, or the shape of one. `disk_folders`
    says in which folders outside the work folder an undo may put files back.
    `changes_made` reads what was changed in your accounts, and stores with
    none pick no account by whom you wrote to. `files_here` knows which files
    a run kept on this Mac wrote.
    """

    log: EventLog
    inbox: Inbox
    outbox: Outbox
    ledger: EffectLedger
    blobs: BlobStore
    memory: MemoryStore
    deleted: DeletedStore
    folders: FolderStore
    disk_folders: DiskFolderStore
    looks_secret: Callable[[str], str | None]
    close: Callable[[], None]
    changes_made: ChangesMade | None = None
    files_here: FilesKeptHere | None = None


async def _nothing_to_close() -> None:
    return None


def _nothing_to_kill() -> None:
    return None


def _no_folder_held() -> None:
    return None


@dataclass(frozen=True)
class Connectors:
    """What the tools hold of your connectors: the sets a run may load.

    `by_hand` are those that no model is told of: only a call that the app hands
    over is made with their tools.

    `left_out` has one line for each server that a chat does not offer,
    and why. `close` ends every server's session, at the end of the chat.
    `held_back` says a server held back while the process runs. `kill`
    kills every local server's program at once, for a process that leaves
    with no clean-up.
    `preloaded` names the sets a run starts with loaded, as a job's do.
    `broker` holds the sign-ins of the servers named in `signed_in`.
    `compensator` makes the call that undoes a connector change, over the
    same sessions as the tools, and `place_names` asks over them what a place
    a call sends to is called.
    `mailbox` asks the accounts in `mail_accounts` for new email. Those are
    the ones of Gmail itself: no other sign-in is sent there.
    `sent_documents` reads back what the app put in the accounts in
    `document_accounts`, which are Google Drive's own in the same way.
    """

    sets: tuple[GrantedSet, ...] = ()
    left_out: tuple[str, ...] = ()
    close: Callable[[], Awaitable[None]] = _nothing_to_close
    held_back: HeldBackNotices = field(default_factory=HeldBackNotices)
    kill: Callable[[], None] = _nothing_to_kill
    preloaded: tuple[str, ...] = ()
    broker: CredentialBroker | None = None
    signed_in: frozenset[str] = frozenset()
    compensator: Compensator | None = None
    place_names: PlaceNames | None = None
    mailbox: Mailbox | None = None
    mail_accounts: frozenset[str] = frozenset()
    sent_documents: SentDocuments | None = None
    document_accounts: frozenset[str] = frozenset()
    by_hand: tuple[GrantedSet, ...] = ()


@dataclass(frozen=True)
class Tooling:
    """The tools, and the executor that runs their commands behind the wall.

    `undoer` puts back what the tools did in the work folder, for an undo
    you said yes to. Tools that never undo, such as a test's, leave it out.
    `check` runs a job's own check on the work folder, for a job's run
    that the service or a chat on its session carries on. Tools that never
    run a job's session, such as a trial's, leave it out.
    `connectors` is what the tools hold of your connectors, none by default.
    `close` closes the handle the tools and the undoer hold open on their
    folder. Every config's tools in a chat or the service share that one
    handle, so it is called only at the end, for all of them at once,
    after every command of theirs is killed. A process that builds tools
    again and again, as the bench does for each trial, would run out of
    handles without it. A copy's tools are closed through their
    `CopyTooling`, and tools that hold no folder open, such as a test's
    stubs, leave it out.
    """

    tools: ToolProvider
    executor: Executor
    undoer: Undoer | None = None
    check: Check | None = None
    connectors: Connectors = Connectors()
    close: Callable[[], None] = _no_folder_held


def with_skills_here(tooling: Tooling, config: Config) -> Tooling:
    """Give the tools of a run kept on this Mac, which may load every skill."""
    here = SkillsHere(tooling.tools, config.own.loadable_here())
    return dataclasses.replace(tooling, tools=here)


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
    builds a config's tools. `rollout` is the rollout ledger,
    read before each turn, for the config a run that starts takes, and
    before each step of a run, so a run on a config taken out of use ends.
    `configs` holds each stored config, which `place` turns into settings
    for this Mac.
    `reader` builds the reader's tools of a config, and gives None for a
    config with no browser. `name_finder` finds the people's names a search
    would send.
    """

    models: Callable[[Config], ModelSet]
    tooling: Callable[[Config, BlobStore], Tooling]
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
    reader: Callable[[Config], OpenChild | None]
    name_finder: NameFinder


def chat(config: Config, session_id: str | None, parts: ChatParts) -> int:
    """Talk to one session until the input ends, and give the exit code.

    With no session id a new session is started. When the service runs,
    the chat talks to it over the owner link at the socket in the store,
    and the service carries the session on. Otherwise a trace store that is not
    on this Mac is refused before anything is made. The store folder is
    made and locked before the store is opened, so a second process is
    refused before it touches anything.
    """
    if session_id is not None and not is_id(session_id):
        return _refused(f"The session id {session_id!r} breaks the id rule.", parts)
    folder = Path(config.store.dir)
    # Only the text of your lines goes to the service, so the terminal of
    # a session not yet started needs no id of its own.
    terminal = parts.terminal(session_id or "")
    talk = ChatTalk(lambda: terminal, parts.writer, parts.errors, parts.ids.new_id)
    attached = asyncio.run(chat_over_link(folder / SOCKET_FILE, session_id, talk))
    if attached is not None:
        return attached
    if parts.sink.leaves_this_mac:
        return _refused(OFF_THIS_MAC, parts)
    held = lock_store(folder)
    if held is None:
        return _refused(LOCK_HELD, parts)
    try:
        return _open_and_serve(config, folder, session_id, parts)
    finally:
        # The process ends straight after, which would free the lock too.
        # Freeing it here lets a test hold more than one chat in a process.
        os.close(held)


def _open_and_serve(
    config: Config,
    folder: Path,
    session_id: str | None,
    parts: ChatParts,
) -> int:
    stores = parts.open_stores(folder)
    if isinstance(stores, Failure):
        return _refused(stores.message, parts)
    try:
        refused = make_tool_folders(config.tools)
        if refused is not None:
            return _refused(refused, parts)
        not_carried = asyncio.run(_not_carried_on(stores, session_id))
        if not_carried is not None:
            return _refused(not_carried, parts)
        kind = asyncio.run(_kind_of(stores, session_id))
        if isinstance(kind, Failure):
            return _refused(kind.message, parts)
        if kind.coding:
            # A chat of its own has no coding lane, so it would carry the
            # session on outside its copy.
            return _refused(CODING_NEEDS_SERVICE.format(id=session_id), parts)
        tooling = parts.tooling(config, stores.blobs)
        served = _serve(config, stores, tooling, session_id, kind.kept_here, parts)
        return asyncio.run(served)
    finally:
        stores.close()


async def _not_carried_on(stores: Stores, session_id: str | None) -> str | None:
    """Give why a chat can't carry this session on, or None when it can."""
    if session_id is None:
        return None
    gone = await stores.deleted.get(ThingName("chat", session_id))
    if isinstance(gone, Failure):
        return gone.message
    if gone is not None:
        words = DELETED if gone.emptied_at is None else EMPTIED
        return words.format(id=session_id)
    # A child runs only inside its root's pass, under its own spec, so a
    # chat never carries one on by itself.
    root = await SessionRoots(stores.log).root_of(session_id)
    if isinstance(root, Failure):
        return root.message
    return None if root == session_id else NOT_A_ROOT.format(id=session_id, root=root)


def _checked_tooling(config: Config, tooling: Tooling) -> Tooling | Failure:
    """Give `tooling`, or a failure when the settings' rules do not fit its tools.

    Raises ValueError for a tool whose schema the argument check cannot read.
    """
    check_schemas(tooling.tools)
    try:
        check_rules(config.policy.rules, listed(tooling.tools, config))
    except ValueError as wrong:
        # A rule that fits no tool, or a tool with a memory tool's name,
        # is a mistake in the settings file.
        return Failure(
            kind="invalid_input", effect="none", message=str(wrong), source="config"
        )
    return tooling


async def _kind_of(stores: Stores, session_id: str | None) -> SessionKind | Failure:
    if session_id is None:
        return SessionKind(coding=False, kept_here=False)
    return await session_kind(stores.log, stores.inbox, session_id)


async def _serve(
    config: Config,
    stores: Stores,
    tooling: Tooling,
    session_id: str | None,
    kept_here: bool,
    parts: ChatParts,
) -> int:
    # Every way out once the tools are built closes the servers' sessions
    # and the tools' folders, a refused rule and a bug included.
    try:
        checked = _checked_tooling(config, tooling)
        if isinstance(checked, Failure):
            return _refused(checked.message, parts)
        return await _served(config, stores, tooling, session_id, kept_here, parts)
    finally:
        tooling.close()
        await tooling.connectors.close()


async def _served(
    config: Config,
    stores: Stores,
    tooling: Tooling,
    session_id: str | None,
    kept_here: bool,
    parts: ChatParts,
) -> int:
    waiting = await _waiting_elsewhere(stores, session_id)
    if isinstance(waiting, Failure):
        return _refused(waiting.message, parts)
    refusal = await _job_run_waits(stores, session_id)
    if refusal is not None:
        return _refused(refusal, parts)
    unsettled, others = waiting
    for line in (*config.own.refused, *tooling.connectors.left_out):
        parts.errors.write(line + "\n")
    if session_id is None:
        session_id = parts.ids.new_id()
        parts.writer.write(f"Session {session_id}\n")
    terminal = parts.terminal(session_id)
    if unsettled:
        terminal.show_line(UNSETTLED.format(n=unsettled))
    for other in others:
        terminal.show_line(WAITING.format(id=other))
    no_wall = await _wall_is_down(config, tooling.executor)
    if no_wall is not None:
        terminal.show_line(NO_WALL.format(message=no_wall.message))
    runs = ChatConfigs(
        stores,
        kept_here,
        parts,
        progress_lines(terminal.show_line),
        terminal.show_line,
    )
    first = runs.start_on(config, tooling)
    projector = TraceProjector(
        stores.log, stores.blobs, stores.folders, parts.sink, parts.cursor
    )
    try:
        failed = await _talk(
            session_id, first.deps, runs, terminal, runs.kill_all, projector
        )
    finally:
        await runs.close()
    return 0 if failed is None else _refused(failed.message, parts)


@dataclass(frozen=True, slots=True)
class _OnConfig:
    """What runs take on one config: the spec of any run, and of one kept here."""

    shared: RunSpec
    kept: RunSpec
    deps: Deps
    kept_deps: Deps


class ChatConfigs:
    """The spec and parts a chat's runs take on each config, each built once.

    A run takes the config `run_config_id` gives. Every config shares the
    chat's stores, its running sessions and its daily caps, which are about
    your day and not about one config. `kill_all` ends the commands and
    the local connector servers of the tools of every config built, and
    `close` closes the folders of the tools of each config built after the
    first, and ends their connector sessions. The caller closes the first
    config's tools. A chat with a run that starts on a model on this Mac is
    kept here from then on, whichever model you choose. `say` shows what is
    wrong with your owner file.
    """

    def __init__(
        self,
        stores: Stores,
        kept_here: bool,
        parts: ChatParts,
        observers: Observers,
        say: Callable[[str], None],
    ) -> None:
        """Build on `stores` and `parts`.

        `kept_here` says that what the session holds is kept on this Mac.
        """
        self._stores = stores
        self._kept_here = kept_here
        self._parts = parts
        self._observers = observers
        self._say = say
        self._running = RunningSessions()
        service = parts.place.service
        self._caps = DailyCaps(
            stores.log,
            parts.clock,
            Held(service.day_caps),
            self._day_zone,
        )
        self._toolings: list[Tooling] = []
        self._built_later: list[Tooling] = []
        # Only the service puts a new model in use, and this chat runs
        # without it.
        self._built = BuiltConfigs(
            self._build, parts.configs, parts.place, no_servers_read
        )

    def _day_zone(self) -> ZoneInfo:
        # Read at each count, so the chat's day turns where the service's
        # does after a change of the setting. A file that does not read
        # counts the UTC day, as the service does with one; the chat says
        # what is wrong with it when its session starts.
        owner = read_owner(Path(self._parts.place.store.dir))
        return day_zone(Owner() if isinstance(owner, Failure) else owner)

    def _told_zone(self) -> ZoneInfo:
        owner = read_owner(Path(self._parts.place.store.dir))
        return told_zone(Owner() if isinstance(owner, Failure) else owner)

    def _keep_here(self) -> bool:
        # Read at each pass, from the file, which the service writes when
        # you switch it through the app. A file that does not read keeps
        # all work here: it may be one that had it on, and the chat says
        # what is wrong with the file when its session starts.
        owner = read_owner(Path(self._parts.place.store.dir))
        return isinstance(owner, Failure) or owner.keep_here

    def _default_mode(self) -> PermissionMode:
        # Read as the chat starts a session, before its first event is
        # saved, and as it starts a run in a job's session, so it is your
        # default at that moment.
        # A file that does not read starts the chat as the service does
        # with one: on the defaults, and it says so.
        owner = read_owner(Path(self._parts.place.store.dir))
        if isinstance(owner, Failure):
            self._say(f"{owner.message} The chat starts in the default mode, auto.")
            return "auto"
        return owner.default_mode

    def start_on(self, config: Config, tooling: Tooling) -> TurnParts:
        """Keep the parts of the config the chat started on, built on `tooling`."""
        made = self._turn_parts(config, tooling)
        self._built.keep(made.shared.portable_config_id, made)
        return self._next_turn(made)

    async def __call__(self, events: Sequence[Event]) -> TurnParts | Failure:
        """Give the parts of the next turn of the session whose log is `events`."""
        config_id = await run_config_id(self._parts.rollout, events, None)
        if isinstance(config_id, Failure):
            return config_id
        made = await self._built(config_id)
        return made if isinstance(made, Failure) else self._next_turn(made)

    def _next_turn(self, made: _OnConfig) -> TurnParts:
        self._kept_here = self._kept_here or starts_on_this_mac(made.shared)
        # A chat carries on no coding session, so it makes no copy.
        if self._kept_here:
            return TurnParts(made.kept, made.kept_deps, None)
        return TurnParts(made.shared, made.deps, None)

    def kill_all(self) -> None:
        """End the commands and local connector servers of every config's tools."""
        for tooling in self._toolings:
            tooling.executor.kill_all()
            tooling.connectors.kill()

    async def close(self) -> None:
        """Close the tools of every config built after the first.

        Their connectors are the first config's, whose own close ends them.
        """
        for tooling in self._built_later:
            tooling.close()
            await tooling.connectors.close()

    def _build(self, config: Config) -> _OnConfig | Failure:
        built = self._parts.tooling(config, self._stores.blobs)
        # Closed at the chat's end, even when its rules refuse it now.
        self._built_later.append(built)
        tooling = _checked_tooling(config, built)
        if isinstance(tooling, Failure):
            return tooling
        return self._turn_parts(config, tooling)

    def _turn_parts(self, config: Config, tooling: Tooling) -> _OnConfig:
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
            default_mode=self._default_mode,
            keep_here=self._keep_here,
            undoer=tooling.undoer
            and UndoInFolders(
                tooling.undoer, stores.disk_folders, undoer_on(stores.blobs)
            ),
            compensator=tooling.connectors.compensator,
            place_names=tooling.connectors.place_names,
            out_of_use=OutOfUse(parts.rollout),
            child_tools=ChildToolsMap(
                session_children(tooling.tools, parts.reader(config))
            ),
            # A chat on a job's session may carry on the job's run, which is
            # judged by the job's own check.
            check=tooling.check,
            screen=models.screen,
            zone=self._told_zone,
            name_finder=parts.name_finder,
            changes_made=stores.changes_made,
            files_here=stores.files_here,
        )
        shared, kept = (
            asking_run_spec(run_spec(config, tooling, parts.code_revision, kept_here))
            for kept_here in (False, True)
        )
        here = with_skills_here(tooling, config).tools
        return _OnConfig(shared, kept, deps, dataclasses.replace(deps, tools=here))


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
            run_intake(
                terminal,
                deps.inbox,
                deps.log,
                deps.running,
                wake.wake,
                wake.end_input,
            )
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
    next start carries on from what is saved. A command, and a local
    connector server's program, is in a session of its own, so nothing
    else would end it.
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
    roots = SessionRoots(stores.log)
    # Each is named by its root, which is the session a chat carries on.
    found = [
        *[await roots.root_of(open_.session.session_id) for open_ in work.sessions],
        *[await roots.root_of_row(row.inbound) for row in pending],
        *[await roots.root_of(out.session_id) for out in due],
    ]
    failed = next((root for root in found if isinstance(root, Failure)), None)
    if failed is not None:
        return failed
    waiting = {root for root in found if not isinstance(root, Failure)}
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


def listed(tools: ToolProvider, config: Config) -> dict[str, ToolEntry]:
    """Give the entry of each tool a run on these settings lists, by its name.

    Memory's tools, each offered sub-run's and the artifacts' are with them.
    Only the service's runs have the last, but the same settings hold for all,
    so a rule may name one everywhere. Raises ValueError when two of them
    share a name.
    """
    offers = offers_of(config.sub_runs, config.browser, config.models)
    entries = run_tools(
        tools.list_tools(),
        config.memory,
        offers.kinds,
        config.tools.output_cap_chars,
        offers.site_names,
    )
    entries = with_artifacts(entries, artifact_entries(ARTIFACT_KINDS))
    return {entry.spec.name: entry for entry in entries}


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
    kept_here: bool,
    check: CheckRef = CLAIMS_REF,
    max_repairs: int = 0,
) -> RunSpec:
    """Build the spec every run of this process keeps, with its two config ids.

    The portable id is the id a stored config is kept under, and for one
    read from the settings file the id its record would be stored under.

    `chat` and a trial of the bench both build their spec here, so one
    settings file gives one front and one tool list in both. `kept_here` says
    the runs may use only models whose calls stay on this Mac. The spec is
    a chat's, with the protected paths of the settings: a trial puts its
    own kind and adds its own paths, neither of which is in a config id.
    Its limits are the ones you set in the settings: the service puts those
    you have set since in their place, and a trial its own.
    `check` is the claim check but for a job's run, which names its own,
    and `max_repairs` is 0 but for a job's run, which may be repaired.
    """
    # An account only for runs kept on this Mac is taken out here, before anything of
    # the spec is made from the sets.
    granted = sets_for(tooling.connectors.sets, kept_here)
    names = {each.name for each in granted}
    preloaded = tuple(each for each in tooling.connectors.preloaded if each in names)
    run = config.run
    limits = config.service.run_limits
    wall = tooling.executor.wall()
    tools = tooling.tools.list_tools()
    tool_settings = dataclasses.asdict(config.tools)
    own = config.own
    # Another run is never given a skill that only a model on this Mac may read.
    skills = own.index_here() if kept_here else own.index()
    offers = offers_of(config.sub_runs, config.browser, config.models)
    browser = (
        None if config.browser is None else cast(JsonObject, to_plain(config.browser))
    )
    return RunSpec(
        config_id=config_id(
            tuple(_as_run_uses(entry) for entry in config.models),
            config.routes,
            run,
            tools,
            tool_settings,
            wall,
            kept_here,
            config.context,
            own.files,
            config.policy,
            config.memory,
            config.sub_runs,
            offers.kinds,
            browser,
            granted,
            preloaded,
            check,
            max_repairs,
            FIXED_TEXTS,
            config.screen,
        ),
        portable_config_id=(
            config_record_id(config_record(config))
            if config.stored_as is None
            else config.stored_as
        ),
        code_revision=code_revision,
        models=tuple(with_levels(entry).named() for entry in config.models),
        routes=config.routes,
        kept_here=kept_here,
        system_texts=front_texts(run.system, own.instructions, skills),
        skills=skills,
        context=config.context,
        max_steps=limits.steps,
        max_seconds=limits.seconds,
        max_tokens=limits.tokens,
        max_micro_dollars=limits.micro_dollars,
        model_max_output=run.model_max_output,
        model_deadline_ms=run.model_deadline_ms,
        model_retries=run.model_retries,
        cancel_bound_ms=run.cancel_bound_ms,
        ladder_share_permille=run.ladder_share_permille,
        wall=wall,
        rules=rules_with_accounts(
            config.policy.rules,
            granted,
            {entry.spec.name for entry in tools if entry.action_class != "read"},
        ),
        approval_ms=config.policy.approval_minutes * 60_000,
        protected=config.protected,
        work_dir=os.path.realpath(config.tools.work_dir),
        kind="chat",
        memory=config.memory if config.memory.enabled else None,
        tool_descriptions=described_for_accounts(own.tool_descriptions, granted),
        max_record_bytes=config.store.max_record_bytes,
        sub_runs=offers.kinds,
        site_names=offers.site_names,
        sub_run_output_cap=config.tools.output_cap_chars,
        screen=config.screen if config.screen.enabled else None,
        connector_sets=granted,
        preloaded_sets=preloaded,
        check=check,
        max_repairs=max_repairs,
        wake=None,
    )


def _as_run_uses(entry: ModelEntry) -> ModelEntry:
    # A model's names are only how the app shows it, and where its weights
    # were fetched from and are kept changes nothing a run does: the
    # weights' hash already names them. So both are left out of a run's
    # config id, and adding them to the settings ends no open run and
    # keeps the bench's capture finding the chats saved before.
    local = entry.local
    kept = None if local is None else dataclasses.replace(local, weights=None)
    return dataclasses.replace(entry, label=None, shown_as=None, local=kept)


def _refused(message: str, parts: ChatParts) -> int:
    parts.errors.write(message + "\n")
    return 1
