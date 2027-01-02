"""The service: carries every session on, takes your messages, and sends replies."""

import asyncio
import dataclasses
import logging
import os
import signal
import sqlite3
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

from lamplighter.adapters.heartbeat_ping import HeartbeatPing
from lamplighter.adapters.owner_socket_server import OwnerSocketServer
from lamplighter.adapters.redacting import Redaction
from lamplighter.adapters.telegram import TelegramChannel, has_token_form
from lamplighter.app.artifact_stores import ArtifactStores
from lamplighter.app.built_configs import BuiltConfigs, no_servers_read
from lamplighter.app.chat import (
    Connectors,
    Stores,
    Tooling,
    check_schemas,
    listed,
    run_spec,
    with_skills_here,
)
from lamplighter.app.check_undo import CheckUndo
from lamplighter.app.child_tools import ChildToolsMap, OpenChild
from lamplighter.app.children import session_children
from lamplighter.app.coding_parts import CodingBuild, CopyTooling, CopyToolings
from lamplighter.app.comment_delete import CommentDelete, CommentHelpers
from lamplighter.app.config import Config, Place
from lamplighter.app.config_record import (
    DraftReader,
    config_record,
    config_record_id,
)
from lamplighter.app.connector_limits import connector_limits
from lamplighter.app.copies_at_start import (
    end_left_processes,
    finish_discards,
    log_unused,
)
from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.file_sweep import FileSweep
from lamplighter.app.finding_teller import FindingTeller, FindingTellerParts
from lamplighter.app.folder_handles import undoer_on
from lamplighter.app.folder_writes import writes_done_file
from lamplighter.app.health_watch import HealthWatch
from lamplighter.app.heartbeat_file import last_alive
from lamplighter.app.heartbeat_watch import HeartbeatWatch
from lamplighter.app.held_secrets import HeldSecrets
from lamplighter.app.job_models import models_for_jobs
from lamplighter.app.job_ticker import JobParts, JobTicker, code_repos, job_spec
from lamplighter.app.job_tools import tools_on_jobs
from lamplighter.app.job_tools_parts import (
    JobToolsParts,
    PageToKeep,
    skill_not_in_use,
)
from lamplighter.app.joined_compensator import JoinedCompensator
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.kept_things import DailyEmptier, EmptierParts
from lamplighter.app.levels_said import LevelsSaid
from lamplighter.app.link import (
    ACTS,
    ATTENTION,
    MARKS,
    MOVED_BY_EVENTS,
    ActRunner,
    Feed,
    FeedParts,
    HelloFacts,
    LinkContext,
    LinkService,
    LinkStores,
    LinkSweep,
    LinkWiring,
    LongWork,
    OwnParts,
    RunnerParts,
    SignalHub,
    SweepParts,
    Teller,
    TellParts,
    Told,
    WireSources,
    first_shown,
    listed_capabilities,
    wired,
)
from lamplighter.app.link.app_asks import chats_carried_on
from lamplighter.app.link.chat_acts import ChatActs
from lamplighter.app.link.configs import VERSION_COLLECTIONS
from lamplighter.app.link.key_notices import keys_settled
from lamplighter.app.link.live_replies import LiveReplies
from lamplighter.app.link.live_thinking import LiveComments, LiveThoughts
from lamplighter.app.link.settings_parts import SettingsParts
from lamplighter.app.link.versions_shown import versions_shown
from lamplighter.app.link.wire_connectors import ConnectorParts
from lamplighter.app.link.wire_deleted import kept_things
from lamplighter.app.local_models import (
    HereOrComing,
    kept_models,
    local_in_use,
    told_names,
)
from lamplighter.app.look_at_use import LookAtUse
from lamplighter.app.mail_watch import MailWatch, MailWatchParts
from lamplighter.app.memory_probe import ProbeParts
from lamplighter.app.model_set import ModelSet
from lamplighter.app.model_settings import MODELS_FOLDER, ServerPlace
from lamplighter.app.new_version import VersionStart
from lamplighter.app.offer_marks import offer_book
from lamplighter.app.offers import AskModel, model_on_this_mac
from lamplighter.app.open_folder_tool import OpenFolderTool
from lamplighter.app.opened_folders import (
    FileToolsInFolders,
    OpenedFolders,
    ToolsOn,
    UndoInFolders,
)
from lamplighter.app.other_version import other_version
from lamplighter.app.own_pages import (
    ChangeTool,
    LookTool,
    OwnPagesUndo,
    UndoWithOwnPages,
)
from lamplighter.app.own_undo import OwnStores, OwnUndo
from lamplighter.app.owner import (
    Owner,
    day_zone,
    read_owner,
    told_zone,
    write_owner,
    zone_in_use,
)
from lamplighter.app.phone_desk import PhoneDesk, PhoneParts
from lamplighter.app.phone_line import PhoneLine
from lamplighter.app.pings_noted import pings_began
from lamplighter.app.policy_settings import check_rules
from lamplighter.app.read_ahead import NewChat, ReadAhead
from lamplighter.app.read_chat import ReadChat
from lamplighter.app.repeat_offers import RepeatOffers, RepeatParts
from lamplighter.app.rollout_parts import RolloutParts
from lamplighter.app.rollout_ticker import RolloutTicker
from lamplighter.app.safe_mode import clear_starts, count_start, safe_notice
from lamplighter.app.send_places import FindPlaces, SendPlaces
from lamplighter.app.service_log import log_shown
from lamplighter.app.service_revision import write_service_revision
from lamplighter.app.service_status import (
    AskedKept,
    StatusParts,
    link_status,
    status_of,
)
from lamplighter.app.settle_accounts import settle_accounts
from lamplighter.app.sign_in_notices import SignInNotices
from lamplighter.app.sign_in_state import sign_in_state, signed_in_at
from lamplighter.app.signing_keys import KeySources, SigningKeys
from lamplighter.app.single_instance import lock_store
from lamplighter.app.skill_tools import SkillTools
from lamplighter.app.stay_awake import StayAwake
from lamplighter.app.ticker import TickerParts, run_ticker
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.app.trace_address import trace_url
from lamplighter.app.trace_parts import HealthAtAddress, SinkAtAddress
from lamplighter.app.visible_results import VisibleResults
from lamplighter.app.worker_lanes import WorkerLanes, working_sessions
from lamplighter.core import (
    BACKGROUND_LANE,
    HOLDERS_UNKNOWN,
    LANES,
    NO_KEY,
    PHONE_CHANNEL,
    ArtifactParts,
    ChatIntake,
    CodingParts,
    CommentDesk,
    CommentParts,
    ConfigRunParts,
    CopyDeps,
    CopyParts,
    DailyCaps,
    DayCaps,
    Deps,
    FolderTurns,
    Held,
    JobSessions,
    Lane,
    NoCoding,
    Observers,
    OpenQuestions,
    OutOfUse,
    ProofsNow,
    ReadySessions,
    ReplyPlaces,
    RightOfWay,
    RolloutRule,
    RouteDeps,
    RunConfigs,
    RunLimits,
    RunningSessions,
    RunSpec,
    Sender,
    SenderParts,
    SessionLanes,
    SessionRoots,
    SignInState,
    TraceProjector,
    UndoDeps,
    Wake,
    Worker,
    WorkerParts,
    account_tools,
    artifact_run_spec,
    asking_run_spec,
    handed_spec,
    held_to,
    named_account,
    no_room_for_a_run,
    none_coming,
    project_while_open,
    run_chat_intake,
    run_safe_intake,
    undo_deps,
    workspaces_text,
)
from lamplighter.core.disk_folders import Places
from lamplighter.core.kept_artifact import page_to_keep
from lamplighter.core.link import (
    LEVELS,
    Challenges,
    Outside,
    ServiceNow,
    is_waiting,
    outside_of,
)
from lamplighter.core.link.use_tally import OwnUse
from lamplighter.core.model_called import NamedModel
from lamplighter.core.page_layouts import PageLayouts
from lamplighter.core.policy import Rule
from lamplighter.ports import (
    CHECKS_SERVER,
    ActChange,
    ActStore,
    Asker,
    BlobStore,
    Channel,
    Clock,
    Compensator,
    ConfigStore,
    Conversations,
    DiskFolderStore,
    Event,
    Failure,
    FindingStore,
    FolderStore,
    HealthCheck,
    IdSource,
    JobLedger,
    JobStore,
    JsonObject,
    ModelProfile,
    NameFinder,
    OccurrenceRow,
    OperationStore,
    PageYes,
    RolloutLedger,
    ScheduledJob,
    Secret,
    SecretStore,
    ToolProvider,
    TraceCursor,
    TraceSink,
    TraceViewer,
    WorkspaceHandle,
    WorkspaceInfo,
    rollout_state,
    service_session_id,
    utc_text,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import NewConnection
from lamplighter.ports.owner_records import OwnerFacts, PermissionMode, Status

DAY_IS_FULL = "the day's cap on use is reached"
EXIT_CRASH = 70
EXIT_STORE = 74
EXIT_LOCK_HELD = 75
# Not a success, so launchd starts the service again, out of safe mode
# since the count of starts was emptied before.
EXIT_LEFT_SAFE_MODE = 76
LOCK_HELD = "Another process holds the store."
OFF_A_DAY = (
    "The service was off for more than a day. Telegram keeps messages for a day,"
    " so older ones may be lost."
)
LEFT_SAFE_MODE = "The service left safe mode, and runs again."
# The whole polite stop, and the part of it the sender may take.
STOP_BOUND_S = 20.0
SENDER_BOUND_S = 5.0
# How long safe mode's sender rests after a store failed it.
SAFE_SENDER_WAIT_S = 60.0
# How long safe mode's owner link rests after a store failed under it.
SAFE_LINK_WAIT_S = 60.0
# How long a cancelled task is waited for. One that does not end by then,
# such as a thread stuck in a write, is left: what is saved is safe after
# a kill, and the stop must keep its bound.
CANCEL_BOUND_S = 5.0
# A local connector program may take 4 seconds to close: its input closed,
# then SIGTERM, then SIGKILL, 2 seconds apart. A close past this is cut,
# and the programs killed, so none outlives the service with its token.
CLOSE_BOUND_S = 5.0
_OFF_FOR = timedelta(hours=24)
# The status goes to the owner link's clients every this many ticks of 15
# seconds, about once a minute, when nothing else changed it. A program
# that goes down or comes back sends it at once.
STATUS_TICKS = 4
_STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT)
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ServiceStores:
    """The chat's stores, the conversations of chats that are not sessions, the jobs.

    `jobs` is the run ledger, and `saved_jobs` how each job is set up.
    `findings` holds what the looks of your checks found.
    `acts` saves the owner link's acts, each with the change it makes.
    `operations` holds the rows of long work the link's acts start, and
    `artifacts` what changes and reads the artifacts.
    `feed_flag` is the owner link's feed's flag. `stores.log` raises it
    after each batch it saves, so the feed reads the batch then.
    `signals` is the owner link's signal hub. `stores.inbox` tells it
    each time a message starts or stops waiting for a worker.
    `connection` is the store's database, which a capability of the link
    reads through its own adapter, such as the folders. `chat_search` is the
    tool that searches your past chats, but the kept ones, and
    `kept_chat_search` the one a kept session has, which searches
    those too. `use` counts what every run took: it is held once, since its
    first count reads the whole log. `artifacts` is what a run makes and
    changes artifacts with, and `artifact_stores` where they are saved, which
    deleting reads.
    """

    stores: Stores
    conversations: Conversations
    jobs: JobLedger
    saved_jobs: JobStore
    findings: FindingStore
    acts: ActStore
    operations: OperationStore
    artifact_stores: ArtifactStores
    feed_flag: Wake
    signals: SignalHub
    connection: sqlite3.Connection
    chat_search: ToolProvider
    kept_chat_search: ToolProvider
    folders: FolderStore
    use: OwnUse
    artifacts: ArtifactParts


@dataclass(frozen=True)
class StoreTools:
    """The tools on the store that each kind of session has.

    Only an ordinary one may propose or change a skill, since a skill's text
    goes to every model that loads it, and a candidate's to the bench's hosted
    model and to the proposer. Only a kept one's
    tools on chats read kept chats, and only its tools on the jobs see the
    kept jobs, since an ordinary session's model may not be on this Mac.
    `folders` says which folders of this Mac you opened, for both.
    """

    ordinary: tuple[ToolProvider, ...]
    kept_here: tuple[ToolProvider, ...]
    folders: DiskFolderStore


# How often an account nobody is known for is asked for again, and how soon it
# is looked at whether the runs are over.
_ASK_WHOSE_S = 3_600.0
_RUNS_OVER_S = 5.0


async def _no_swap() -> Connectors | None:
    return None


# Builds the tool that proposes a job, from the store's ledger, your zone,
# whether a phone is paired, the tools of each account connected now, why no
# job can work by a skill or keep an artifact up to date, and the places a job
# may send to by itself.
type JobTools = Callable[
    [
        JobStore,
        Callable[[], str | None],
        Callable[[], bool],
        Callable[[bool], Mapping[str, Sequence[str]]],
        Callable[[str, bool], Awaitable[str | Failure | None]],
        PageToKeep,
        FindPlaces,
    ],
    ToolProvider,
]


def _no_reminders(zone: Callable[[], str | None]) -> tuple[ToolProvider, ...]:
    del zone
    return ()


@dataclass(frozen=True)
class ServiceParts:
    """What the service is built from beside the settings. A test gives its own.

    The parts are those of `ChatParts`, with these. `models(config)` and
    `tooling(config, blobs)` build a config's models and tools, once for
    each config a run takes. `configs` holds the stored configs, each
    built to run where `place` says.
    `job_tools(saved, zone, phone_paired)` gives the tool that proposes a
    job, on the store's saved jobs, a reader of your zone, which gives None when
    none is set, and one that says whether a phone is paired. `open_stores`
    opens the stores once the folder is locked. `held` holds the model
    key, the bot's token and the ping URL from the Keychain (see
    `HeldSecrets` for when each is read), `secrets` is the Keychain store
    itself, and `redaction` the scrubber every store and log line was
    built with, which a new secret is added to. `telegram(token, user_id,
    zone, blobs)` makes the Telegram channel to that account, which reads your
    zone from `zone` at each message and keeps the images you send in `blobs`.
    `socket(folder, owner_link)` makes the socket in the store that serves
    the owner link's connections.
    `ping` is the heartbeat ping, or None with no ping URL. `phoenix`
    builds the health check of the trace store at an address, or is None
    when traces go nowhere, and `sink` builds the trace sink for an
    address: each is built again when your trace port moves it. `pid` is this
    process's id, for the count of starts. `rollout` is the rollout ledger,
    read for the config each run starts on, before each step of a run and
    while a run is parked, so a run on a config taken out of use ends.
    `rollout_rule` is the rollout's rule from the checkout, or why it could
    not be read. `coding` is what coding sessions are built from, or why
    there are none.
    `reader` builds the reader's tools of a config, and gives None for a
    config with no browser. `screen_agents` keeps the screen's launchd
    agents serving the configs in use, at each tick out of safe mode, or
    is None where there are none. `screen_sweep` sweeps the screen's
    datasets once a day, at a tick out of safe mode, or is None in a
    service built without it. `file_sweep` removes the saved files no chat
    uses, at a tick out of safe mode, or is None in a service a test
    builds. `restart_viewer` starts the trace viewer's
    agent again on the port in force, or is None for an instance that
    shares another's viewer. `wiring` builds each capability's own parts
    for the owner link (see `app/link/wiring.py`), or is None in a service
    a test builds, whose link holds no such parts. `loop_waits()` says
    whether the settings switch the rollout's wait on now; a service a test
    builds with no settings file has it off. `servers_now()` reads where
    the settings say each local model is, before each run, and gives none
    in such a service, whose models stay where `place` says. `coming()`
    gives what a request calls each model being downloaded now, and
    `not_fetched()` names the models whose weights are not on this Mac.
    `swap_connectors()` builds
    your connectors again after you changed one, and gives them as the
    next tools built hold them, or None when no tools hold them yet;
    `connector_swaps()` counts the swaps. A service a test builds has
    connectors that never change. `name_accounts()` asks each app whose account
    it is, where that isn't known, and gives the accounts now known.
    `memory_probe` builds the memory test's
    throwaway runs, or is None in a service a test builds, which then
    offers no memory test. `signing` is where your signing keys are read
    from, or None in a service a test builds without them, which takes a
    strong yes as a service with no key does. `trace_viewer` builds what
    asks the trace viewer at an address for a span, or is None when traces
    go nowhere, and in a service a test builds, whose link then gives no
    trace. `page_layouts` holds the pages that wait for the app to lay them
    out, or is None in a service a test builds, whose link then offers none.
    `levels_said` holds what Ollama and LM Studio say of how hard their models
    can be told to think, which the owner link asks them.
    `keep_awake` keeps the Mac from sleeping on power until what it
    gives is called, and does nothing in a service a test builds.
    `folder_tools` builds the file tools on one folder of this Mac you
    opened, or is None in a service a test builds, which then asks for none.
    `reminder_tools(zone)` gives the tool that sets a reminder, or no tool
    where there is no Reminders. `version` is the version of the app this is
    a start of, or None in a clone, which has no versions.
    """

    models: Callable[[Config], ModelSet]
    tooling: Callable[[Config, BlobStore], Tooling]
    job_tools: JobTools
    clock: Clock
    ids: IdSource
    open_stores: Callable[[Path], ServiceStores | Failure]
    held: HeldSecrets
    secrets: SecretStore
    redaction: Redaction
    telegram: Callable[
        [Secret, int, Callable[[], ZoneInfo], BlobStore], TelegramChannel
    ]
    socket: Callable[[Path, NewConnection], OwnerSocketServer]
    ping: HeartbeatPing | None
    phoenix: Callable[[str], HealthCheck] | None
    sink: Callable[[str], TraceSink]
    cursor: TraceCursor
    code_revision: str
    pid: int
    coding: CodingBuild | NoCoding
    rollout: RolloutLedger
    rollout_rule: RolloutRule | Failure
    configs: ConfigStore
    place: Place
    reader: Callable[[Config], OpenChild | None]
    name_finder: NameFinder
    screen_agents: Callable[[float], Awaitable[None]] | None = None
    screen_sweep: Callable[[float], Awaitable[None]] | None = None
    file_sweep: FileSweep | None = None
    restart_viewer: Callable[[], Awaitable[None]] | None = None
    wiring: LinkWiring | None = None
    loop_waits: Callable[[], bool] = lambda: False
    servers_now: Callable[[], Mapping[str, ServerPlace]] = no_servers_read
    swap_connectors: Callable[[], Awaitable[Connectors | None]] = _no_swap
    name_accounts: Callable[[], Awaitable[tuple[str, ...]]] | None = None
    connector_swaps: Callable[[], int] = lambda: 0
    memory_probe: ProbeParts | None = None
    signing: KeySources | None = None
    coming: Callable[[], frozenset[str]] = none_coming
    not_fetched: Callable[[], frozenset[str]] = none_coming
    levels_said: LevelsSaid = field(default_factory=LevelsSaid)
    trace_viewer: Callable[[str], TraceViewer] | None = None
    reminder_tools: Callable[[Callable[[], str | None]], tuple[ToolProvider, ...]] = (
        _no_reminders
    )
    page_layouts: PageLayouts | None = None
    keep_awake: Callable[[], Callable[[], None]] = lambda: lambda: None
    folder_tools: Callable[[Config, BlobStore], ToolsOn] | None = None
    version: VersionStart | None = None


@dataclass(frozen=True)
class RunningService:
    """What only the running service holds, for the wires of the link's capabilities.

    `parts` and `opened` are what the service was built from and the
    stores it opened. `settings` holds your own settings as they are now.
    `teller` tells you a notice. `safe` says whether the service runs in
    safe mode, where nothing runs. `caps` is the day's caps and use,
    `day_caps` holds the caps it reads, `run_limits` what stops one run, and
    `day_zone` gives the zone whose midnight starts the day now.
    `running` marks each session a run holds now, and `questions` each
    question open now. `sender` pushes what is due to a channel. `jobs`
    is the ticker of your jobs, and `job_parts` what it runs them with.
    `readies` is each lane's line of sessions, in the order of `LANES`.
    `model_health()` gives the health check of each model on this Mac, by its
    name, of those the config in use calls, as of the last tick, and
    `models_down` gives each of those that has not answered for three
    ticks, with since when. `tools_in_use()` gives the tools a run started
    now would have, your accounts' too, or None with no config in use, and
    `run_parts_in_use()` all that such a run is built from. Only an act that
    safe mode refuses may ask either.

    The workers, the coding they were made with and the connectors of the
    config in use are made after the link is built, and made again later,
    so each is given as a function that gives it as it is now: `workers`
    gives None in safe mode and before they are made. `connectors_changed`
    builds your connectors again after a change to one, for the runs that
    start from then on. `sign_in_seen` has the runs that wait for a sign-in
    look for it at once. `wake_lanes` wakes the sender and the workers, as
    a message saved for them does. `comment_helpers` stops the helper of a
    comment you delete. `end_safe_mode` stops the service in
    safe mode with `EXIT_LEFT_SAFE_MODE`, once the count of starts is
    empty, so launchd starts it again. `undo` gives what the service's
    undo works with, made with the workers, so None in safe mode, before
    they are made, and when its tools cannot put files back. `holders`
    gives each copy an open run holds, with its session, or None while
    that is not known: in safe mode, and until the runs a kill left open
    are noted. `own_page_takes` says how much of a yes it takes to put back a
    change a chat made on one of Lamplighter's own pages.

    `act_lock` is the act lock, which the service's notices take too. It
    is held only for the store's and the owner file's writes, never while
    waiting on the phone or the network. `phone` is the channel to your
    phone and the pairing open now. `signing` holds your signing keys as the
    service takes them, or None in a service a test builds without them.
    """

    parts: ServiceParts
    opened: ServiceStores
    settings: Held[Owner]
    teller: Teller
    safe: bool
    caps: DailyCaps
    day_caps: Held[DayCaps]
    run_limits: Held[RunLimits]
    day_zone: Callable[[], ZoneInfo]
    running: RunningSessions
    questions: OpenQuestions
    sender: Sender
    jobs: JobTicker
    job_parts: JobParts
    readies: tuple[ReadySessions, ...]
    workers: Callable[[], WorkerLanes | None]
    coding: Callable[[], CodingBuild | NoCoding]
    connectors: Callable[[], Connectors]
    connectors_changed: Callable[[], Awaitable[None]]
    sign_in_seen: Callable[[], None]
    wake_lanes: Callable[[], None]
    comment_helpers: CommentHelpers
    pause_changed: Callable[[], None]
    undo: Callable[[], UndoDeps | None]
    own_page_takes: Callable[[JsonObject], Awaitable[PageYes | Failure]]
    holders: Callable[[], Mapping[str, str] | None]
    model_health: Callable[[], Mapping[str, HealthCheck]]
    models_down: Callable[[], Mapping[str, datetime]]
    tools_in_use: Callable[[], Awaitable[ToolProvider | None | Failure]]
    run_parts_in_use: Callable[[], Awaitable[ConfigRunParts | None | Failure]]
    end_safe_mode: Callable[[], None]
    act_lock: asyncio.Lock
    phone: PhoneDesk
    signing: SigningKeys | None = None


def serve(config: Config, parts: ServiceParts) -> int:
    """Run the service in this process until it is stopped, and give the exit code.

    0 after a polite stop, 75 when another process holds the store, 74
    when a store fails, and 70 after an exception, which is a bug.
    """
    os.umask(0o077)
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(run_service(config, parts))
    except Exception:
        _log.exception("The service crashed.")
        return EXIT_CRASH
    finally:
        # Not `asyncio.run`, which waits for every task left at the end
        # however long it takes. A task a stop past its bound left is not
        # waited for, since what is saved is safe after a kill.
        if not asyncio.all_tasks(loop):
            loop.close()


async def run_service(config: Config, parts: ServiceParts) -> int:
    """Run the service in the running loop, as `serve` does, but let exceptions out.

    The store's lock is held, and its stores open, until it returns.
    """
    folder = Path(config.store.dir)
    held = lock_store(folder)
    if held is None:
        _log.error(LOCK_HELD)
        return EXIT_LOCK_HELD
    # A stop asked for while the service starts is kept for when it serves,
    # so it still ends politely, with exit 0.
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signal_number in _STOP_SIGNALS:
        loop.add_signal_handler(signal_number, stopping.set)
    try:
        # Counted before anything else can fail, so a start that crashes
        # at once still counts.
        safe = _counted(folder, parts)
        if isinstance(safe, Failure):
            return _store_failed(safe)
        written = write_service_revision(folder, parts.code_revision)
        if written is not None:
            return _store_failed(written)
        settle_accounts(
            config.context.own_dir, config.store.dir, connector_limits(config)
        )
        opened = parts.open_stores(folder)
        if isinstance(opened, Failure):
            return _store_failed(opened)
        try:
            return await _with_telegram(config, folder, opened, safe, stopping, parts)
        finally:
            opened.stores.close()
    finally:
        for signal_number in _STOP_SIGNALS:
            loop.remove_signal_handler(signal_number)
        os.close(held)


def _counted(folder: Path, parts: ServiceParts) -> bool | Failure:
    # Whether this is a start in safe mode. The starts of a version on trial are
    # counted apart, and those of the version before it say nothing of this one.
    if parts.version is None or not parts.version.on_trial:
        return count_start(folder, parts.clock.now(), parts.pid)
    cleared = clear_starts(folder)
    return False if cleared is None else cleared


async def _with_telegram(
    config: Config,
    folder: Path,
    opened: ServiceStores,
    safe: bool,
    stopping: asyncio.Event,
    parts: ServiceParts,
) -> int:
    settings = Held(_owner(folder))
    blobs = opened.stores.blobs
    telegram = _telegram(settings, parts, blobs)
    # Measured before the first tick writes the heartbeat again, and told
    # once the parts that save a notice exist.
    off_since = _off_since(folder, parts.clock) if telegram is not None else None
    desk = _phone_desk(
        parts, folder, settings, PhoneLine(telegram), opened.signals, blobs
    )
    try:
        service = _Service(config, folder, opened, parts, desk, settings, stopping)
        return await service.run(safe, off_since)
    finally:
        await desk.close()


def _phone_desk(
    parts: ServiceParts,
    folder: Path,
    settings: Held[Owner],
    line: PhoneLine,
    signals: SignalHub,
    blobs: BlobStore,
) -> PhoneDesk:
    def channel_for(token: Secret, account: int) -> TelegramChannel:
        return parts.telegram(
            token, account, lambda: zone_in_use(settings.get()), blobs
        )

    def changed() -> None:
        # The phone's collection, and the status, which says if one is paired.
        signals.collections_changed(("phone",))
        signals.status_changed()

    phone = PhoneParts(
        settings=settings,
        write=partial(write_owner, folder),
        lock=asyncio.Lock(),
        token=parts.held.bot_token,
        channel_for=channel_for,
        clock=parts.clock,
        changed=changed,
    )
    return PhoneDesk(phone, line)


def _owner(folder: Path) -> Owner:
    owner = read_owner(folder)
    if isinstance(owner, Failure):
        # As before the file held settings: the service still runs, on
        # the defaults, and says why the phone and your zone are not used.
        _log.warning(
            "The owner file is not used, so Telegram is off: %s", owner.message
        )
        return Owner()
    if owner.telegram_user_id is None:
        _log.warning("No phone is paired: Telegram is read only for a pairing.")
    return owner


def _telegram(
    settings: Held[Owner], parts: ServiceParts, blobs: BlobStore
) -> TelegramChannel | None:
    # The channel to the account paired when the service starts. A pairing
    # from the app puts another in while it runs. The zone is read at each
    # message, as you change it.
    owner = settings.get()
    if owner.telegram_user_id is None:
        return None
    token = parts.held.bot_token.get()
    if token is None:
        _log.warning("Telegram is off: its token could not be read.")
        return None
    if not has_token_form(token):
        _log.warning("Telegram is off: its token in the Keychain has the wrong form.")
        return None
    return parts.telegram(
        token, owner.telegram_user_id, lambda: zone_in_use(settings.get()), blobs
    )


def store_tools(
    parts: ServiceParts,
    opened: ServiceStores,
    zone: Callable[[], str | None],
    phone_paired: Callable[[], bool],
    on_jobs: JobToolsParts,
    skill_tools: tuple[ToolProvider, ...],
    told_zone: Callable[[], ZoneInfo],
    chat_acts: Callable[[], ChatActs | None],
) -> StoreTools:
    """Give the tools on the store, which are the same whatever the config.

    `on_jobs` is what the tools on the jobs set up already are built from,
    with every job in sight: a session that may use any model gets only the
    jobs that are not kept on this Mac. `skill_tools` are the tools that make
    and change a skill, or nothing in a service that has no settings file.
    `told_zone` gives the zone of the days your use is counted in, which are
    the days the app shows.
    `chat_acts` gives what the tools for Lamplighter's own pages act through.
    """
    jobs = parts.job_tools(
        opened.saved_jobs,
        zone,
        phone_paired,
        on_jobs.account_tools,
        on_jobs.skill_problem,
        on_jobs.page_to_keep,
        on_jobs.places,
    )
    ordinary = tools_on_jobs(replace(on_jobs, asker="run"), zone)
    log, gone = opened.stores.log, opened.stores.deleted
    chats = (opened.chat_search, ReadChat(log, gone, "run"))
    kept_chats = (opened.kept_chat_search, ReadChat(log, gone, "kept_run"))
    saved, folders = opened.saved_jobs, opened.folders

    def use_for(asker: Asker) -> LookAtUse:
        return LookAtUse(opened.use, saved, folders, parts.clock, told_zone, asker)

    reminding = parts.reminder_tools(zone)
    return StoreTools(
        (
            jobs,
            *ordinary,
            *chats,
            use_for("run"),
            *reminding,
            *skill_tools,
            LookTool(chat_acts, knows_kept=False),
            ChangeTool(chat_acts, knows_kept=False),
        ),
        (
            jobs,
            *tools_on_jobs(on_jobs, zone),
            *kept_chats,
            use_for("kept_run"),
            *reminding,
            *skill_tools,
            LookTool(chat_acts, knows_kept=True),
            ChangeTool(chat_acts, knows_kept=True),
        ),
        opened.stores.disk_folders,
    )


def session_toolings(
    parts: ServiceParts,
    config: Config,
    blobs: BlobStore,
    on_store: StoreTools,
) -> tuple[Tooling, Tooling]:
    """Give the tools of an ordinary session and of a kept one, on `config`."""
    tooling = with_opened_folders(parts, config, blobs, on_store.folders)(
        parts.tooling(config, blobs)
    )
    return (
        _with_store_tools(tooling, on_store.ordinary),
        _with_store_tools(with_skills_here(tooling, config), on_store.kept_here),
    )


def never_opened(config: Config, home: Path) -> tuple[str, ...]:
    """Give the folders of Lamplighter's own, which no yes opens to the file tools.

    A coding session's copy has a wall and frozen files of its own, and the
    programs and weights of a local model run outside every wall, so a change
    to one through a folder you opened would pass them all.
    """
    code = () if config.code is None else (config.code.dir,)
    return (
        *config.protected,
        config.tools.scratch_dir,
        config.checks.scratch_dir,
        str(home / MODELS_FOLDER.removeprefix("~/")),
        *code,
    )


def with_opened_folders(
    parts: ServiceParts, config: Config, blobs: BlobStore, folders: DiskFolderStore
) -> Callable[[Tooling], Tooling]:
    """Give what lets a set of tools reach the folders you opened, and ask for one.

    What it changes there, its undoer puts back.
    """

    def reaching(tooling: Tooling) -> Tooling:
        if parts.folder_tools is None:
            return tooling
        home = Path.home().resolve()
        places = Places(str(home), config.tools.work_dir, never_opened(config, home))
        reach = FileToolsInFolders(
            tooling.tools,
            OpenedFolders(folders, places),
            parts.folder_tools(config, blobs),
        )
        asks = OpenFolderTool(folders, places)
        undoer = tooling.undoer
        return replace(
            tooling,
            tools=JoinedTools(reach, asks),
            undoer=undoer and UndoInFolders(undoer, folders, undoer_on(blobs)),
        )

    return reaching


def _with_store_tools(tooling: Tooling, tools: Sequence[ToolProvider]) -> Tooling:
    # These tools write no file of the work folder, so they need no wall, and the
    # undoer stays the tools' own. Undo takes back only a reminder and a change on
    # Lamplighter's own pages, each by its own call.
    for each in tools:
        tooling = replace(tooling, tools=JoinedTools(tooling.tools, each))
    return tooling


def _off_since(folder: Path, clock: Clock) -> datetime | None:
    # The last heartbeat, when the service was off for more than a day
    # since it. Telegram drops a message it kept that long.
    alive = last_alive(folder)
    if alive is None or clock.now() - alive <= _OFF_FOR:
        return None
    return alive


def _store_failed(failure: Failure) -> int:
    _log.error("A store failed: %s", failure.message)
    return EXIT_STORE


class _Service:
    # The tasks of one start of the service, and how they end.

    def __init__(
        self,
        config: Config,
        folder: Path,
        opened: ServiceStores,
        parts: ServiceParts,
        phone: PhoneDesk,
        settings: Held[Owner],
        stopping: asyncio.Event,
    ) -> None:
        self._config = config
        self._folder = folder
        self._opened = opened
        self._parts = parts
        # The channel to your phone, which a pairing from the app replaces.
        self._phone = phone
        # Your signing keys, read at each start, which decide what a strong
        # yes is taken with.
        self._signing = None if parts.signing is None else SigningKeys(parts.signing)
        # Your settings, which a change through the link replaces while
        # the service runs: each part reads them at each use.
        self._settings = settings
        self._stopping = stopping
        self._read_ahead = ReadAhead(parts.clock, self._is_quiet)
        # The models of the config the service started on. Another config
        # builds its own.
        self._models = self._models_built(config)
        # The model set last built for each stored config, with the settings
        # it was built from: a run and the watch use the same one.
        self._model_sets: dict[str | None, tuple[Config, ModelSet]] = {}
        # The models on this Mac that runs may call, looked up again at each
        # tick, since you may choose others while the service runs.
        self._local = self._local_checks(config, self._models)
        # Apart from the runs' parts: a look at the models needs no tools, and
        # a config whose tools cannot be built stops its run, not the watch.
        self._local_of = BuiltConfigs[Mapping[str, HereOrComing]](
            lambda each: self._local_checks(each, self._models_of(each)),
            parts.configs,
            parts.place,
            parts.servers_now,
        )
        # The names of the skills for a run on any model, and for one kept here.
        self._skills_of = BuiltConfigs[tuple[frozenset[str], frozenset[str]]](
            lambda each: (
                frozenset(skill.name for skill in each.own.index()),
                frozenset(skill.name for skill in each.own.index_here()),
            ),
            parts.configs,
            parts.place,
            parts.servers_now,
        )
        self._profiles_of = BuiltConfigs[Mapping[str, ModelProfile]](
            lambda each: {entry.name: entry.profile for entry in each.models},
            parts.configs,
            parts.place,
            parts.servers_now,
        )
        self._config_of = BuiltConfigs[Config](
            lambda each: each,
            parts.configs,
            parts.place,
            parts.servers_now,
        )
        # Safe mode makes no workers and still marks what you send, so it
        # must know the config it started on without asking the store.
        started_on = config.stored_as or config_record_id(config_record(config))
        self._config_of.keep(started_on, config)
        # Every tooling made for a config, whose commands a stop ends.
        self._toolings: list[Tooling] = []
        # The tools kept in each copy, shown and kept here, once the workers
        # are made with coding sessions on. A stop ends their commands too.
        self._copies: tuple[CopyToolings, CopyToolings] | None = None
        # Gives a config's parts, by its id, once the workers are made.
        self._config_parts_of: BuiltConfigs[ConfigRunParts] | None = None
        self._up_at = parts.clock.monotonic()
        self._up_since = parts.clock.now()
        stores = opened.stores
        # The limits you set from the app are put here, and taken up at once.
        self._day_caps = Held(config.service.day_caps)
        self._run_limits = Held(config.service.run_limits)
        self._caps = DailyCaps(stores.log, parts.clock, self._day_caps, self._day_zone)
        self._job_sessions = JobSessions(opened.jobs)
        self._channels = ReplyPlaces(stores.log, self._job_sessions)
        # One for the process: every config's tools change the same folder.
        self._folder_turns = FolderTurns()
        self._way = RightOfWay(self._woken, self._paused)
        self._awake = StayAwake(parts.keep_awake, self._stays_awake)
        # The queue of each lane: the lanes run at once.
        self._readies = tuple(ReadySessions(self._lanes_moved) for _ in LANES)

        def carried() -> Collection[str]:
            return working_sessions(self._readies)

        # What each session's model writes and thinks now, and what is done for
        # each comment, for the app.
        moved = opened.signals.writing_changed
        self._live = LiveReplies(carried, moved)
        self._thoughts = LiveThoughts(carried, moved)
        self._live_comments = LiveComments(moved)
        # The ticks since the start, so the status is signalled every few.
        self._ticks = 0
        self._questions = OpenQuestions()
        self._asked = AskedKept()
        self._running = RunningSessions()
        # Made only outside safe mode, where something may run.
        self._workers: WorkerLanes | None = None
        # What works on your comments on artifacts, made with the workers.
        self._comments: CommentDesk | None = None
        # Coding as the workers were made with it, the git checked: a git
        # that refuses coding sessions refuses a discard too.
        self._coding: CodingBuild | NoCoding = parts.coding
        # The parts an undo uses, made with the workers when their tools have
        # an undoer. A connection can come before the workers are made, so an
        # undo waits for them.
        self._undo: UndoDeps | None = None
        # The pages' own reads and acts, for a chat. The link's service makes them.
        self._chat_acts: ChatActs | None = None
        self._own_pages_undo = OwnPagesUndo(lambda: self._chat_acts)
        self._workers_made = asyncio.Event()
        # Set once the workers have noted the runs a kill left open, which
        # hold their copies from before this start. Never set in safe mode.
        self._open_runs_noted = False
        # Ready copies no open run held at the start, for the status, or
        # None from the start of the service until they are counted.
        # Safe mode begins none, and says nothing of the copies.
        self._unused_copies: int | None = 0
        self._safe = False
        # Set when you leave safe mode through the link.
        self._leaving_safe_mode = False
        self._heartbeat = (
            None
            if parts.ping is None
            else HeartbeatWatch(parts.ping, parts.clock, self._unwell)
        )
        # The act lock: the link's acts, the service's notices and a
        # pairing's save write the store and the owner file through it one
        # at a time. The phone's desk made it.
        self._act_lock = phone.lock
        self._link_sweep = LinkSweep(
            SweepParts(
                acts=opened.acts, operations=opened.operations, clock=parts.clock
            )
        )
        self._comment_helpers = CommentHelpers(self._let_go, self._take_up)
        self._things = kept_things(
            opened.connection,
            stores.memory,
            opened.artifact_stores,
            CommentDelete(self._comment_helpers, stores.log, opened.acts),
            parts.file_sweep,
            Path(self._config.store.dir),
        )
        self._emptier = DailyEmptier(
            EmptierParts(
                things=self._things,
                acts=opened.acts,
                clock=parts.clock,
                lock=self._act_lock,
                saved=opened.feed_flag.wake,
            )
        )
        self._teller = Teller(
            TellParts(
                acts=opened.acts,
                log=stores.log,
                clock=parts.clock,
                ids=parts.ids,
                lock=self._act_lock,
                copies=self._copies_to_phone,
                saved=self._notice_saved,
            )
        )
        self._sign_in_notices = SignInNotices(
            self._teller,
            self._signed_in_at,
            self._sign_in_seen,
            lambda server: named_account(self._connectors.sets, server),
        )
        # The trace viewer's health, at the address in force: watched here,
        # and given with your settings.
        self._viewer = self._phoenix()
        self._health = HealthWatch(
            self._programs(), self._programs_now, parts.clock, self._teller
        )
        self._sender = Sender(
            SenderParts(
                stores.outbox,
                stores.log,
                parts.clock,
                self._channels,
                self._pick,
                takes_session=self._sends_now,
            )
        )
        self._rollout = RolloutTicker(
            RolloutParts(
                rollout=parts.rollout,
                jobs=self._opened.jobs,
                inbox=stores.inbox,
                log=stores.log,
                clock=parts.clock,
                ids=parts.ids,
                code_revision=parts.code_revision,
                rule=parts.rollout_rule,
                tell=self._teller,
                first_shown=lambda told: first_shown(stores.log, stores.outbox, told),
                instance=self._config.service.instance,
                waits=self._parts.loop_waits,
            )
        )
        self._jobs = JobTicker(self._job_parts())
        self._findings = FindingTeller(self._finding_parts())
        self._mail = MailWatch(
            MailWatchParts(
                saved=self._opened.saved_jobs,
                ledger=self._opened.jobs,
                clock=parts.clock,
                connectors=self._chat_connectors,
                why_not_now=self._why_no_job_now,
                paused=self._paused,
                teller=self._teller,
            )
        )
        # Notices said from inside a call, which cannot wait for the store:
        # a task of their own saves them in order.
        self._said: asyncio.Queue[Told] = asyncio.Queue()
        # The chats' connectors, once the tools are built. A job's start
        # checks its connector tools against them.
        self._connectors = Connectors()

    def _job_parts(self) -> JobParts:
        stores = self._opened.stores
        return JobParts(
            folder=self._folder,
            saved=self._opened.saved_jobs,
            ledger=self._opened.jobs,
            findings=self._opened.findings,
            inbox=stores.inbox,
            outbox=stores.outbox,
            log=stores.log,
            artifacts=self._opened.artifacts.library,
            clock=self._parts.clock,
            repos=code_repos(self._config),
            local_models=self._kept_models,
            skills=self._skills_for,
            profiles=lambda: self._of_active(self._profiles_of),
            wake=self._woken,
            connectors=self._chat_connectors,
            rehearse=self._rollout.rehearse,
            workspaces=self._all_workspaces,
            paused=self._paused,
            starts_here=self._starts_here,
            phone_paired=self._phone_paired,
            mail=lambda could_start: self._mail.ready(could_start),
        )

    def _finding_parts(self) -> FindingTellerParts:
        stores = self._opened.stores
        return FindingTellerParts(
            saved=self._opened.saved_jobs,
            findings=self._opened.findings,
            log=stores.log,
            outbox=stores.outbox,
            clock=self._parts.clock,
            ids=self._parts.ids,
            zone=self._told_zone,
            if_idle=self._if_chats_idle,
            wake=lambda: self._sender.wake.wake(),
        )

    async def _if_chats_idle(
        self, work: Callable[[], Awaitable[Failure | None]]
    ) -> Failure | None:
        # With no workers yet, or none in safe mode, no chat is written to.
        workers = self._workers
        return None if workers is None else await workers.chat.if_idle(work)

    async def run(self, safe: bool, off_since: datetime | None) -> int:
        self._safe = safe
        settled = await self._keys_settled()
        if settled is not None:
            return _store_failed(settled)
        # Built before the lanes, so a client sees the service start, read
        # the runs a kill left open, then serve, and never a closed socket
        # once the store is open.
        owner_link = await self._owner_link_service(safe)
        if isinstance(owner_link, Failure):
            return _store_failed(owner_link)
        pings = await self._pings_noted()
        if pings is not None and not safe:
            return _store_failed(pings)
        if safe:
            await self._safe_mode_told(off_since)
        else:
            told = await self._start_told(off_since)
            if told is not None:
                return _store_failed(told)
            looked = await self._files_looked_at()
            if looked is not None:
                return _store_failed(looked)
            # A client may ask before the lanes run, and the count comes with them.
            self._unused_copies = None
        socket = self._parts.socket(self._folder, owner_link.connect)
        try:
            opened = await socket.open()
            if opened is not None:
                return _store_failed(opened)
            if safe:
                return await self._in_safe_mode(owner_link)
            return await self._serving(socket, owner_link)
        finally:
            await socket.close()

    async def _files_looked_at(self) -> Failure | None:
        # What a command cut off by a kill had changed is known from now on. Left
        # for later, the files you change until then would be taken for its own.
        files = self._opened.stores.files_here
        looked = () if files is None else await files.at(".")
        return looked if isinstance(looked, Failure) else None

    async def _keys_settled(self) -> Failure | None:
        # Taken before a client or a lane can take a yes, so the first strong
        # question already asks for the proof the anchor holds.
        if self._signing is None:
            return None
        log = self._opened.stores.log
        return await keys_settled(self._signing, self._teller, log)

    def _proofs(self) -> ProofsNow:
        proofs = NO_KEY if self._signing is None else self._signing.proofs()
        return replace(proofs, asked_at=self._settings.get().authentication)

    async def _key_used(self, key_id: str, at: str) -> Failure | None:
        # Only a service with keys takes a signature, so only it counts one.
        if self._signing is None:
            return None
        return await self._signing.used(key_id, at)

    def _own_parts(self, safe: bool, operations: OperationStore) -> OwnParts:
        # Each capability's own parts, from the wires `app/main.py` gives.
        wiring = self._parts.wiring
        if wiring is None:
            return OwnParts()
        stores = self._opened.stores
        sources = WireSources(
            config=self._config,
            settings_file=wiring.settings_file,
            folder=self._folder,
            clock=self._parts.clock,
            code_revision=self._parts.code_revision,
            configs=self._parts.configs,
            rollout=self._parts.rollout,
            stores=LinkStores(
                log=stores.log,
                inbox=stores.inbox,
                outbox=stores.outbox,
                jobs=self._opened.jobs,
                operations=operations,
                artifacts=self._opened.artifact_stores,
                connection=self._opened.connection,
            ),
            service=self._running_service(safe),
            built=wiring.built,
            bench_ledger=wiring.bench_ledger,
            compare=wiring.compare,
        )
        return wired(wiring.wires, sources)

    def _versions(self) -> Callable[[DraftReader], Awaitable[JsonValue | Failure]]:
        # What the settings page shows of your versions. A service a test
        # builds with no wiring has no settings file to read a draft from.
        wiring = self._parts.wiring
        if wiring is None:
            return _no_versions
        return partial(versions_shown, wiring.settings_file, self._parts.rollout)

    def _running_service(self, safe: bool) -> RunningService:
        return RunningService(
            parts=self._parts,
            opened=self._opened,
            settings=self._settings,
            teller=self._teller,
            safe=safe,
            caps=self._caps,
            day_caps=self._day_caps,
            run_limits=self._run_limits,
            day_zone=self._day_zone,
            running=self._running,
            questions=self._questions,
            sender=self._sender,
            jobs=self._jobs,
            job_parts=self._job_parts(),
            readies=self._readies,
            workers=lambda: self._workers,
            coding=lambda: self._coding,
            connectors=self._chat_connectors,
            connectors_changed=self._connectors_changed,
            sign_in_seen=self._sign_in_seen,
            wake_lanes=self._woken,
            comment_helpers=self._comment_helpers,
            pause_changed=self._pause_changed,
            undo=lambda: self._undo,
            own_page_takes=self._own_pages_undo.takes,
            holders=self._holders,
            model_health=lambda: self._local,
            models_down=self._models_down,
            tools_in_use=self._tools_in_use,
            run_parts_in_use=self._run_parts_in_use,
            end_safe_mode=self._end_safe_mode,
            act_lock=self._act_lock,
            phone=self._phone,
            signing=self._signing,
        )

    def _models_down(self) -> Mapping[str, datetime]:
        # The watch tells each model by its label; the link names it.
        labels = told_names(self._local)
        down = {each.name: each.down_since for each in self._health.states()}
        return {
            name: since
            for name, label in labels.items()
            if (since := down.get(label)) is not None
        }

    async def _owner_link_service(self, safe: bool) -> LinkService | Failure:
        # The feed starts at the newest place before any client can connect,
        # so a watch never asks for a place the feed has not passed.
        log = self._opened.stores.log
        place = await log.head()
        if isinstance(place, Failure):
            return place
        clock = self._parts.clock
        # No long work outlives the process that ran it: what the last one
        # left running is failed before any client can read it.
        operations = self._opened.operations
        cut_off = await operations.fail_running(utc_text(clock.now()))
        if isinstance(cut_off, Failure):
            return cut_off
        feed_parts = FeedParts(
            log=log,
            wake=self._opened.feed_flag,
            clock=clock,
            outside=self._outside_of,
            service_now=lambda: self._service_now(safe),
            folded=partial(self._opened.signals.collections_changed, MOVED_BY_EVENTS),
        )
        instance = self._config.service.instance
        facts = HelloFacts(
            role="service" if instance == "main" else "trial",
            code_revision=self._parts.code_revision,
            owner=self._owner_facts,
            other_version=other_version(instance),
        )
        context = LinkContext(
            log=log,
            status=lambda: self._link_status(safe),
            inbox=self._opened.stores.inbox,
            feed=Feed(feed_parts, place),
            signals=self._opened.signals,
            ahead=self._ahead,
            outbox=self._opened.stores.outbox,
            places=self._channels,
            clock=clock,
            settings=SettingsParts(
                held=self._settings,
                write=partial(write_owner, self._folder),
                trace_setting=self._config.traces.phoenix_url,
                viewer_up=self._viewer_up,
                restart_viewer=self._parts.restart_viewer,
                versions=self._versions(),
                changed=self._awake.look,
            ),
            operations=LongWork(operations, clock, self._opened.signals),
            default_mode=self._default_mode,
            marks=MARKS,
            attention=ATTENTION,
            own=self._own_parts(safe, operations),
            proofs=self._proofs,
            key_used=self._key_used,
            writing=self._live.now,
            thinking=self._thoughts.now,
            comments=self._live_comments.now,
        )
        runner_parts = RunnerParts(
            acts=self._opened.acts,
            challenges=Challenges(clock, self._parts.ids),
            clock=clock,
            safe=safe,
            reading=lambda: not self._open_runs_noted,
            saved=self._opened.feed_flag.wake,
            lock=self._act_lock,
            ids=self._parts.ids,
            on_trial=self._on_trial,
        )
        runner = ActRunner(context, runner_parts, ACTS, LEVELS)
        self._chat_acts = ChatActs(context, runner, self._parts.ids)
        return LinkService(context, facts, listed_capabilities(), runner)

    def _on_trial(self) -> bool:
        version = self._parts.version
        return version is not None and version.on_trial and not self._open_runs_noted

    def _lanes_moved(self) -> None:
        # A lane picked a session up or put it down: the status lists the
        # sessions worked on, each waiting session's place moved, and a
        # session put down has no model writing in it.
        signals = self._opened.signals
        signals.status_changed()
        signals.queue_changed()
        signals.writing_changed()

    def _ahead(self) -> dict[str, int]:
        # A session is in one lane's line at a pick. One two lanes hold for
        # a moment, as the worker allows, is given the later lane's.
        ahead: dict[str, int] = {}
        for ready in self._readies:
            ahead.update(ready.ahead())
        return ahead

    async def _outside_of(
        self, session_id: str, own: Sequence[Event]
    ) -> Outside | Failure:
        channel = await self._channels.channel_of(session_id)
        if isinstance(channel, Failure):
            return channel
        return outside_of(own, channel)

    async def _service_now(self, safe: bool) -> ServiceNow | Failure:
        # A row not routed yet names, as its conversation, the session it
        # will be saved to.
        pending = await self._opened.stores.inbox.pending()
        if isinstance(pending, Failure):
            return pending
        waiting = frozenset(
            entry.inbound.conversation for entry in pending if is_waiting(entry)
        )
        return ServiceNow(
            safe=safe,
            waiting=waiting,
            carried=frozenset(working_sessions(self._readies)),
            proofs=self._proofs().for_questions,
            asked_at=self._settings.get().authentication,
        )

    async def _link_status(self, safe: bool) -> Status | Failure:
        reading = not self._open_runs_noted
        keep_here = self._settings.get().keep_here
        log = log_shown(self._config.service.instance)
        return await link_status(self._status_parts(), safe, reading, keep_here, log)

    async def _copies_counted(self, workers: WorkerLanes) -> None:
        # In the coding lane between its turns, as every write in a copy
        # is, so no turn works in a copy as it goes and the holders are
        # read as they are then. The rest of the service runs meanwhile.
        counted = partial(self._copies_at_start, workers)
        self._unused_copies = await workers.code.between_turns(counted)

    async def _copies_at_start(self, workers: WorkerLanes) -> int | None:
        # The count of ready copies no open run holds, or None when the
        # copies could not be read.
        coding = self._coding
        if isinstance(coding, NoCoding):
            return 0
        for problem in await coding.clear_test_runs():
            _log.warning("A tests run left by the last service: %s", problem)
        infos = await coding.workspace.workspaces()
        if isinstance(infos, Failure):
            _log.warning("The workspaces could not be read at start: %s", infos.message)
            return None
        await end_left_processes(coding.workspace, infos)
        await finish_discards(coding.workspace, infos)
        return log_unused(infos, workers.holders())

    def _holders(self) -> dict[str, str] | None:
        # Each copy an open run holds, with its session, or None while that
        # is not known: before the open runs are noted, and in safe mode.
        workers = self._workers
        if not self._open_runs_noted or workers is None:
            return None
        return workers.holders()

    async def _workspaces(self) -> str:
        coding = self._parts.coding
        if isinstance(coding, NoCoding):
            return coding.reason
        holders = self._holders()
        if holders is None:
            return HOLDERS_UNKNOWN
        infos = await coding.workspace.workspaces()
        if isinstance(infos, Failure):
            _log.warning("The workspaces could not be listed: %s", infos.message)
            return f"The workspaces could not be listed: {infos.message}"
        return workspaces_text(infos, holders)

    def _safe_notice(self) -> str:
        return safe_notice(self._config.service.instance)

    def _wake_worker(self) -> None:
        if self._workers is not None:
            self._workers.wake()

    def _pick(self, channel: str, session_id: str) -> Channel | None:
        # Every other channel's replies are shown by a client of the link.
        del session_id
        return self._phone.paired_channel() if channel == PHONE_CHANNEL else None

    async def _pings_noted(self) -> Failure | None:
        # Before the first tick, which pings and writes the heartbeat file
        # again, so the file still says when the process before was last
        # alive. Safe mode pings too, so it saves the record if the store
        # lets it, and goes on if not.
        if self._heartbeat is None:
            return None
        at = utc_text(self._parts.clock.now())
        change = pings_began(at, last_alive(self._folder))
        async with self._act_lock:
            saved = await self._opened.acts.save(None, change)
        if not isinstance(saved, Failure):
            return None
        _log.error("The start of the heartbeat pings was not saved: %s", saved.message)
        return saved

    async def _start_told(self, off_since: datetime | None) -> Failure | None:
        # What a start out of safe mode tells: a long time off, and that
        # safe mode was left. A start again in either tells nothing new.
        failed = await self._off_told(off_since)
        if failed is not None:
            return failed
        left = Told("safe_mode", LEFT_SAFE_MODE, needs_you=False)
        return await self._teller.ended(left)

    async def _safe_mode_told(self, off_since: datetime | None) -> None:
        # Safe mode keeps the service taking your messages while a store
        # fails, so a notice it cannot save does not end it. It is logged,
        # and safe mode's own notice is then sent straight, as a notice that
        # needs you must reach you; the next start saves it.
        off = await self._off_told(off_since)
        if off is not None:
            _log.error("The notice of a long time off was not saved: %s", off.message)
        found = Told("safe_mode", self._safe_notice(), needs_you=True)
        failed = await self._teller.began(found)
        if failed is None:
            return
        _log.error("The notice of safe mode was not saved: %s", failed.message)
        paired = self._phone.paired_channel()
        if paired is not None:
            await paired.tell(self._safe_notice())

    async def _off_told(self, off_since: datetime | None) -> Failure | None:
        # Told once for each last heartbeat, which names its episode.
        if off_since is None:
            return None
        episode = utc_text(off_since)
        off = Told("was_off", OFF_A_DAY, needs_you=False, episode=episode)
        return await self._teller.tell(off)

    def _sends_now(self, session_id: str) -> bool:
        # Safe mode runs no chat, so only the service's own notices go out.
        return not self._safe or session_id == service_session_id()

    async def _safe_sending(self) -> None:
        # Safe mode's sender. A store that fails stops its sending for a
        # while, never safe mode, which goes on taking your messages. A
        # stop, or a notice saved, wakes it early.
        wake = self._sender.wake
        while (failed := await self._sender.run()) is not None:
            _log.error("The sender stopped in safe mode: %s", failed.message)
            await wake.wait_at_most(SAFE_SENDER_WAIT_S, self._parts.clock)

    async def _safe_link(self, owner_link: LinkService) -> Failure | None:
        # Safe mode's owner link, kept as its sender is. A store that fails
        # under it fails that client's call, and stops the link for a while,
        # never safe mode, which goes on taking your messages. An exception
        # still ends the service as a crash.
        clock = self._parts.clock
        while True:
            # The link logged its fault already; this line marks the rest.
            await owner_link.until_failed()
            _log.warning(
                "The owner link stopped in safe mode. It runs again in %d seconds.",
                SAFE_LINK_WAIT_S,
            )
            await clock.sleep(SAFE_LINK_WAIT_S)

    async def _in_safe_mode(self, owner_link: LinkService) -> int:
        tasks: dict[str, asyncio.Task[Failure | None]] = {
            "sender": asyncio.ensure_future(self._safe_sending()),
            "ticker": asyncio.ensure_future(run_ticker(self._ticker_parts(True))),
            "owner link": asyncio.ensure_future(self._safe_link(owner_link)),
        }
        notice = self._safe_notice()
        tasks["intake"] = asyncio.ensure_future(
            self._phone.line.run(
                lambda channel: run_safe_intake(self._intake(channel, True), notice)
            )
        )
        try:
            ended = await self._until_stopped(tasks)
        finally:
            await self._sender_stopped(tasks["sender"])
            await _cancel(tasks.values(), self._parts.clock)
        if ended == 0 and self._leaving_safe_mode:
            return EXIT_LEFT_SAFE_MODE
        return ended

    def _end_safe_mode(self) -> None:
        # Stops as a polite stop does, then ends with a status that is not
        # a success. Out of safe mode it is never called: the act refuses.
        if not self._safe:
            raise ValueError("only a service in safe mode can leave it")
        self._leaving_safe_mode = True
        self._stopping.set()

    async def _serving(self, socket: OwnerSocketServer, owner_link: LinkService) -> int:
        # Waited on from the start: a client may meet a fault while the runs
        # a kill left open are read, and then no lane may start.
        link_failed = _owner_link_failed(owner_link)
        try:
            started = await self._started()
            if isinstance(started, int):
                return started
            carried = await self._chats_carried_on(owner_link.context)
            if carried is not None:
                return _store_failed(carried)
            if link_failed.done():
                # Ends as the lanes' own wait would have: 74, or the crash.
                return await self._until_stopped({"owner link": link_failed})
            return await self._run_lanes(started, socket, link_failed)
        finally:
            link_failed.cancel()

    async def _started(self) -> WorkerLanes | int:
        # The workers, once the runs a kill left open are noted, or the exit code.
        built = self._built(await _checked(self._parts.coding))
        if isinstance(built, int):
            return built
        # The sender's own first round sends again what a kill cut off: the
        # outbox gives the oldest rows first, so they still go before any new.
        marked = await built.mark_unfinished()
        if marked is not None:
            return _store_failed(marked)
        # A new version is kept now: it has read all that is saved, and has done
        # nothing outside this Mac. No client's act is taken before this line, so
        # going back to the version before would lose none.
        if self._parts.version is not None:
            refused = await self._parts.version.keep()
            if refused is not None:
                return _store_failed(refused)
        self._open_runs_noted = True
        return built

    async def _chats_carried_on(self, context: LinkContext) -> Failure | None:
        # A kill between an approval and its save leaves a chat waiting for an app
        # that is connected. Known only now, once the connectors are built.
        if context.own.find(ConnectorParts) is None:
            return None
        async with self._act_lock:
            rows = await chats_carried_on(context)
            if isinstance(rows, Failure):
                return rows
            if not rows:
                return None
            saved = await self._opened.acts.save(None, ActChange(accept=rows))
        return saved if isinstance(saved, Failure) else None

    async def _run_lanes(
        self,
        workers: WorkerLanes,
        socket: OwnerSocketServer,
        link_failed: asyncio.Task[Failure | None],
    ) -> int:
        self._awake.look()
        tasks = self._tasks(workers, link_failed)
        try:
            ended = await self._until_stopped(tasks)
            if ended != 0:
                return ended
            await self._stop_politely(tasks, socket)
            return 0
        finally:
            # A failure, a crash or a stop that took too long leaves tasks
            # and commands running, which must not outlive the stores.
            _kill_all(self._toolings)
            await _cancel(tasks.values(), self._parts.clock)
            self._close_tools()
            await _close_connectors(self._toolings, self._parts.clock)

    def _close_tools(self) -> None:
        # Each config's tools, and each copy's kept tools, hold handles on
        # their folders. A cut-off call whose thread still runs keeps the
        # handles of its own walk, and a walk that starts after is refused.
        for tooling in self._toolings:
            tooling.close()
        if self._copies is not None:
            for copies in self._copies:
                copies.close_all()

    def _built(self, coding: CodingBuild | NoCoding) -> WorkerLanes | int:
        # The workers, or the exit code when the settings name tool folders
        # the service cannot use.
        refused = make_tool_folders(self._config.tools)
        if refused is not None:
            _log.error("The tools cannot start: %s", refused)
            return EXIT_CRASH
        self._coding = coding
        if not isinstance(coding, NoCoding):
            self._copies = self._copy_toolings(coding)
        first = self._config_parts(self._config, self._models)

        def build(config: Config) -> ConfigRunParts:
            return self._config_parts(config, self._models_of(config))

        parts = self._parts
        built = BuiltConfigs(build, parts.configs, parts.place, parts.servers_now)
        started_on = first.spec(False).portable_config_id
        built.keep(started_on, first)
        self._local_of.keep(started_on, self._local)
        self._config_parts_of = built

        configs = RunConfigs(self._parts.rollout, built)
        lanes = SessionLanes(first.deps.log, self._job_sessions)

        def worker(lane: Lane, ready: ReadySessions) -> Worker:
            return Worker(
                WorkerParts(
                    deps=first.deps,
                    run_parts=configs,
                    handed_parts=configs.handed,
                    rehearsal_parts=configs.rehearsal,
                    rehearsal_row=self._jobs.rehearsal_row,
                    jobs=self._job_sessions,
                    settled=self._jobs.settled,
                    ready=ready,
                    questions=self._questions,
                    channels=self._channels,
                    sender=self._sender,
                    pick=self._pick,
                    zone=self._zone_now,
                    coding=_shared(coding),
                    lane=lane,
                    lanes=lanes,
                    way=self._way,
                )
            )

        workers = WorkerLanes(
            {
                lane: worker(lane, ready)
                for lane, ready in zip(LANES, self._readies, strict=True)
            },
            lanes,
        )
        self._workers = workers
        self._comments = CommentDesk(
            CommentParts(
                deps=first.deps,
                run_parts=lambda events, kept_here: configs(events, None, kept_here),
                artifacts=self._opened.artifacts,
                way=self._way,
                changed=partial(
                    self._opened.signals.collections_changed,
                    ("artifacts", "comments"),
                ),
                watch=self._live_comments.watch,
                unwatch=self._live_comments.ended,
            )
        )
        # Undo puts back the work folder, which is the place's and not a
        # config's, and makes up for a connector change over the links that
        # every config shares, so the first config's undoers serve every run
        # outside a copy. They refuse a change made in a coding session's
        # copy, as one in another folder.
        self._undo = undo_deps(first.deps)
        self._workers_made.set()
        return workers

    def _copy_toolings(self, coding: CodingBuild) -> tuple[CopyToolings, CopyToolings]:
        # The shown and the kept tools of each copy, with the store's
        # tools as a session's tools have them, but a review's, so a run in
        # a copy can call each tool its spec lists.
        blobs = self._opened.stores.blobs
        on_store = self._store_tools()

        def with_store(
            build: Callable[
                [Config, BlobStore, WorkspaceHandle], CopyTooling | Failure
            ],
            tools: Sequence[ToolProvider],
            skills: Callable[[Tooling, Config], Tooling],
        ) -> Callable[[Config, WorkspaceHandle], CopyTooling | Failure]:
            def made(config: Config, handle: WorkspaceHandle) -> CopyTooling | Failure:
                copy = build(config, blobs, handle)
                if isinstance(copy, Failure):
                    return copy
                copy = replace(copy, tooling=skills(copy.tooling, config))
                if handle.mode == "review":
                    # A review sets up no job and no skill: it only reads,
                    # and what it reads, connectors' answers too, shows its
                    # hidden characters.
                    shown = VisibleResults(copy.tooling.tools)
                    return replace(copy, tooling=replace(copy.tooling, tools=shown))
                # It gets no folder you opened: a repository's own files may
                # lie in one, and a coding run writes only its copy.
                shown = _with_store_tools(copy.tooling, tools)
                return replace(copy, tooling=shown)

            return made

        swaps = self._parts.connector_swaps
        shown = CopyToolings(
            with_store(coding.tooling, on_store.ordinary, lambda tooling, _: tooling),
            swaps,
        )
        kept_here = CopyToolings(
            with_store(coding.tooling, on_store.kept_here, with_skills_here), swaps
        )
        return shown, kept_here

    def _copy_parts(
        self, config_id: str, config: Config, models: ModelSet
    ) -> CopyParts | None:
        # The ports of a run on `config` in a copy, or None with no coding.
        coding = self._coding
        if self._copies is None or isinstance(coding, NoCoding):
            return None
        shown, kept_here = self._copies
        # A child of a coding run explores its copy, and reads pages as any
        # run's child does. A review's spec offers it only the explorer.
        reader = self._parts.reader(config)

        def ports(copies: CopyToolings, handle: WorkspaceHandle) -> CopyDeps | Failure:
            tooling = copies.of(config_id, config, handle)
            if isinstance(tooling, Failure):
                return tooling
            # Every run in a copy is given the runner, but only a coding
            # job's check uses it: other runs are judged by their claims.
            deps = self._deps(tooling, models, reader)
            # The copy is this run's alone, so its changes wait for no other's.
            # It makes no artifacts, and what it reads may be a stranger's.
            deps = dataclasses.replace(
                deps, tests=coding.tests, folder_turns=None, artifacts=None
            )
            return CopyDeps(deps, tooling.executor.wall())

        return CopyParts(partial(ports, shown), partial(ports, kept_here))

    async def _all_workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        # Every copy, for the copy a coding job asks for. With coding off
        # none is made, and the job's session is refused at its turn.
        coding = self._coding
        if isinstance(coding, NoCoding):
            return ()
        return await coding.workspace.workspaces()

    async def _why_no_job_now(
        self, job: ScheduledJob
    ) -> tuple[str, str] | None | Failure:
        # New email can wait for tomorrow. Started now, a run that one of the
        # day's caps ends at once would use the mail up and read none of it.
        problem = await self._jobs.why_not_now(job)
        if problem is not None:
            return problem
        used = await self._caps.used()
        free = await self._is_free(job)
        if isinstance(used, Failure):
            return used
        if isinstance(free, Failure):
            return free
        if no_room_for_a_run(used, self._caps.caps, free):
            return "daily_cap", DAY_IS_FULL
        return None

    async def _is_free(self, job: ScheduledJob) -> bool | Failure:
        # Whether a run of the job starts on a model of this Mac.
        if job.kept_here or self._keep_here():
            return True
        config = await self._of_active(self._config_of)
        if config is None or isinstance(config, Failure):
            return config or False
        first = job.model or config.routes[-1].models[0]
        return any(m.name == first and m.profile.stays_on_mac for m in config.models)

    async def _active_local_models(
        self,
    ) -> Mapping[str, HereOrComing] | None | Failure:
        # What the watch of the programs beside the service asks.
        return await self._of_active(self._local_of)

    async def _kept_models(
        self, own_model: str | None
    ) -> Mapping[str, HealthCheck] | None | Failure:
        # For the start of a job kept on this Mac. None when no config is in use.
        config = await self._of_active(self._config_of)
        if config is None or isinstance(config, Failure):
            return config
        profiles = {entry.name: entry.profile for entry in config.models}
        health, coming = self._models_of(config).health, self._parts.coming
        return kept_models(config.routes, profiles, health, coming, own_model)

    async def _of_active[T](self, of: BuiltConfigs[T]) -> T | None | Failure:
        # A job's first run takes the active config, so what that config
        # has decides whether the job may start. None when no config is in
        # use: the job is refused, and the service goes on.
        rows = await self._parts.rollout.rows()
        if isinstance(rows, Failure):
            return rows
        active = rollout_state(rows).active
        return None if active is None else await of(active)

    async def _starts_here(self, own_model: str | None) -> bool | Failure:
        # With no config in use, no run can start anywhere yet.
        config = await self._of_active(self._config_of)
        if isinstance(config, Failure):
            return config
        return config is not None and config.starts_here(own_model)

    async def _models_for_jobs(self) -> Sequence[NamedModel] | Failure:
        config = await self._of_active(self._config_of)
        if config is None or isinstance(config, Failure):
            return config or ()
        wiring = self._parts.wiring
        return await models_for_jobs(
            config,
            None if wiring is None else wiring.settings_file,
            self._models_of(config).clients,
        )

    def _models_of(self, config: Config) -> ModelSet:
        # Built again only where the settings differ, as once a server moved.
        held = self._model_sets.get(config.stored_as)
        if held is None or held[0] != config:
            held = (config, self._models_built(config))
            self._model_sets[config.stored_as] = held
        return held[1]

    def _models_built(self, config: Config) -> ModelSet:
        return self._read_ahead.goes_first(self._parts.models(config))

    def _is_quiet(self) -> bool:
        # No chat has the models, nothing is paused, and no lane is at work.
        return not (self._way.called.known() or working_sessions(self._readies))

    def _local_checks(
        self, config: Config, models: ModelSet
    ) -> Mapping[str, HereOrComing]:
        profiles = {entry.name: entry.profile for entry in config.models}
        coming = self._parts.coming
        return local_in_use(config.routes, profiles, models.health, coming)

    async def _programs_now(self) -> Mapping[str, HealthCheck]:
        local = await self._active_local_models()
        # A config that cannot be read stops the run that needs it,
        # which says why. Until then the watch keeps to what it knew.
        if not isinstance(local, Failure):
            self._local = local or {}
        return self._programs()

    def _programs(self) -> Mapping[str, HealthCheck]:
        # The programs beside the service, by the names you are told.
        checks: dict[str, HealthCheck] = {}
        if self._viewer is not None:
            checks["Phoenix"] = self._viewer
        if self._models.screen_health is not None:
            checks["Screen"] = self._models.screen_health
        labels = told_names(self._local)
        # One you never downloaded has no server to be down, and one on its
        # way does not answer yet.
        absent = self._parts.not_fetched()
        return checks | {
            labels[name]: check
            for name, check in self._local.items()
            if name not in absent and not check.on_its_way()
        }

    def _config_parts(self, config: Config, models: ModelSet) -> ConfigRunParts:
        # Raises ValueError for a tool schema or a policy rule that cannot
        # be checked, as a chat does at its start.
        parts = self._parts
        stores = self._opened.stores
        tooling, kept_here = session_toolings(
            parts,
            config,
            stores.blobs,
            self._store_tools(),
        )
        # The kept one has the same tools but the store's, so its commands
        # end and its folder closes with this one's.
        self._toolings.append(tooling)
        for each in (tooling, kept_here):
            check_schemas(each.tools)
            check_rules(config.policy.rules, listed(each.tools, config))
        # A connector held back while the service runs is sent as a notice.
        tooling.connectors.held_back.send_to(self._held_back)
        # Every config's tools share the process's connectors, so any
        # config's serve the job ticker's checks.
        self._connectors = tooling.connectors
        for line in tooling.connectors.left_out:
            _log.warning("A connector is left out: %s", line)
        revision = parts.code_revision
        specs = {
            False: self._with_artifacts(
                asking_run_spec(run_spec(config, tooling, revision, False))
            ),
            True: self._with_artifacts(
                asking_run_spec(run_spec(config, kept_here, revision, True))
            ),
        }

        def spec_of_chat(kept_here: bool) -> RunSpec:
            # The limits as you have them now, not as they were at the start, and
            # what the apps have said of their models since.
            spec = parts.levels_said.put_in(specs[kept_here], config.models)
            return held_to(spec, self._run_limits.get())

        def spec_of_job(row: OccurrenceRow, session_kept: bool) -> RunSpec:
            yours = self._run_limits.get()
            spec = job_spec(
                config, row, tooling, kept_here, revision, session_kept, yours
            )
            spec = parts.levels_said.put_in(spec, config.models)
            # A look changes nothing, so it makes no artifact.
            return spec if spec.look is not None else self._with_artifacts(spec)

        def spec_of_rehearsal(row: OccurrenceRow, kept_here: bool) -> RunSpec:
            return dataclasses.replace(spec_of_job(row, kept_here), kind="shadow")

        reader = parts.reader(config)
        return ConfigRunParts(
            deps=self._deps(tooling, models, reader),
            kept_deps=self._deps(kept_here, models, reader),
            spec=spec_of_chat,
            job_spec=spec_of_job,
            shadow_spec=spec_of_rehearsal,
            handed_spec=lambda kept_here: handed_spec(
                spec_of_chat(kept_here), tooling.connectors.by_hand
            ),
            copies=self._copy_parts(specs[False].portable_config_id, config, models),
        )

    def _with_artifacts(self, spec: RunSpec) -> RunSpec:
        return artifact_run_spec(spec, self._opened.artifacts.forms)

    def _deps(
        self,
        tooling: Tooling,
        models: ModelSet,
        reader: OpenChild | None,
    ) -> Deps:
        parts = self._parts
        stores = self._opened.stores
        return Deps(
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
            # A client of the link draws a run's steps from its events, and
            # is told a reply's text as the model writes it.
            observers=Observers(
                writing=(self._live.write,), thinking=(self._thoughts.think,)
            ),
            running=self._running,
            looks_secret=stores.looks_secret,
            daily_cap=self._caps,
            default_mode=self._default_mode,
            keep_here=self._keep_here,
            coming=parts.coming,
            sign_in_state=self._sign_in_state,
            undoer=tooling.undoer,
            screen=models.screen,
            compensator=UndoWithOwnPages(
                self._own_pages_undo,
                self._undone_by(tooling.connectors.compensator),
            ),
            place_names=tooling.connectors.place_names,
            out_of_use=OutOfUse(parts.rollout),
            child_tools=ChildToolsMap(session_children(tooling.tools, reader)),
            check=tooling.check,
            jobs=self._opened.jobs,
            saved_jobs=self._opened.saved_jobs,
            proofs=self._proofs,
            zone=self._told_zone,
            name_finder=parts.name_finder,
            changes_made=stores.changes_made,
            files_here=stores.files_here,
            folder_turns=self._folder_turns,
            artifacts=self._opened.artifacts,
        )

    def _tasks(
        self,
        workers: WorkerLanes,
        link_failed: asyncio.Task[Failure | None],
    ) -> dict[str, asyncio.Task[Failure | None]]:
        comments = self._comments
        if comments is None:
            raise ValueError("the comments' desk is made with the workers")
        parts = self._parts
        sink = SinkAtAddress(self._trace_url, parts.sink)
        stores = self._opened.stores
        projector = TraceProjector(
            stores.log, stores.blobs, stores.folders, sink, parts.cursor
        )
        tasks: dict[str, asyncio.Task[Failure | None]] = {
            "sender": asyncio.ensure_future(self._sender.run()),
            "chat worker": asyncio.ensure_future(_failure_of(workers.chat.run)),
            "handed worker": asyncio.ensure_future(_failure_of(workers.handed.run)),
            # Begun before the coding lane's worker, so it takes the lane
            # first: the copies are seen to before any coding turn, as a
            # turn a kill cut off may wait long on its model.
            "copies": asyncio.ensure_future(self._copies_counted(workers)),
            "coding worker": asyncio.ensure_future(_failure_of(workers.code.run)),
            "background worker": asyncio.ensure_future(
                _failure_of(partial(workers.run_after_undos, BACKGROUND_LANE))
            ),
            "comments": asyncio.ensure_future(_failure_of(comments.run)),
            "projector": asyncio.ensure_future(_projecting(projector, parts.clock)),
            "owner link": link_failed,
            "notices": asyncio.ensure_future(self._saying()),
            "offers": asyncio.ensure_future(_offering(self._repeat_offers())),
            "read ahead": asyncio.ensure_future(
                _reading_ahead(self._read_ahead, self._run_parts_in_use)
            ),
        }
        tasks["intake"] = asyncio.ensure_future(
            self._phone.line.run(
                lambda channel: run_chat_intake(self._intake(channel, False))
            )
        )
        if parts.name_accounts is not None:
            tasks["account names"] = asyncio.ensure_future(
                self._accounts_named(parts.name_accounts)
            )
        tasks["mail watch"] = asyncio.ensure_future(self._mail.run())
        tasks["ticker"] = asyncio.ensure_future(run_ticker(self._ticker_parts(False)))
        return tasks

    def _repeat_offers(self) -> RepeatOffers:
        opened = self._opened
        return RepeatOffers(
            RepeatParts(
                log=opened.stores.log,
                acts=opened.acts,
                jobs=opened.saved_jobs,
                deleted=self._things.store,
                outside=self._outside_of,
                book=offer_book(self._folder),
                model=self._model_on_this_mac,
                way=self._way,
                clock=self._parts.clock,
                zone=self._zone_now,
                lock=self._act_lock,
                saved=opened.feed_flag.wake,
            )
        )

    async def _model_on_this_mac(self) -> AskModel | Failure:
        config = await self._of_active(self._config_of)
        if isinstance(config, Failure):
            return config
        # The offers' look runs in this very process, so a model file that
        # Lamplighter holds is not loaded a second time.
        used = config or self._config
        return await model_on_this_mac(used, self._models_of(used), False)

    def _intake(self, telegram: TelegramChannel, safe: bool) -> ChatIntake:
        stores = self._opened.stores
        workers = self._workers
        routes = RouteDeps(
            outbox=stores.outbox,
            inbox=stores.inbox,
            conversations=self._opened.conversations,
            open_questions=self._questions.for_routing,
            working_for=(
                (lambda channel: ()) if workers is None else workers.working_for
            ),
            channel_of=self._channels.channel_of,
        )
        return ChatIntake(
            channel=telegram,
            inbox=stores.inbox,
            log=stores.log,
            routes=routes,
            running=self._running,
            wake=(lambda: None) if workers is None else workers.wake,
            tell=telegram.tell,
            status=lambda: self._status(safe),
            workspaces=self._workspaces,
            roots=SessionRoots(stores.log),
            default_branches=_default_branches(self._parts.coding),
            pairing=self._phone.code_sent,
            starts_here=self._starts_here,
        )

    def _ticker_parts(self, safe: bool) -> TickerParts:
        # In safe mode nothing is called that could be down, so nothing
        # is watched: the ping alone says the service is unwell. Nor is
        # anything swept: safe mode writes as little as it can.
        pinging = () if self._heartbeat is None else (self._heartbeat,)
        given = (
            self._parts.screen_agents,
            self._parts.screen_sweep,
            self._parts.file_sweep,
        )
        serving = (
            self._link_sweep,
            self._emptier,
            *(watch for watch in given if watch is not None),
        )
        # The feed's flag is raised at each tick too, so an event another
        # program saved reaches the watches within a tick.
        always = (*pinging, self._feed_ticked, self._status_ticked, self._phone.tick)
        return TickerParts(
            folder=self._folder,
            clock=self._parts.clock,
            up_at=self._up_at,
            safe_mode=safe,
            woken=self._woken,
            watchers=always if safe else (*always, self._health_ticked, *serving),
            jobs=None if safe else self._tick,
        )

    async def _feed_ticked(self, at: float) -> None:
        self._opened.feed_flag.wake()

    async def _health_ticked(self, at: float) -> Failure | None:
        # A program that goes down or comes back changes the status. Told
        # at once, the app shows it within a tick, not up to a minute late.
        before = self._health.states()
        failed = await self._health(at)
        if self._health.states() != before:
            self._opened.signals.status_changed()
        return failed

    async def _status_ticked(self, at: float) -> None:
        # The day's use and other parts change with no call to say so, so
        # the status is gathered again about once a minute. The hub tells
        # the clients only if it differs.
        self._ticks += 1
        if self._ticks % STATUS_TICKS == 0:
            self._opened.signals.status_changed()
        # A file changed by hand, a command at the Mac, or a store written
        # by a path nobody thought of moves a mark with no call to say so,
        # so every mark is worked out again at each tick.
        self._opened.signals.every_collection_changed()

    async def _tick(self) -> Failure | None:
        # The rollout moves first, so a job started in the same tick is
        # rehearsed by a candidate that has just moved into shadow.
        moved = await self._rollout.tick()
        if moved is not None:
            return moved
        # What a look found is kept as the jobs' tick settles it, and told after.
        return (
            await self._jobs.tick()
            or await self._findings.tick()
            or await self._sign_ins_told()
        )

    async def _sign_ins_told(self) -> Failure | None:
        # After the jobs' tick, so a job that has just begun to wait is told
        # in the same one, and one found signed in to is not.
        now = utc_text(self._parts.clock.now())
        awaited = {(account, now) for account in self._jobs.awaited_accounts}
        awaited |= self._mail.awaited_accounts()
        if self._workers is not None:
            awaited.update(self._workers.awaited_accounts())
        return await self._sign_in_notices.look(awaited)

    async def _signed_in_at(self, server: str) -> datetime | None | Failure:
        return await signed_in_at(self._connectors, server)

    def _notice_saved(self) -> None:
        # The watches show it, and the sender pushes its phone copy.
        self._opened.feed_flag.wake()
        self._sender.wake.wake()

    def _default_mode(self) -> PermissionMode:
        # Read when a chat starts. The service reads the owner file at its
        # start; a change made while it runs is taken up through the link's
        # settings, not a hand edit of the file.
        return self._settings.get().default_mode

    def _paused(self) -> bool:
        return self._settings.get().paused_since is not None

    def _pause_changed(self) -> None:
        self._way.look_at_pause()
        self._awake.look()

    def _stays_awake(self) -> bool:
        # With nothing to run on time, in safe mode or while you have all
        # work paused, the Mac may sleep.
        return self._settings.get().stay_awake and not (self._safe or self._paused())

    def _keep_here(self) -> bool:
        # Read at each pass of a run, and at each pick while a run holds a
        # call, so switching it through the link is taken up at once.
        return self._settings.get().keep_here

    def _copies_to_phone(self) -> bool:
        # A notice is copied only where it can be pushed, and only while
        # the owner file asks for copies.
        paired = self._phone.paired_channel() is not None
        return paired and self._settings.get().notices_to_phone

    def _zone_now(self) -> ZoneInfo:
        # The zone your times are shown in: yours, or UTC when you set none.
        return zone_in_use(self._settings.get())

    def _told_zone(self) -> ZoneInfo:
        # Read at each message, so a message sent after you travel is told
        # with the time where you are.
        return told_zone(self._settings.get())

    def _day_zone(self) -> ZoneInfo:
        # The spending day turns at your midnight only when you ask and
        # have a zone; else at UTC's, as it always has.
        return day_zone(self._settings.get())

    def _trace_url(self) -> str:
        # The trace store's address, on your trace port when you set one.
        port = self._settings.get().trace_port
        return trace_url(self._config.traces.phoenix_url, port)

    def _phoenix(self) -> HealthCheck | None:
        build = self._parts.phoenix
        return None if build is None else HealthAtAddress(self._trace_url, build)

    async def _viewer_up(self) -> bool:
        return self._viewer is not None and await self._viewer.health() is None

    def _zone_named(self) -> str | None:
        # A proposed job needs a zone you set, never a guess.
        return self._settings.get().zone

    def _phone_paired(self) -> bool:
        return self._settings.get().telegram_user_id is not None

    def _owner_facts(self) -> OwnerFacts:
        return OwnerFacts(
            zone=self._settings.get().zone, phone_paired=self._phone_paired()
        )

    def _unwell(self) -> bool:
        # The fail URL is pinged in safe mode, and while another program
        # reads the bot's messages, so Healthchecks.io alerts you.
        channel = self._phone.line.channel
        taken = channel is not None and channel.taken_since is not None
        return self._safe or taken

    def _store_tools(self) -> StoreTools:
        # The accounts are read at each call, so a job may name one you
        # connected after these were made.
        return store_tools(
            self._parts,
            self._opened,
            self._zone_named,
            self._phone_paired,
            JobToolsParts(
                folder=self._folder,
                saved=self._opened.saved_jobs,
                ledger=self._opened.jobs,
                log=self._opened.stores.log,
                clock=self._parts.clock,
                account_tools=lambda kept_here: account_tools(
                    self._connectors.sets, kept_here
                ),
                skill_problem=self._skill_problem,
                page_to_keep=partial(page_to_keep, self._opened.artifacts.library),
                places=SendPlaces(
                    self._tools_in_use, self._rules_in_use, self._keep_here
                ).lines,
                asker="kept_run",
                starts_here=self._starts_here,
                models=self._models_for_jobs,
                phone_paired=self._phone_paired,
            ),
            self._skill_tools(),
            self._told_zone,
            lambda: self._chat_acts,
        )

    def _undone_by(self, others: Compensator | None) -> Compensator:
        # A change of a skill, a job or a check is taken back here, and all else by
        # `others`.
        own = OwnStores(
            skills=self._version_stores(),
            jobs=self._opened.saved_jobs,
            clock=self._parts.clock,
            skills_changed=self._tell_of_versions,
        )
        checks = CheckUndo(self._opened.saved_jobs, self._parts.clock)
        return OwnUndo(own, JoinedCompensator({CHECKS_SERVER: checks}, others))

    def _skill_tools(self) -> tuple[ToolProvider, ...]:
        # The tools that write a skill write your draft too.
        stores = self._version_stores()
        if stores is None:
            return ()
        deleted = self._opened.stores.deleted
        return (SkillTools(stores, deleted, self._tell_of_versions),)

    def _tell_of_versions(self) -> None:
        # A client with a page of any of these open hears of the change.
        self._opened.signals.collections_changed(VERSION_COLLECTIONS)

    def _version_stores(self) -> VersionStores | None:
        # A service a test builds with no wiring has no settings file to read a
        # draft from.
        wiring = self._parts.wiring
        if wiring is None:
            return None
        return VersionStores(
            settings=wiring.settings_file,
            own_dir=Path(self._config.context.own_dir),
            writes_done=writes_done_file(self._config.store.dir),
            configs=self._parts.configs,
            rollout=self._parts.rollout,
            ids=self._parts.ids,
            clock=self._parts.clock,
            revision=self._parts.code_revision,
        )

    async def _skills_for(self, kept_here: bool) -> frozenset[str] | None | Failure:
        found = await self._of_active(self._skills_of)
        if found is None or isinstance(found, Failure):
            return found
        for_any, here = found
        return here if kept_here else for_any

    async def _skill_problem(self, name: str, kept_here: bool) -> str | Failure | None:
        # A job runs on the active config, whatever the chat that sets it up
        # runs on, so that config's skills are the ones a job can work by.
        found = await self._skills_for(kept_here)
        if isinstance(found, Failure):
            return found
        return skill_not_in_use(name, found or frozenset())

    async def _run_parts_in_use(self) -> ConfigRunParts | None | Failure:
        # Of the config's parts and not the newest built, since an account
        # you just connected is in none until they are built again. An act
        # that starts work is refused until the workers are made with them.
        if self._config_parts_of is None:
            raise ValueError("no act may start work before the workers are made")
        return await self._of_active(self._config_parts_of)

    async def _tools_in_use(self) -> ToolProvider | None | Failure:
        found = await self._run_parts_in_use()
        return found.deps.tools if isinstance(found, ConfigRunParts) else found

    async def _rules_in_use(self) -> Sequence[Rule] | Failure:
        if self._config_parts_of is None:
            raise ValueError("no act may start work before the workers are made")
        found = await self._of_active(self._config_parts_of)
        if isinstance(found, Failure):
            return found
        return () if found is None else found.spec(False).rules

    def _chat_connectors(self) -> Connectors:
        return self._connectors

    async def _sign_in_state(self, server: str, since: str) -> SignInState:
        return await sign_in_state(self._connectors, server, since)

    def _sign_in_seen(self) -> None:
        if self._workers is not None:
            self._workers.look_at_sign_ins()

    async def _connectors_changed(self) -> None:
        # Your connectors built again: the job ticker checks against them at
        # once, and each config's tools, a copy's too, are built on them at
        # its next run. A run under way keeps the tools it was given.
        swapped = await self._parts.swap_connectors()
        if swapped is None:
            return
        swapped.held_back.send_to(self._held_back)
        self._connectors = swapped
        if self._config_parts_of is not None:
            self._config_parts_of.forget()

    async def _accounts_named(
        self, name_accounts: Callable[[], Awaitable[tuple[str, ...]]]
    ) -> None:
        # Knowing whose an account is helps, and no run needs it: a bug here
        # must not end the service.
        clock = self._parts.clock
        try:
            while True:
                if await name_accounts():
                    # Building the connectors again ends their open sessions,
                    # which would cut a call that a run is making.
                    while self._running.any():
                        await clock.sleep(_RUNS_OVER_S)
                    await self._connectors_changed()
                await clock.sleep(_ASK_WHOSE_S)
        except Exception:
            _log.exception("Asking whose the accounts are stopped after an error.")

    def _held_back(self, text: str) -> None:
        # A connector says it from inside a call, which cannot wait for the
        # store, so the notice is saved by a task of its own.
        _log.warning("%s", text)
        self._said.put_nowait(Told("connector", text, needs_you=True))

    async def _saying(self) -> Failure:
        # Saves each notice said from inside a call, in order, until the
        # store fails.
        while True:
            told = await self._said.get()
            failed = await self._teller.tell(told)
            if failed is not None:
                return failed

    def _woken(self) -> None:
        self._sender.wake.wake()
        self._wake_worker()
        if self._comments is not None:
            self._comments.wake.wake()

    async def _let_go(self, comment_id: str) -> None:
        # In safe mode there is no desk, and so no helper.
        if self._comments is not None:
            await self._comments.let_go(comment_id)

    def _take_up(self, comment_id: str) -> None:
        if self._comments is not None:
            self._comments.take_up(comment_id)

    async def _status(self, safe: bool) -> str:
        return await status_of(self._status_parts(), safe)

    def _status_parts(self) -> StatusParts:
        return StatusParts(
            log=self._opened.stores.log,
            inbox=self._opened.stores.inbox,
            outbox=self._opened.stores.outbox,
            places=self._channels,
            clock=self._parts.clock,
            zone=self._zone_now,
            caps=self._caps,
            readies=self._readies,
            questions=self._questions,
            sender=self._sender,
            up_since=self._up_since,
            telegram=self._phone.paired_channel(),
            heartbeat=self._heartbeat,
            health=self._health,
            jobs=self._opened.saved_jobs,
            unused_copies=self._unused_copies,
            paused_since=self._settings.get().paused_since,
            asked=self._asked,
        )

    async def _until_stopped(
        self, tasks: dict[str, asyncio.Task[Failure | None]]
    ) -> int:
        # 0 once a stop is asked for, or the exit code when a task fails.
        # A task that raised raises here, which ends the service as a crash.
        stop = asyncio.ensure_future(self._stopping.wait())
        try:
            waiting = set(tasks.values())
            while waiting:
                done, _ = await asyncio.wait(
                    {*waiting, stop}, return_when=asyncio.FIRST_COMPLETED
                )
                if stop in done:
                    return 0
                for task in waiting & done:
                    waiting.discard(task)
                    failed = task.result()
                    if failed is not None:
                        return _store_failed(failed)
            await stop
            return 0
        finally:
            stop.cancel()

    async def _stop_politely(
        self,
        tasks: dict[str, asyncio.Task[Failure | None]],
        socket: OwnerSocketServer,
    ) -> None:
        clock = self._parts.clock
        stopped = asyncio.ensure_future(self._in_order(tasks, socket))
        bound = asyncio.ensure_future(clock.sleep(STOP_BOUND_S))
        await asyncio.wait({stopped, bound}, return_when=asyncio.FIRST_COMPLETED)
        bound.cancel()
        if stopped.done():
            stopped.result()
        else:
            # Past its bound the stop is still polite: the commands are
            # ended now, and the caller leaves what is left.
            _log.warning("The stop took too long. Ending the commands and leaving.")
            stopped.cancel()
            _kill_all(self._toolings)
            # The close that follows must not take long too.
            for tooling in self._toolings:
                tooling.connectors.kill()
        cleared = clear_starts(self._folder)
        if cleared is not None:
            _log.error("The count of starts could not be emptied: %s", cleared.message)

    async def _in_order(
        self,
        tasks: dict[str, asyncio.Task[Failure | None]],
        socket: OwnerSocketServer,
    ) -> None:
        intake = tasks.get("intake")
        clock = self._parts.clock
        await _cancel(() if intake is None else (intake,), clock)
        # No line comes in after this, from Telegram or from a client.
        await socket.close()
        # The copies' start step waits for the coding lane, so it ends with
        # it; a discard it cut off is finished at the next start.
        workers = (
            "chat worker",
            "coding worker",
            "background worker",
            "comments",
            "copies",
        )
        await _cancel([tasks[name] for name in workers], clock)
        _kill_all(self._toolings)
        await self._sender_stopped(tasks["sender"])
        await _cancel(tasks.values(), clock)

    async def _sender_stopped(self, sender: asyncio.Task[Failure | None]) -> None:
        # The sender ends the send it is in, for a bounded while.
        self._sender.stop()
        bound = asyncio.ensure_future(self._parts.clock.sleep(SENDER_BOUND_S))
        await asyncio.wait({sender, bound}, return_when=asyncio.FIRST_COMPLETED)
        bound.cancel()


def _default_branches(coding: CodingBuild | NoCoding) -> Mapping[str, str]:
    # With coding sessions off, no repository is known, so every review
    # is refused as one of a repository not in your settings.
    return coding.default_branches if isinstance(coding, CodingBuild) else {}


def _owner_link_failed(owner_link: LinkService) -> asyncio.Task[Failure | None]:
    # A fault in the owner link ends the service, as a failed store does in
    # any other task. A client's mistake never reaches this.
    return asyncio.ensure_future(_failure_of(owner_link.until_failed))


async def _no_versions(read: DraftReader) -> JsonValue | Failure:
    del read
    return None


async def _failure_of(work: Callable[[], Awaitable[Failure]]) -> Failure | None:
    # The wait is begun inside the task, so a task cancelled before it
    # first runs leaves no wait made and never awaited.
    return await work()


async def _projecting(projector: TraceProjector, clock: Clock) -> Failure | None:
    # The spans are a view of the log: their failure is told and the
    # service goes on, and a bug in the projector must not end it.
    def first_failure(failure: Failure) -> None:
        _log.warning("Spans are not being sent: %s", failure.kind)

    def ended(failure: Failure) -> None:
        _log.warning("Sending spans stopped: %s", failure.kind)

    try:
        await project_while_open(projector.run_pass, clock, first_failure, ended)
    except Exception:
        _log.exception("Sending spans stopped after an error in the projector.")
    return None


async def _offering(offers: RepeatOffers) -> Failure | None:
    # An offer is an extra: a bug in it must not end the service.
    try:
        await offers.run()
    except Exception:
        _log.exception("The chats' offers stopped after an error.")
    return None


async def _reading_ahead(ahead: ReadAhead, new_chat: NewChat) -> Failure | None:
    # Without it a first reply only takes longer: a bug in it must not end
    # the service.
    try:
        await ahead.run(new_chat)
    except Exception:
        _log.exception("Reading ahead stopped after an error.")
    return None


async def _cancel(tasks: Iterable[asyncio.Task[Failure | None]], clock: Clock) -> None:
    # Cancels each task and waits for them, at most `CANCEL_BOUND_S`.
    waiting = [task for task in tasks if not task.done()]
    for task in waiting:
        task.cancel()
    if not waiting:
        return
    ended = asyncio.ensure_future(asyncio.wait(waiting))
    bound = asyncio.ensure_future(clock.sleep(CANCEL_BOUND_S))
    await asyncio.wait({ended, bound}, return_when=asyncio.FIRST_COMPLETED)
    bound.cancel()
    ended.cancel()
    left = sum(1 for task in waiting if not task.done())
    if left:
        _log.warning("%d tasks did not end when cancelled, and are left.", left)


def _kill_all(toolings: Iterable[Tooling]) -> None:
    # An executor's kill ends every command any `run` in this process
    # started, so this reaches the commands of each copy's tools too.
    for tooling in toolings:
        tooling.executor.kill_all()


def _shared(coding: CodingBuild | NoCoding) -> CodingParts | NoCoding:
    # What the coding runs on every config share: a copy's tools are each
    # config's own, and come with the config's parts.
    if isinstance(coding, NoCoding):
        return coding
    return CodingParts(coding.workspace, coding.rules, coding.review)


async def _checked(coding: CodingBuild | NoCoding) -> CodingBuild | NoCoding:
    # The git is asked once, at the start: one without the fix refuses
    # every coding session, saying what is wrong with it.
    if isinstance(coding, NoCoding):
        return coding
    problem = await coding.git_problem()
    if problem is None:
        return coding
    _log.error("Coding sessions are refused: %s", problem)
    return NoCoding(problem)


async def _close_connectors(toolings: Sequence[Tooling], clock: Clock) -> None:
    # Every server's session closes at once, at most `CLOSE_BOUND_S`.
    closing = [asyncio.ensure_future(each.connectors.close()) for each in toolings]
    ended = asyncio.ensure_future(asyncio.wait(closing))
    bound = asyncio.ensure_future(clock.sleep(CLOSE_BOUND_S))
    await asyncio.wait({ended, bound}, return_when=asyncio.FIRST_COMPLETED)
    bound.cancel()
    ended.cancel()
    if all(task.done() for task in closing):
        for task in closing:
            # A close that raised is a bug, and goes on up.
            task.result()
        return
    _log.warning("The connectors did not close in time, so their programs are killed.")
    for each in toolings:
        each.connectors.kill()
    for task in closing:
        task.cancel()
