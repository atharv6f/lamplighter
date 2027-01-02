"""The world of a service table run: a store folder, Telegram, the made-up tools, you.

Each process runs the whole service, `run_service`, on an event loop and a
clock of its own, and its clock starts where the last process's stopped.
Every port the service is built with is counted, and the hook kills the
process at a planned write: the loop stops, and every task of the process
is ended where it waits, so nothing it held in memory reaches the next
process. The store's connection is closed, as the operating system would
close it, and the store's lock must then be free, as it is after a kill.
You are part of the world: your messages wait on Telegram before the
first process, each from its own time, and you press your answer to a
question, or type its code or a stop, when the scenario says you do, and
ask at the terminal for a run's undo when the scenario has you undo one.
The scenario may also have the service stopped politely, as
launchd stops it, once in a run.
"""

import asyncio
import contextlib
import dataclasses
import hashlib
import os
import re
import shutil
import signal
import sqlite3
from collections.abc import (
    AsyncGenerator,
    Callable,
    Coroutine,
    Generator,
    Mapping,
    Sequence,
)
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

from lamplighter.adapters import (
    ChatSearch,
    FakeCheck,
    FakeExecutor,
    FakeNameFinder,
    FakeProofs,
    FakeWordReader,
    FakeWorkbookReader,
    FileLedger,
    HeldCheck,
    JobProposals,
    JsonKeyFile,
    MadeUpWorld,
    NotifyingInbox,
    NotifyingLog,
    StoreKeyFolder,
    WorldTools,
)
from lamplighter.adapters.builtin_tools import BuiltinUndoer, open_work_folder
from lamplighter.adapters.fake_images import FakeImagePreparer
from lamplighter.adapters.fake_secrets import FakeSecrets
from lamplighter.adapters.file_trace_cursor import FileTraceCursor
from lamplighter.adapters.in_memory import (
    InMemoryConfigStore,
    InMemoryMailbox,
    InMemoryRepoHost,
    InMemoryRepoRemote,
    InMemoryRolloutLedger,
    InMemoryTestRunner,
    InMemoryTraceSink,
    InMemoryWorkspace,
    MadeUpMail,
)
from lamplighter.adapters.owner_socket_server import SOCKET_FILE, OwnerSocketServer
from lamplighter.adapters.redacting import Redaction
from lamplighter.adapters.sqlite import (
    SqliteConversations,
    SqliteFindingStore,
    SqliteFolderStore,
    SqliteJobLedger,
    SqliteJobStore,
    SqliteSessionSearch,
    open_database,
)
from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.app import service
from lamplighter.app.bench_settings import read_rollout_rule
from lamplighter.app.chat import Connectors, Tooling
from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.coding_parts import CodingBuild, CopyTooling
from lamplighter.app.config import Config
from lamplighter.app.config_record import refused_config
from lamplighter.app.folder_writes import writes_done_file
from lamplighter.app.held_secrets import HeldSecrets
from lamplighter.app.link import OwnParts, SignalHub
from lamplighter.app.link.bench_book import BenchBook
from lamplighter.app.link.own_parts import LinkWiring
from lamplighter.app.link.wire_checks import wire_checks
from lamplighter.app.link.wire_coding import wire_coding
from lamplighter.app.link.wire_deleted import wire_deleted
from lamplighter.app.link.wire_folders import wire_folders
from lamplighter.app.link.wire_improvement import (
    LoopBuilt,
    LoopRead,
    OwnFolder,
    wire_improvement,
)
from lamplighter.app.link.wire_job_rehearsing import wire_job_rehearsing
from lamplighter.app.link.wire_jobs import wire_jobs
from lamplighter.app.link.wire_manage_sessions import wire_manage_sessions
from lamplighter.app.link.wire_phone import wire_phone
from lamplighter.app.link.wire_quiet_lanes import wire_quiet_lanes
from lamplighter.app.link.wire_reply_place import wire_reply_place
from lamplighter.app.link.wire_reruns import wire_reruns
from lamplighter.app.link.wire_run_record import (
    wire_attention_sessions,
    wire_run_record,
)
from lamplighter.app.link.wire_safe_mode_messages import wire_safe_mode_messages
from lamplighter.app.link.wire_secrets import wire_secrets
from lamplighter.app.link.wire_sessions import wire_session_shelf, wire_sessions
from lamplighter.app.link.wire_signed_confirmation import wire_signed_confirmation
from lamplighter.app.link.wire_undo import wire_undo
from lamplighter.app.link.wire_version import wire_version
from lamplighter.app.main import (
    act_store_on,
    artifact_parts,
    artifact_stores_on,
    operation_store_on,
    rollout_ledger,
    stores_on,
)
from lamplighter.app.model_keys import held_keys
from lamplighter.app.owner import Owner, write_owner
from lamplighter.app.readers import ChatReader
from lamplighter.app.safe_mode import count_start
from lamplighter.app.service import (
    EXIT_LEFT_SAFE_MODE,
    ServiceParts,
    ServiceStores,
    run_service,
)
from lamplighter.app.signing_keys import KeySources
from lamplighter.app.single_instance import lock_store
from lamplighter.core import (
    NO_CODE_SETTINGS,
    GrantedSet,
    Held,
    NoCoding,
    ReviewStartParts,
    Wake,
)
from lamplighter.core.event_types import NOTICE_SAVED, TOOL_RESULT
from lamplighter.core.kept_image import keep_image
from lamplighter.core.link.use_tally import OwnUse
from lamplighter.core.page_layouts import PageLayouts
from lamplighter.core.policy import PolicySettings
from lamplighter.ports import (
    END_STATES,
    JOBS_CHANNEL,
    SESSION_ATTRIBUTE,
    WAKE_CHECKED,
    BlobStore,
    Check,
    CheckRef,
    CheckVerdict,
    Clock,
    ConfigStore,
    Failure,
    JobLedger,
    JobResult,
    JobSkip,
    JsonObject,
    MailMark,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    OccurrenceRow,
    OccurrenceState,
    Outbound,
    Plan,
    RolloutLedger,
    RowsQuery,
    SavedMailMark,
    Secret,
    TestReport,
    ToolResult,
    WakeAnswer,
    WorkspaceHandle,
    approval_code,
    canonical_json,
    inbound_event_id,
    service_session_id,
    utc_text,
)
from lamplighter.ports.owner_link import NewConnection
from scripts.made_up_jobs import write_jobs
from tests.account_kit import no_checks
from tests.crash_table.world import ASKED_TEXT, nothing_left
from tests.fake_bot_api import OWNER_ID, MadeUpToken
from tests.faults.hook import FaultHook, Passed, Point
from tests.hex_ids import HexIds
from tests.invariants import (
    Expected,
    Saved,
    Seen,
    SeenRequest,
    SeenTick,
    open_jobs,
)
from tests.kill_kit import Killed, as_the_model_gave
from tests.link.version_kit import made_up_version
from tests.lying_tools import Lie, LyingTools
from tests.made_up_keys import KEY
from tests.mail_start_kit import READ_MAIL
from tests.model_by_request import ModelByRequest, model_set
from tests.model_samples import PROFILE
from tests.no_reader import no_reader
from tests.owner_link.own_parts import no_try
from tests.port_counter import (
    CountedActs,
    CountedAnchor,
    CountedBlobs,
    CountedCheck,
    CountedConfigs,
    CountedConversations,
    CountedCursor,
    CountedExecutor,
    CountedFindingStore,
    CountedInbox,
    CountedJobs,
    CountedJobStore,
    CountedKeyFile,
    CountedLedger,
    CountedLog,
    CountedModel,
    CountedOperations,
    CountedOutbox,
    CountedProofs,
    CountedRollout,
    CountedSink,
    CountedTestRunner,
    CountedTools,
    CountedUndoer,
    CountedWorkspace,
    Counter,
    When,
)
from tests.real_folder import RealFolder, new_folder
from tests.redaction_kit import NO_SECRETS, keychain_with_key
from tests.saved_jobs_kit import jobs_saved
from tests.service_kit import (
    PID,
    REVISION,
    SETTINGS,
    ZONE,
    in_use,
    place_of,
    service_config,
)
from tests.service_table.counted_telegram import CountedTelegram, sending
from tests.service_table.fetched_pages import FetchedPages
from tests.service_table.jobs_by_link import put_draft
from tests.service_table.owed_skill import SkillOwed, skill_owed
from tests.service_table.rollout_play import (
    put_in_share,
    rollout_done,
    world_configs,
)
from tests.service_table.scenarios import (
    APPROVAL_MINUTES,
    CheckFile,
    ServiceScenario,
    your_texts,
)
from tests.service_table.scripted_delete import ChatDeleter, delete_chat
from tests.service_table.scripted_jobs import JobsInApp, change_jobs
from tests.service_table.scripted_link import LinkClient, use_link
from tests.service_table.scripted_modes import ModeChanger, change_modes
from tests.service_table.scripted_phone import NEW_PHONE_ID, PhoneChanger, change_phone
from tests.service_table.scripted_place import PlaceChanger, change_place
from tests.service_table.scripted_promote import Promoter, promote_in_the_app
from tests.service_table.scripted_rerun import FROM_STEP, Rerunner, ask_again
from tests.service_table.scripted_resume import Resumer, resume, take_back_late
from tests.service_table.scripted_rules import PermissionSetter, set_permission
from tests.service_table.scripted_signer import Signer, anchor_your_key, sign_in_the_app
from tests.service_table.scripted_terminal import TerminalYou, undo_at_terminal
from tests.service_table.scripted_work import (
    TRY,
    WorkAsker,
    all_ended,
    ask_for_work,
    made_up_try,
)
from tests.sheet_kit import NO_EXCEL, NO_SHEETS
from tests.short_folder import short_folder
from tests.sim_bot_api import SimBotApi, Update
from tests.store_reading import (
    read_brought_back,
    read_saved,
    read_unsettled,
)
from tests.test_rollout_rule import RULE_FILE
from tests.tooling_kit import ENDED_WELL
from tests.waiting_clock import JumpingClock
from tests.workspace_kit import CODE_RULES, REPOS

STORE_TIMEOUT_S = 5.0
# The command the service acts on at once and never saves.
NEW = "/new"
# How often, on the clock, the world looks whether all is done, and how
# long a process may take before it is stopped politely all the same.
LOOK_S = 60.0
DEADLINE_S = 3 * 3600.0
# The time from one process's end to the next start. Safe mode trips at
# three starts within ten minutes, and a process killed in its first ten
# minutes leaves its start in the count, so starts this far apart test a
# restart, not safe mode.
RESTART_S = 11 * 60.0
# More processes than any run needs after its kills.
MOST_PROCESSES = 6
# Hooks with no time passing on the clock: the hook runs before a port call
# and after it. A process of a scenario runs at most about 230.
MOST_CALLS_AT_ONE_TIME = 2_000
# More waits than any task of a killed process has left to end.
MOST_ENDS = 1_000
CURSOR_TARGET = "made-up-phoenix"
# The line of a reply that tells you how to undo its run.
_UNDO_LINE = re.compile(r"\[Undo at the Mac: lamplighter undo (\S+) (\d+)\]")


@dataclass
class ServiceWorld:
    """What outlives every process of one run.

    `clock` is the running process's clock, or the last one's once it
    has ended: each process's clock starts where the last one's stopped.
    `answered` says you have given your answer to the question,
    `stop_typed` that you have typed your stop, and `stopped` that the
    service was stopped politely. `ticks` is each job tick that returned,
    and `quiet_at` the time the world was last seen with all done.
    `terminal` is you at the terminal, when the scenario has you undo a
    run there, and `terminal_wrong` each way your terminal's task, or an
    app's, failed. `apps` are you at
    the owner link, in each app the scenario names, `asker` you asking
    for long work there, and `changer` you tightening your chat's mode
    there, when the scenario has you do so, `placer` you naming your chat
    and moving it there while it asks you, `deleter` you deleting your
    chat there, `resumer` you taking a message back and leaving safe
    mode there, `permission_setter` you setting a permission there, and
    `phone` you pairing a second phone there, then unpairing it, `signer` you
    setting up your key there and saying yes with it, and `rerunner` you asking the
    model again at your chat's first step there, or running the run again
    from a step. `held_press` is your
    answer to a question, held until you have tightened the mode, or named
    and moved the chat. `folder` is the
    real work folder of the built-in tools, when the scenario has them.
    `check` answers the scenario's check or wake test, when it has one, and
    `wake_wrong` holds each time the test ran again for a message after its
    answer was saved.
    `fetched` is each page `web_fetch` fetched, when the scenario has pages.
    `spun` says the last process was ended for making port calls with no
    time passing, without end. `copies` are the copies of your made-up
    repository, which outlive every process as the disk would, when the
    scenario's settings have a `[code]` table. `exits` holds the exit
    code of each process that ended by itself, in order. `link` is the
    running process's owner link, `reads` counts its reads of the inbox,
    `racing` says a late take back is being sent from inside one, and
    `resumed_before` says the process started after your resume. `said_before_delete`
    says your message from the phone in the delete's moment was sent, and
    `before_empty` is what the store held before you emptied your chat.
    `configs` and `rollout` are the stored configs and the rollout's rows,
    which outlive every process as the disk would, and `owed` your draft
    and what the rollout's rows left owed, when the scenario puts a rule.
    `jobs_app` is you changing your jobs in the app, when the scenario
    has you do so.
    """

    root: Path
    config: Config
    scenario: ServiceScenario
    api: SimBotApi = field(default_factory=SimBotApi)
    made: MadeUpWorld = field(default_factory=MadeUpWorld)
    sink: InMemoryTraceSink = field(default_factory=InMemoryTraceSink)
    ids: HexIds = field(default_factory=HexIds)
    lie: Lie = field(default_factory=Lie)
    clock: JumpingClock = field(default_factory=JumpingClock)
    shown: list[Outbound] = field(default_factory=list[Outbound])
    requests: list[ModelRequest] = field(default_factory=list[ModelRequest])
    passed: list[Passed] = field(default_factory=list[Passed])
    ticks: list[SeenTick] = field(default_factory=list[SeenTick])
    quiet_at: str | None = None
    terminal: TerminalYou | None = None
    terminal_wrong: list[str] = field(default_factory=list[str])
    apps: tuple[LinkClient, ...] = ()
    asker: WorkAsker | None = None
    changer: ModeChanger | None = None
    permission_setter: PermissionSetter | None = None
    owed: SkillOwed | None = None
    placer: PlaceChanger | None = None
    deleter: ChatDeleter | None = None
    before_empty: Saved | None = None
    resumer: Resumer | None = None
    promoter: Promoter | None = None
    phone: PhoneChanger | None = None
    signer: Signer | None = None
    rerunner: Rerunner | None = None
    redaction: Redaction = NO_SECRETS
    held_press: Callable[[], object] | None = None
    folder: RealFolder | None = None
    check: FakeCheck | None = None
    wake_wrong: list[str] = field(default_factory=list[str])
    fetched: list[str] = field(default_factory=list[str])
    spun: str | None = None
    copies: InMemoryWorkspace | None = None
    jobs_app: JobsInApp | None = None
    job_asked: tuple[str, str] | None = None
    configs: ConfigStore = field(
        default_factory=lambda: InMemoryConfigStore(refused_config)
    )
    rollout: RolloutLedger = field(default_factory=InMemoryRolloutLedger)
    answered: bool = False
    stop_typed: bool = False
    stopped: bool = False
    processes: int = 0
    exits: list[int] = field(default_factory=list[int])
    link: NewConnection | None = None
    reads: int = 0
    racing: bool = False
    resumed_before: bool = False
    said_before_delete: bool = False

    @property
    def store(self) -> Path:
        """Give the store's folder."""
        return Path(self.config.store.dir)

    @property
    def book(self) -> Path:
        """Give the bench's book, where a check's measures are kept."""
        return self.root / "bench" / "ledger.jsonl"

    def now(self) -> datetime:
        """Give the time of day on the world's clock."""
        return self.clock.now()

    def seen(self) -> Seen:
        """Give what the outside saw, but a `/new`, which the service never saves."""
        stays = PROFILE.stays_on_mac
        session_of = sessions_by_text(self.kept())
        folder = self.folder
        return Seen(
            given=tuple(
                ("telegram", native_id(u))
                for u in self.api.updates
                if not is_new(u) and not is_code(u)
            ),
            shown=tuple(self.shown),
            starts=(*self.made.started, *(folder.started if folder else ())),
            changes=(
                *self.made.changed,
                *(folder.changed if folder else ()),
                *self._jobs_set_up(),
            ),
            requests=tuple(
                SeenRequest(session_of[_first_said(r)], stays, r) for r in self.requests
            ),
            ticks=tuple(self.ticks),
            quiet_at=self.quiet_at,
        )

    def _jobs_set_up(self) -> tuple[tuple[str, str], ...]:
        # The call that set your job up, once for each time it is in the store.
        if self.job_asked is None:
            return ()
        return (self.job_asked,) * len(jobs_saved(self.store))

    def expected(self) -> Expected:
        """Give the jobs there are through the run, from the scenario's text."""
        if not self.scenario.your_jobs:
            return Expected()
        return Expected(jobs=self.scenario.your_jobs)

    def saved(self) -> Saved:
        """Give what the store holds."""
        return read_saved(self.store)

    def kept(self) -> Saved:
        """Give what the store would hold with the chat you deleted brought back.

        So the rules about messages and replies hold it too. Once you empty
        it, it is what the store held just before.
        """
        if self.before_empty is not None:
            return self.before_empty
        saved = self.saved()
        deleter = self.deleter
        if deleter is None or deleter.deleted is None or deleter.chat is None:
            return saved
        return read_brought_back(self.store, deleter.chat)


def native_id(update: Update) -> str:
    """Give the id the service gives an update, as Telegram's adapter makes it."""
    if "callback_query" in update.body:
        return f"c:{update.body['callback_query']['id']}"
    message = update.body["message"]
    return f"m:{message['chat']['id']}:{message['message_id']}"


def is_new(update: Update) -> bool:
    """Say whether the update is a `/new`."""
    return update.body.get("message", {}).get("text") == NEW


def is_code(update: Update) -> bool:
    """Say whether the update is a pairing's code, which only the pairing takes."""
    sender = update.body.get("message", {}).get("from", {}).get("id")
    return sender == NEW_PHONE_ID


def sessions_by_text(saved: Saved) -> dict[str, str]:
    """Give each text taken into the inbox, and the session that took it.

    A text more than one session took names the session it began. A
    request's first text you wrote begins its session or its run, and a
    later message may say what another session began with, as the code
    of a strong question typed again does.
    """
    takers: dict[str, set[str]] = {}
    began: dict[str, tuple[int, str]] = {}
    for row in saved.inbox:
        if row.routed is None:
            continue
        session_id, seq = row.routed
        takers.setdefault(row.inbound.text, set()).add(session_id)
        if session_id not in began or seq < began[session_id][0]:
            began[session_id] = (seq, row.inbound.text)
    firsts = {text: session_id for session_id, (_, text) in began.items()}
    return {
        text: next(iter(sessions)) if len(sessions) == 1 else firsts[text]
        for text, sessions in takers.items()
        if len(sessions) == 1 or text in firsts
    }


def _first_said(request: ModelRequest) -> str:
    # The first text you wrote in a request is the message that began its
    # session, which a compaction quotes.
    return your_texts(request)[0]


class NeverUp:
    """A program beside the service that never answers. Satisfies HealthCheck."""

    async def health(self) -> Failure | None:
        return Failure("unavailable", "none", "It refused the connection.", "viewer")


def is_done(world: ServiceWorld) -> bool:
    """Say whether every update is taken and nothing is left to do with it.

    A `/new` is taken once Telegram has it confirmed, since the service
    confirms it only after it has acted on it. A job's run is done once its
    row is in an end state, and an undo you want once one has ended: you
    want one once a reply has shown you its undo line. With an app at the
    owner link, a row on the Mac is done once the app said it showed it.
    A candidate in share is done once its wait started, or you promoted it.
    Your jobs are changed once the service answered each act. A viewer that
    never answers is done with once you were told.
    """
    saved = world.kept()
    taken = {row.inbound.native_id for row in saved.inbox}
    api = world.api
    saved_ones = {native_id(u) for u in api.updates if not is_new(u) and not is_code(u)}
    acted_on = all(u.update_id < api.confirmed_below for u in api.updates if is_new(u))
    settled = all(row.state in END_STATES for row in saved.occurrences)
    undone = _to_undo(world) is None
    asker = world.asker
    worked = asker is None or all_ended(asker, world.store)
    jobs_app = world.jobs_app
    changed = jobs_app is None or jobs_app.finished
    play = world.scenario.in_share
    moved = play is None or rollout_done(world.store, play)
    seen_in_use = world.promoter is None or world.promoter.promoted
    put = world.permission_setter is None or world.permission_setter.done
    placed = world.placer is None or world.placer.done
    deleter = world.deleter
    # An emptied chat goes from the trace store in a pass of its own, which a
    # kill can cut off. The next start does it again.
    deleted = deleter is None or (deleter.done and not still_traced(world))
    resumer = world.resumer
    resumed = resumer is None or (resumer.done and (not resumer.late or resumer.raced))
    phoned = world.phone is None or world.phone.done
    signed = world.signer is None or world.signer.enrolled
    asked_again = world.rerunner is None or world.rerunner.done
    # The service tells of a program once it failed three ticks in a row.
    told = not world.scenario.viewer_down or any(
        event.type == NOTICE_SAVED
        for event in saved.events.get(service_session_id(), ())
    )
    shown = not world.apps or all(
        row.state not in ("pending", "sending")
        for row in saved.outbox
        if row.out.place == "mac"
    )
    return (
        saved_ones <= taken
        and acted_on
        and settled
        and undone
        and shown
        and worked
        and changed
        and placed
        and deleted
        and resumed
        and put
        and moved
        and seen_in_use
        and phoned
        and signed
        and asked_again
        and told
        and nothing_left(saved)
    )


def still_traced(world: ServiceWorld) -> list[str]:
    """Give the spans the trace store holds of the chat you emptied.

    A chat you only deleted keeps its trace, as it can come back.
    """
    deleter = world.deleter
    if deleter is None or deleter.emptied is None:
        return []
    return [
        span.name
        for span in world.sink.held
        if span.attributes[SESSION_ATTRIBUTE] == deleter.chat
    ]


def new_world(scenario: ServiceScenario) -> ServiceWorld:
    """Give a world with an empty store, paired with you, and your messages waiting.

    The folder's path is short, since the socket's path must be.
    """
    root = short_folder()
    config = service_config(root)
    policy = PolicySettings(approval_minutes=APPROVAL_MINUTES, rules=scenario.rules)
    config = scenario.settings(dataclasses.replace(config, policy=policy))
    folder = new_folder() if scenario.in_a_folder else None
    if folder is not None:
        config = _working_in(config, folder)
    world = ServiceWorld(root=root, config=config, scenario=scenario, folder=folder)
    if config.code is not None:
        world.copies = InMemoryWorkspace(root / "copies", REPOS, {"shop": CODE_RULES})
    _fill_store(world)
    world.api.on_sent = lambda body, message_id: _taken(world, body, message_id)
    _with_apps(world, scenario)
    _with_jobs_app(world, scenario)
    _with_versions(world, scenario)
    if scenario.undoes:
        world.terminal = TerminalYou(lambda: _to_undo(world))
    start = world.now()
    for said in scenario.said:
        at = start + timedelta(seconds=said.after_s)
        world.api.message(said.text, at, said.twice)
    return world


def _fill_store(world: ServiceWorld) -> None:
    # What the store holds before the first process: you, and whatever
    # the scenario puts there.
    scenario = world.scenario
    world.store.mkdir(mode=0o700, parents=True)
    assert write_owner(world.store, Owner(OWNER_ID, ZONE)) is None
    if scenario.your_jobs:
        write_jobs(world.store, scenario.your_jobs)
    if scenario.safe_mode:
        _crashed_thrice(world.store, world.clock.now())
    if scenario.check_file is not None:
        world.check = _with_check_file(world.store, scenario.check_file)
    play = scenario.in_share
    if play is not None:
        made = put_in_share(world.config, play)
        # With no wait, nothing goes in use until you promote it.
        world.promoter = None if play.waits else Promoter(made)
    if scenario.signs:
        anchor_your_key(world.store)


def _with_apps(world: ServiceWorld, scenario: ServiceScenario) -> None:
    # You at the owner link, in each app the scenario names and as each
    # scripted you it has.
    world.apps = tuple(LinkClient(name) for name in scenario.link_clients)
    if scenario.asks_long_work:
        world.asker = WorkAsker()
    if scenario.tightens_mode:
        world.changer = ModeChanger()
    if scenario.moves_chat:
        world.placer = PlaceChanger()
    if scenario.deletes_chat:
        world.deleter = ChatDeleter(
            partial(_before_delete, world),
            partial(_kept_before_empty, world) if scenario.empties_deleted else None,
        )
    if scenario.resumes:
        late = scenario.takes_back_at is not None
        world.resumer = Resumer(kept=len(scenario.said), late=late)
    if scenario.puts_rule:
        world.permission_setter = PermissionSetter()
    if scenario.signs:
        world.signer = Signer()
    world.rerunner = _rerunner(scenario)
    if scenario.changes_phone:
        world.phone = PhoneChanger()
        # The key you take is a secret from then on: any store it reaches
        # is wrong, and the world keeps it.
        world.redaction = Redaction(
            (),
            lambda store, name: world.terminal_wrong.append(
                f"a secret {name} reached the {store}"
            ),
        )


def _rerunner(scenario: ServiceScenario) -> Rerunner | None:
    # You asking the model again, or running your chat's run again.
    if scenario.asks_again:
        return Rerunner()
    if scenario.re_runs_from is not None:
        return Rerunner(call=FROM_STEP, step=scenario.re_runs_from)
    return None


def _with_jobs_app(world: ServiceWorld, scenario: ServiceScenario) -> None:
    # You changing your jobs in the app, and the draft you save there
    # waiting in the store.
    app_jobs = scenario.app_jobs
    if app_jobs is None:
        return
    world.jobs_app = app_jobs.you()
    if app_jobs.draft_waiting:
        put_draft(world.store, world.book)


def _with_versions(world: ServiceWorld, scenario: ServiceScenario) -> None:
    # The settings' config is the one in use, but where you put a rule: your
    # draft is a settings file of its own then, and its config is in use.
    # A candidate in share is read from the store's ledger and configs,
    # which outlive the process.
    if scenario.in_share is not None:
        store_dir = world.config.store.dir
        world.rollout, world.configs = (
            rollout_ledger(store_dir),
            world_configs(store_dir),
        )
        return
    if not scenario.puts_rule:
        world.rollout = in_use(world.config)
        return
    owed = skill_owed(world.root, world.config.context.own_dir)
    # The rows and configs are kept in memory, where the service keeps them
    # in the store's loop folder, beside the mark of the folder's writes.
    (world.store / "loop").mkdir(mode=0o700)
    world.owed, world.configs, world.rollout = owed, owed.configs, owed.rollout


def _with_check_file(store: Path, check: CheckFile) -> FakeCheck:
    # The ticker hashes the file at each claim, and the fake check answers
    # only a ref with that hash, as the script check runs only those bytes.
    data = f"#!/bin/sh\n# A made-up check: {check.name}.\nexit 0\n".encode()
    folder = store / CHECKS_FOLDER
    folder.mkdir(mode=0o700)
    (folder / f"{check.name}.sh").write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    held = HeldCheck(digest, dict(check.outcomes), dict(check.wakes))
    return FakeCheck({check.name: held})


def _working_in(config: Config, folder: RealFolder) -> Config:
    # The tools' folders are the real folder's, so the undoer and the
    # built-in tools work in the one folder the checker reads.
    tools = dataclasses.replace(
        config.tools,
        work_dir=str(folder.work),
        scratch_dir=str(folder.root / "work-scratch"),
    )
    return dataclasses.replace(config, tools=tools)


def undo_line(world: ServiceWorld) -> tuple[str, int] | None:
    """Give the session and run of the first undo line a reply showed you, if any."""
    named = (_UNDO_LINE.search(out.text) for out in world.shown)
    found = next((match for match in named if match is not None), None)
    return None if found is None else (found.group(1), int(found.group(2)))


def _to_undo(world: ServiceWorld) -> tuple[str, int] | None:
    # Once you have been shown a reply with an undo line, you want the run
    # it names undone, until an undo has ended.
    terminal = world.terminal
    if terminal is None or terminal.undo_ended:
        return None
    return undo_line(world)


def _taken(world: ServiceWorld, body: dict[str, Any], message_id: int) -> None:
    # Telegram has taken a message: you see it, and answer it if it asks.
    row = sending()
    if row is not None:
        world.shown.append(row)
    _answer(world, body, message_id)


def _answer(world: ServiceWorld, body: dict[str, Any], message_id: int) -> None:
    # You answer the first time the question shows, at once or, for a late
    # yes, after it has closed. A question shown again after a kill gets no
    # second answer.
    scenario = world.scenario
    if world.answered or ASKED_TEXT not in body["text"]:
        return
    at = world.now() + timedelta(seconds=scenario.answer_after_s)
    if scenario.typed_answer is not None:
        world.answered = True
        world.api.message(scenario.typed_answer, at)
        return
    if scenario.answer is None:
        return
    world.answered = True
    buttons = {
        button["text"].lower(): button["callback_data"]
        for row in body["reply_markup"]["inline_keyboard"]
        for button in row
    }
    if scenario.answer in buttons:
        press = partial(world.api.press, buttons[scenario.answer], message_id, at)
        if _nothing_owed(world):
            press()
        else:
            world.held_press = press
        return
    # A question that only its code may say yes to has no Yes button: you
    # type its code, made from the question's id that the No button carries.
    approval_id = buttons["no"].partition(":")[2]
    world.api.message(approval_code(approval_id), at)


def _nothing_owed(world: ServiceWorld) -> bool:
    # Whether you have done in the app all you do before you answer: the
    # mode tightened, and the chat named and moved.
    changer, placer = world.changer, world.placer
    return (changer is None or changer.read_only) and (placer is None or placer.done)


def _pressed(world: ServiceWorld) -> None:
    # You have done in the app what came first: you now press the answer
    # you held.
    press, world.held_press = world.held_press, None
    if press is not None:
        press()


def _asked(world: ServiceWorld, request: ModelRequest) -> None:
    # The model is asked: you may type your stop, or launchd may stop the
    # service, each once in a run, so a request asked again after a kill
    # does neither again.
    scenario = world.scenario
    if not world.stop_typed and scenario.stop_typed(request):
        world.stop_typed = True
        world.api.message("/stop", world.now())
    if not world.stopped and scenario.stopped(request):
        world.stopped = True
        signal.raise_signal(signal.SIGTERM)


def remove(world: ServiceWorld) -> None:
    """Delete the world's folders."""
    shutil.rmtree(world.root)
    if world.folder is not None:
        shutil.rmtree(world.folder.root)


def _crashed_thrice(store: Path, now: datetime) -> None:
    # Three starts in the ten minutes before the world's first, as a service
    # that crashed again and again leaves them, so the first is safe mode.
    for minutes in (8, 5, 2):
        counted = count_start(store, now - timedelta(minutes=minutes), PID)
        assert counted is False, counted


def played(scenario: ServiceScenario, kills: Sequence[Point] = ()) -> ServiceWorld:
    """Run processes until every update is done, killing at each point of `kills`."""
    world = new_world(scenario)
    try:
        for _ in range(MOST_PROCESSES):
            run_process(world, kills)
            if is_done(world) or world.spun is not None:
                break
    except BaseException:
        remove(world)
        raise
    return world


def run_process(world: ServiceWorld, kills: Sequence[Point] = ()) -> None:
    """Run one process of the service on the world, to its polite stop or its kill."""
    clock = JumpingClock()
    clock.seconds = world.clock.seconds + (RESTART_S if world.processes else 0)
    world.clock = clock
    world.processes += 1
    world.link, world.reads, world.racing = None, 0, False
    world.resumed_before = world.resumer is not None and world.resumer.done
    loop = asyncio.new_event_loop()
    loop.set_default_executor(_ThreadsInPlace())
    hook = FaultHook(
        world.passed, kills, die=frozen(loop), die_at_once=frozen_at_once(loop)
    )
    tracked = _Tracked()
    moving = _TimeMoves(hook, clock, world)
    counter = Counter(hook=moving, hook_at_once=hook.at_once)
    parts = _parts(world, clock, counter, tracked, lambda: not hook.dead)
    try:
        with _given_capabilities(world):
            ended = loop.run_until_complete(_process(world, clock, parts))
        # A resume ends safe mode by ending the service, which launchd
        # starts again.
        ends = (0, EXIT_LEFT_SAFE_MODE) if world.resumer else (0,)
        assert ended in ends, f"the service ended with exit code {ended}"
        world.exits.append(ended)
        end_what_is_left(loop)
    except (RuntimeError, Killed):
        # A kill stops the loop before the service's task ends, or ends that
        # task with `Killed` when it came at a call that does not wait, in
        # that task's last step.
        if not hook.dead:
            raise
        _close_sockets(loop)
        end_where_waiting(loop)
        tracked.close()
    finally:
        # Nothing a tool left running reaches the world once it has ended.
        tracked.gone()
        loop.close()
        if world.folder is not None:
            world.folder.release()
    check_unlocked(world.store)


@contextmanager
def _given_capabilities(world: ServiceWorld) -> Generator[None]:
    # The service lists a capability only once all it needs is built, and
    # builds no act that starts long work yet. So a scenario whose app
    # uses one has the service list it, and gives it a made-up act for
    # long work, for the length of the process.
    acts = dict(service.ACTS)
    if world.asker is not None:
        acts[TRY] = made_up_try(lambda: world.clock)
    added = _capabilities_used(world)
    if not added:
        yield
        return
    listed = service.listed_capabilities
    with (
        patch.object(service, "ACTS", acts),
        patch.object(service, "listed_capabilities", lambda: (*listed(), *added)),
    ):
        yield


def _capabilities_used(world: ServiceWorld) -> tuple[str, ...]:
    # The capabilities each scripted you in an app uses, beyond the chat's.
    used: tuple[tuple[object, tuple[str, ...]], ...] = (
        (world.asker, ("checks",)),
        (world.changer, ("modes",)),
        (world.promoter, ("improvement",)),
        (world.permission_setter, ("rules",)),
        (world.placer, ("reply_place", "manage_sessions")),
        (world.deleter, ("manage_sessions", "deleted")),
        (world.resumer, ("safe_mode_messages",)),
        (world.phone, ("phone",)),
        (world.signer, ("signed_confirmation",)),
        (world.rerunner, ("reruns", "rehearsal")),
        (world.jobs_app, ("jobs", "job_edit")),
    )
    return tuple(name for you, names in used if you is not None for name in names)


class _TimeMoves:
    # The fault hook, and a death of the process once the hook has run too
    # many times with no time passing. A service that does the same work
    # over and over at once never waits, so the clock never jumps, and the
    # run would never end. The death is kept for the checker, and no later
    # process starts.

    def __init__(
        self, hook: FaultHook, clock: JumpingClock, world: ServiceWorld
    ) -> None:
        self._hook, self._clock, self._world = hook, clock, world
        self._at, self._calls = -1.0, 0

    async def __call__(self, number: int, when: When, call: str) -> None:
        if self._clock.seconds != self._at:
            self._at, self._calls = self._clock.seconds, 0
        self._calls += 1
        if self._calls > MOST_CALLS_AT_ONE_TIME and not self._hook.dead:
            self._world.spun = (
                f"spun: {MOST_CALLS_AT_ONE_TIME} hooks, before and after port calls,"
                f" with no time passing, up to {call}"
            )
            self._hook.dead = True
        await _race(self._world, when, call)
        await self._hook(number, when, call)


async def _race(world: ServiceWorld, when: When, call: str) -> None:
    # Your late take back, sent from inside a lane's read of the inbox, at
    # the read the scenario names or the first after it the service is
    # ready for, so it lands between the lane's reads and its writes. The
    # take back's own reads do not count.
    you, at = world.resumer, world.scenario.takes_back_at
    if you is None or at is None or world.racing or you.raced:
        return
    if when != "after" or call != "inbox.pending" or not world.resumed_before:
        return
    world.reads += 1
    link = world.link
    if world.reads < at or link is None:
        return
    world.racing = True
    try:
        await take_back_late(link, you)
    finally:
        world.racing = False


def frozen(loop: asyncio.AbstractEventLoop) -> Callable[[], Coroutine[Any, Any, None]]:
    """Give the kill of a process on `loop`, for a call that waits.

    The loop stops after the steps already due in this turn of it, and
    each of those dies at its next port call or Telegram call, this one at
    once.
    """

    async def die() -> None:
        loop.stop()
        await loop.create_future()

    return die


def frozen_at_once(loop: asyncio.AbstractEventLoop) -> Callable[[], None]:
    """Give the kill at a call that does not wait: the loop stops, this task dies."""

    def die() -> None:
        loop.stop()
        raise Killed

    return die


async def _process(
    world: ServiceWorld, clock: JumpingClock, parts: ServiceParts
) -> int:
    watcher = asyncio.ensure_future(_stop_when_done(world, clock))
    try:
        ended = await run_service(world.config, parts)
    finally:
        watcher.cancel()
    if watcher.done() and not watcher.cancelled() and watcher.exception():
        raise AssertionError("the check of the world failed") from watcher.exception()
    return ended


async def _stop_when_done(world: ServiceWorld, clock: JumpingClock) -> None:
    # Stops the service politely, as launchd does, once all is done or the
    # deadline has passed. It first waits, so the service has its handler.
    # A check that fails still stops the service, so the failure ends the
    # process, where `_process` raises it, and not the service's own end.
    # A watcher cancelled at the process's end stops nothing: the service
    # has let go of the signal by then, and it would stop the tests.
    began = clock.monotonic()
    try:
        while True:
            await clock.sleep(LOOK_S)
            if is_done(world):
                world.quiet_at = utc_text(clock.now())
                break
            if clock.monotonic() - began >= DEADLINE_S:
                break
    except asyncio.CancelledError:
        raise
    except Exception:
        signal.raise_signal(signal.SIGTERM)
        raise
    signal.raise_signal(signal.SIGTERM)


def end_what_is_left(loop: asyncio.AbstractEventLoop) -> None:
    """End every task a process left after its polite stop, then its generators.

    The clock's own task may still wait, and your terminal's. The clock's
    ends once no one sleeps, so there may be none, and `gather` of nothing
    needs a loop already running.
    """
    left = asyncio.all_tasks(loop)
    for task in left:
        task.cancel()
    if left:
        loop.run_until_complete(asyncio.gather(*left, return_exceptions=True))
    loop.run_until_complete(loop.shutdown_asyncgens())


def end_where_waiting(loop: asyncio.AbstractEventLoop) -> None:
    """End each task of a killed process where it waits, as its death would."""
    # Each task of a killed process ends where it waits. `Killed` is thrown
    # in at each wait it reaches on its way out, so code in a `finally` or
    # an `__aexit__` runs only up to its first wait, and any port it calls
    # dies at the hook. The dead loop is made the running one meanwhile, so
    # a wait in that code is a wait on the dead loop, which `Killed` meets,
    # and a task it starts is ended too, before it takes a step. asyncio
    # has no public way to make a loop the running one but running it.
    loop.set_exception_handler(lambda loop, context: None)
    asyncio.events._set_running_loop(loop)  # pyright: ignore[reportPrivateUsage]
    try:
        ended: set[asyncio.Task[Any]] = set()
        while waiting := asyncio.all_tasks(loop) - ended:
            for task in waiting:
                ended.add(task)
                coroutine = task.get_coro()
                # Every task here is made from a coroutine.
                assert coroutine is not None
                if _of_asyncio(coroutine):
                    # A task whose coroutine is asyncio's own, such as the
                    # one that takes a new connection on the socket, may
                    # catch every exception, `Killed` too, so it is closed
                    # instead. None of them runs the service's code or the
                    # world's: every task those start is a coroutine of
                    # their own.
                    coroutine.close()
                    continue
                # In the task's own context, as each of its steps runs.
                task.get_context().run(_end, coroutine)
        # An async generator a task left at a `yield` is not on any task's
        # way out, and the loop would end it later by running it. asyncio
        # offers no way to end one without running the loop, so its own
        # record of them is read.
        for generator in list(vars(loop)["_asyncgens"]):
            _end(generator.athrow(Killed()))
    finally:
        asyncio.events._set_running_loop(None)  # pyright: ignore[reportPrivateUsage]


def _close_sockets(loop: asyncio.AbstractEventLoop) -> None:
    # The operating system closes a killed process's sockets: the
    # terminal's connections at both ends. asyncio closes a connection's
    # socket only in a later turn of its loop, which a dead loop never
    # has, so each one's last step is taken here, as that turn would take
    # it. asyncio offers no public way to its record of a loop's
    # connections, or to that step, so both are read from its own fields.
    # It comes before the tasks end: a task's end can drop the last hold on
    # a connection, whose writer would then warn that it was never closed.
    for transport in list(vars(loop)["_transports"].values()):
        if vars(transport)["_sock"] is not None:
            transport.abort()
            transport._call_connection_lost(None)


def _of_asyncio(coroutine: Any) -> bool:
    # Whether the coroutine is asyncio's own, not the service's or the world's.
    where = Path(coroutine.cr_code.co_filename)
    return where.parent == Path(asyncio.__file__).parent


def _end(work: Any) -> None:
    # Only `Killed` coming out is an end. Anything else, a return too, is
    # code that went on as if the process were alive.
    for _ in range(MOST_ENDS):
        try:
            work.throw(Killed())
        except Killed:
            return
    raise AssertionError(f"{work} did not end when its process was killed.")


class _ThreadsInPlace(ThreadPoolExecutor):
    # The loop's threads, which run each job at once, on the loop's own
    # thread. The built-in tools do their file work in a thread, and in a
    # real thread it would end at a moment the loop cannot fix, so the
    # tasks that run meanwhile, such as the trace projector's, would put
    # their writes in another order on each run, and a kill planned at the
    # n-th write would land on another write. Run in place, no time passes
    # on the clock while the job works, as on a real machine, where the
    # job takes too little time for any limit to pass. asyncio takes only a
    # thread pool as a loop's own, so it is one whose `submit` starts none.

    def submit[**P, T](
        self, fn: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs
    ) -> Future[T]:
        done: Future[T] = Future()
        try:
            done.set_result(fn(*args, **kwargs))
        except Exception as error:
            # The job's own error, which the awaiting task meets, as it
            # would from a thread.
            done.set_exception(error)
        return done


class _JobsAsked(JobProposals):
    # The tool that sets up a job, telling the world which call it carries
    # out, before it saves anything.

    def __init__(self, world: ServiceWorld, *parts: Any) -> None:
        super().__init__(world.store, *parts)
        self._world = world

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        self._world.job_asked = (name, canonical_json(as_the_model_gave(arguments)))
        return await super().apply(name, arguments, plan, confirmed)


class _Asked:
    # The model, telling the world of each request as its call starts and
    # before its wait, so a stop typed then, or a polite stop, comes while
    # the call is under way.

    def __init__(self, inner: ModelClient, world: ServiceWorld) -> None:
        self._inner, self._world = inner, world

    @property
    def profile(self) -> ModelProfile:
        return self._inner.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        self._world.requests.append(request)
        _asked(self._world, request)
        async with contextlib.aclosing(self._inner.stream(request)) as events:
            async for event in events:
                yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._inner.count_tokens(request)


@dataclass
class _Tracked:
    # The files a process opened that the operating system closes at a kill.
    connections: list[sqlite3.Connection] = field(
        default_factory=list[sqlite3.Connection]
    )
    tools: list[WorldTools] = field(default_factory=list[WorldTools])

    def close(self) -> None:
        for connection in self.connections:
            connection.close()

    def gone(self) -> None:
        for tools in self.tools:
            tools.gone()


def check_unlocked(store: Path) -> None:
    """Fail when the store is still locked, as no process holds it once it ended."""
    held = lock_store(store)
    assert held is not None, "the process left the store locked"
    os.close(held)


def _parts(
    world: ServiceWorld,
    clock: JumpingClock,
    counter: Counter,
    tracked: _Tracked,
    alive: Callable[[], bool],
) -> ServiceParts:
    config = world.config

    def open_stores(at: Path) -> ServiceStores | Failure:
        connection = open_database(at / "state.db", STORE_TIMEOUT_S)
        if isinstance(connection, Failure):
            return connection
        tracked.connections.append(connection)
        stores = stores_on(connection, at, config, clock, world.redaction)
        counted = dataclasses.replace(
            stores,
            log=CountedLog(stores.log, counter),
            inbox=CountedInbox(stores.inbox, counter),
            outbox=CountedOutbox(stores.outbox, counter),
            ledger=CountedLedger(stores.ledger, counter),
            blobs=CountedBlobs(stores.blobs, counter),
        )
        conversations = CountedConversations(SqliteConversations(connection), counter)
        seen = TicksSeen(
            SqliteJobLedger(connection),
            world.ticks,
            lambda: open_now(world.store),
            clock,
        )
        jobs = CountedJobs(seen, counter)
        saved_jobs = CountedJobStore(SqliteJobStore(connection), counter)
        acts = CountedActs(
            act_store_on(connection, config, clock, world.redaction), counter
        )
        flag = Wake()
        signals = SignalHub()
        told = dataclasses.replace(
            counted,
            log=NotifyingLog(counted.log, flag.wake),
            inbox=NotifyingInbox(counted.inbox, signals.inbox_changed),
        )
        operations = CountedOperations(
            operation_store_on(connection, config, world.redaction), counter
        )
        title_of = ChatReader(told.log, told.deleted).title
        return ServiceStores(
            told,
            conversations,
            jobs,
            saved_jobs,
            CountedFindingStore(SqliteFindingStore(connection), counter),
            acts,
            operations,
            artifact_stores_on(connection, config, clock, world.redaction),
            flag,
            signals,
            connection,
            ChatSearch(SqliteSessionSearch(connection), "run", title_of),
            ChatSearch(SqliteSessionSearch(connection), "kept_run", title_of),
            SqliteFolderStore(connection),
            OwnUse(told.log),
            artifact_parts(
                artifact_stores_on(connection, config, clock, world.redaction),
                NO_SHEETS,
                PageLayouts(HexIds()),
                FakeWorkbookReader(),
                FakeWordReader(),
                NO_EXCEL,
            ),
        )

    def telegram(
        secret: Secret, user_id: int, zone: Callable[[], ZoneInfo], blobs: BlobStore
    ) -> TelegramChannel:
        transport = world.api.transport(clock, alive)
        keep = partial(keep_image, FakeImagePreparer(), blobs)
        return CountedTelegram(secret, user_id, zone, clock, keep, transport, counter)

    def socket(at: Path, owner_link: NewConnection) -> OwnerSocketServer:
        world.link = owner_link
        path = at / SOCKET_FILE
        users = _users(world, clock, owner_link)
        if not users:
            return OwnerSocketServer(path, clock, os.getuid(), owner_link)
        return _YouAtTheSocket(path, clock, users, _failure_kept(world), owner_link)

    model = ModelByRequest(world.scenario.choose, clock, world.scenario.model_seconds)
    counted_model = CountedModel(_Asked(model, world), counter)
    made = WorldTools(world.made, clock)
    tracked.tools.append(made)
    lying = LyingTools(made, world.lie)
    base = lying if world.scenario.lies else made
    pages = world.scenario.pages
    tools = CountedTools(
        FetchedPages(base, pages, lambda url: _fetching(world, url)) if pages else base,
        counter,
    )

    check = None if world.check is None else CountedCheck(_WakeWatched(world), counter)

    def tooling(blobs: BlobStore) -> Tooling:
        executor = FakeExecutor(Path(config.tools.work_dir), lambda _: ENDED_WELL)
        counted = CountedExecutor(executor, counter)
        if world.folder is None:
            connectors = _connectors(world.scenario.mail, clock)
            return Tooling(tools, counted, check=check, connectors=connectors)
        # Its clock jumps past threads and commands alike, so nothing holds it.
        on_folder = CountedTools(
            world.folder.tools(blobs, _nobody_arrives, nullcontext), counter
        )
        folder = open_work_folder(config.tools.work_dir)
        undoer = BuiltinUndoer(folder, blobs)
        return Tooling(
            on_folder,
            counted,
            CountedUndoer(undoer, counter),
            check,
            close=folder.close,
        )

    play = world.scenario.in_share
    rollout = CountedRollout(world.rollout, counter)
    configs = CountedConfigs(world.configs, counter)
    return ServiceParts(
        models=lambda each: model_set(each, counted_model),
        tooling=lambda _, blobs: tooling(blobs),
        job_tools=lambda saved, zone, phone, accounts, skill, page, places: _JobsAsked(
            world, saved, zone, phone, accounts, skill, page, places, clock
        ),
        clock=clock,
        ids=world.ids,
        name_finder=FakeNameFinder(),
        open_stores=open_stores,
        held=HeldSecrets(held_keys(), Held(MadeUpToken()), Held(None)),
        secrets=keychain_with_key() if world.phone else FakeSecrets({}),
        redaction=world.redaction,
        telegram=telegram,
        socket=socket,
        ping=None,
        phoenix=(lambda _: NeverUp()) if world.scenario.viewer_down else None,
        sink=lambda _: CountedSink(world.sink, counter),
        cursor=CountedCursor(FileTraceCursor(world.store, CURSOR_TARGET), counter),
        code_revision=REVISION,
        pid=PID,
        coding=_coding(world, tools, check, counter),
        rollout=rollout,
        rollout_rule=read_rollout_rule(RULE_FILE),
        configs=configs,
        place=place_of(config),
        reader=no_reader,
        loop_waits=lambda: play is not None and play.waits,
        wiring=_wiring(world, clock, counter),
        signing=_signing(world, counter),
    )


def _connectors(mail: tuple[MadeUpMail, ...], clock: Clock) -> Connectors:
    # Your account of email, when mail comes into it in the scenario. Its runs
    # are offered no tool of it: what matters here is what starts them.
    if not mail:
        return Connectors()
    mailbox = InMemoryMailbox(clock)
    mailbox.mail["gmail"] = list(mail)
    sets = (GrantedSet("gmail", "Made-up mail.", (READ_MAIL,)),)
    return Connectors(sets, mailbox=mailbox, mail_accounts=frozenset({"gmail"}))


def _signing(world: ServiceWorld, counter: Counter) -> KeySources | None:
    # Your keys as the trial copy takes them: its anchor is a folder in the
    # store. Only a scenario where you set up a key has them, so no other
    # counts their reads.
    if world.signer is None:
        return None
    return KeySources(
        CountedAnchor(StoreKeyFolder(world.store), counter),
        CountedKeyFile(JsonKeyFile(world.store), counter),
        CountedProofs(FakeProofs(KEY), counter),
    )


# The wires of the chats, their runs, their undo, coding and the jobs a
# run again reads, which a client of any scenario may use. No settings
# file is written for them, as with none on the Mac.
_CHAT_WIRES = (
    wire_sessions,
    wire_session_shelf,
    wire_folders,
    wire_run_record,
    wire_attention_sessions,
    wire_quiet_lanes,
    wire_undo,
    wire_coding,
    wire_jobs,
)


def _wiring(world: ServiceWorld, clock: Clock, counter: Counter) -> LinkWiring:
    # The chat's own wires, as `main` wires them, and the real wires of
    # the capabilities an app of the scenario uses beyond those, on the
    # process's own stores. Your draft and the version in use have parts
    # of their own, which only a scenario that puts a rule wires, on its
    # own settings file. The phone and the
    # secrets are wired together, as changing the phone uses both. The
    # improvement calls are given the parts `app/main.py` builds for them.
    # Changing your jobs in the app wires the checks too, with the bench's
    # book the checks read.
    owed = world.owed
    version = (
        made_up_version(world.store / "made-up-version")
        if owed is None
        else wire_version
    )
    promoter = world.promoter
    wires = (
        *_CHAT_WIRES,
        version,
        *(() if world.placer is None else (wire_reply_place,)),
        *(() if world.deleter is None else (wire_manage_sessions, wire_deleted)),
        *(() if world.resumer is None else (wire_safe_mode_messages,)),
        *(() if promoter is None else (wire_improvement,)),
        *(() if world.phone is None else (wire_phone, wire_secrets)),
        *(() if world.signer is None else (wire_signed_confirmation,)),
        *(() if world.rerunner is None else (wire_reruns, wire_job_rehearsing)),
        *(() if world.jobs_app is None else (wire_checks,)),
    )
    settings = world.store / "made-up-settings.toml" if owed is None else owed.settings
    built = OwnParts(
        [
            *(() if promoter is None else (_loop(world, clock, counter),)),
            *(() if world.phone is None else (no_checks(),)),
            # The audit's book, which saving a job's draft reads checks from.
            *(() if world.jobs_app is None else (BenchBook(FileLedger(world.book)),)),
        ]
    )
    return LinkWiring(settings, wires, built)


def _loop(world: ServiceWorld, clock: Clock, counter: Counter) -> LoopBuilt:
    # The improvement calls on the store's own ledger and configs, as
    # `app/main.py` builds them, counting each row a move appends.
    def read() -> LoopRead:
        return LoopRead(
            rollout=CountedRollout(world.rollout, counter),
            configs=CountedConfigs(world.configs, counter),
            ledger=None,
            rule_file=RULE_FILE,
            settings_file=SETTINGS,
            clock=clock,
        )

    store_dir = world.config.store.dir
    own_dir = Path(world.config.context.own_dir)
    folder = OwnFolder(own_dir, writes_done_file(store_dir))
    return LoopBuilt(read, folder, world.ids, no_try)


# How long, on the clock, a message from the phone sent just before a delete
# may take to be saved before the world says it never was.
_TAKEN_WITHIN_S = 60
# How long you wait for a job's first tool call before you delete the chat all the
# same. The job is due five minutes after the world's start.
_JOB_WITHIN_S = 900
# Not each second, since each look reads the whole store.
_LOOK_AT_JOB_S = 15


async def _before_delete(world: ServiceWorld) -> None:
    await _said_before_delete(world)
    if world.scenario.deletes_beside_a_job:
        await _until_a_job_worked(world)


async def _until_a_job_worked(world: ServiceWorld) -> None:
    # Waits until the job's first tool call is saved. After a kill its run may be
    # over by now, or never come, as the service was down at its time. You delete
    # the chat all the same then.
    for _ in range(0, _JOB_WITHIN_S, _LOOK_AT_JOB_S):
        saved = world.saved()
        sessions = [row.session_id for row in saved.occurrences if row.session_id]
        logs = [saved.events.get(session_id, ()) for session_id in sessions]
        if any(event.type == TOOL_RESULT for log in logs for event in log):
            return
        await world.clock.sleep(_LOOK_AT_JOB_S)


async def _said_before_delete(world: ServiceWorld) -> None:
    # The app deletes the chat as it last saw it, so the message you send
    # from the phone just before the first delete makes the service refuse it.
    text = world.scenario.said_before_delete
    if text is None or world.said_before_delete:
        return
    world.said_before_delete = True
    world.api.message(text, world.now())
    await _until_taken(world, text)


def _kept_before_empty(world: ServiceWorld) -> None:
    # Nothing can bring your chat back once it is emptied, so the store is
    # read just before.
    world.before_empty = None
    world.before_empty = world.kept()


async def _until_taken(world: ServiceWorld, text: str) -> None:
    # Waits on the clock until the store holds your message, so the service
    # does the work of other tasks meanwhile, as a real phone's message
    # would arrive while you press Delete.
    for _ in range(_TAKEN_WITHIN_S):
        if any(row.inbound.text == text for row in world.saved().inbox):
            return
        await world.clock.sleep(1)
    assert world.deleter is not None
    world.deleter.wrong.append(f"{text!r} was not saved before the delete")


# What every tests run in a copy gives.
TESTS_PASS = TestReport("exited", 0, "1 passed in 0.10s", None, 100)


def _coding(
    world: ServiceWorld, tools: CountedTools, check: Check | None, counter: Counter
) -> CodingBuild | NoCoding:
    # The coding parts over the world's copies, with the process's tools
    # working in each copy and every tests run passing.
    copies, code = world.copies, world.config.code
    if copies is None or code is None:
        return NoCoding(NO_CODE_SETTINGS)
    runner = CountedTestRunner(InMemoryTestRunner(lambda _: TESTS_PASS), counter)

    def tooling(
        config: Config, blobs: BlobStore, handle: WorkspaceHandle
    ) -> CopyTooling:
        del config, blobs
        executor = FakeExecutor(Path(handle.folder), lambda _: ENDED_WELL)
        built = Tooling(tools, CountedExecutor(executor, counter), check=check)
        return CopyTooling(built, lambda: None, lambda: False)

    return CodingBuild(
        workspace=CountedWorkspace(copies, counter),
        rules={"shop": CODE_RULES},
        tooling=tooling,
        git_problem=_git_will_do,
        clear_test_runs=_no_runs_left,
        review=ReviewStartParts(InMemoryRepoRemote(REPOS, {}), runner, {}),
        default_branches={"shop": "main"},
        tests=runner,
        host=InMemoryRepoHost(()),
    )


async def _git_will_do() -> str | None:
    return None


async def _no_runs_left() -> tuple[str, ...]:
    return ()


async def _nobody_arrives(where: str) -> None:
    del where


type _Use = Callable[[], Coroutine[Any, Any, None]]


def _users(
    world: ServiceWorld, clock: Clock, owner_link: NewConnection
) -> tuple[_Use, ...]:
    # You at the terminal, when the scenario has you undo a run, then you
    # in each app at the owner link.
    you = world.terminal
    at_terminal: tuple[_Use, ...] = (
        () if you is None else (partial(undo_at_terminal, owner_link, clock, you),)
    )
    apps = tuple(partial(use_link, owner_link, app) for app in world.apps)
    asker = world.asker
    asking: tuple[_Use, ...] = (
        () if asker is None else (partial(ask_for_work, owner_link, clock, asker),)
    )
    changer = world.changer
    changing: tuple[_Use, ...] = (
        ()
        if changer is None
        else (partial(change_modes, owner_link, changer, lambda: _pressed(world)),)
    )
    promoter = world.promoter
    promoting: tuple[_Use, ...] = (
        () if promoter is None else (partial(promote_in_the_app, owner_link, promoter),)
    )
    placer = world.placer
    placing: tuple[_Use, ...] = (
        ()
        if placer is None
        else (partial(change_place, owner_link, placer, lambda: _pressed(world)),)
    )
    deleter = world.deleter
    deleting: tuple[_Use, ...] = (
        () if deleter is None else (partial(delete_chat, owner_link, clock, deleter),)
    )
    resumer = world.resumer
    resuming: tuple[_Use, ...] = (
        () if resumer is None else (partial(resume, owner_link, clock, resumer),)
    )
    phone = world.phone
    phoning: tuple[_Use, ...] = (
        ()
        if phone is None
        else (
            partial(
                change_phone,
                owner_link,
                clock,
                phone,
                lambda: bool(world.shown),
                lambda code: _code_sent(world, code),
            ),
        )
    )
    permission_setter = world.permission_setter
    putting: tuple[_Use, ...] = (
        ()
        if permission_setter is None
        else (partial(set_permission, owner_link, permission_setter),)
    )
    signer = world.signer
    signing: tuple[_Use, ...] = (
        () if signer is None else (partial(sign_in_the_app, owner_link, signer),)
    )
    rerunner = world.rerunner
    rerunning: tuple[_Use, ...] = (
        ()
        if rerunner is None
        else (
            partial(ask_again, owner_link, clock, rerunner, lambda: _ended_run(world)),
        )
    )
    jobs_app = world.jobs_app
    jobs: tuple[_Use, ...] = (
        () if jobs_app is None else (partial(change_jobs, owner_link, jobs_app),)
    )
    return (
        *at_terminal,
        *apps,
        *asking,
        *changing,
        *placing,
        *deleting,
        *resuming,
        *putting,
        *promoting,
        *phoning,
        *signing,
        *rerunning,
        *jobs,
    )


def _ended_run(world: ServiceWorld) -> str | None:
    # Your chat's run, once it has ended, as the app sees it in the chat.
    ended = (e for e in world.saved().every_event() if e.type == "run_end")
    return next((e.run_id for e in ended if e.run_id is not None), None)


def _code_sent(world: ServiceWorld, code: str) -> None:
    # The new phone sends the code to the bot from its own private chat.
    world.api.message(code, world.now(), sender=NEW_PHONE_ID)


class _YouAtTheSocket(OwnerSocketServer):
    # The service's socket, where you start to use the terminal and the
    # apps once it takes connections, so you never reach a socket a killed
    # process left.

    def __init__(
        self,
        path: Path,
        clock: Clock,
        users: tuple[_Use, ...],
        ended: Callable[[asyncio.Task[None]], None],
        owner_link: NewConnection,
    ) -> None:
        super().__init__(path, clock, os.getuid(), owner_link)
        self._users, self._ended = users, ended
        # Kept, since the loop holds only a weak reference to a task.
        self._using: list[asyncio.Task[None]] = []

    async def open(self) -> Failure | None:
        opened = await super().open()
        if opened is None:
            for use in self._users:
                task = asyncio.ensure_future(use())
                task.add_done_callback(self._ended)
                self._using.append(task)
        return opened


def _failure_kept(world: ServiceWorld) -> Callable[[asyncio.Task[None]], None]:
    # Nothing awaits the terminal's task or an app's, so a failure in one,
    # such as a hello the service refused, is kept for the checker: asyncio
    # would only log it. A kill ends the task with no end of its own.
    def kept(task: asyncio.Task[None]) -> None:
        if not task.cancelled() and task.exception() is not None:
            world.terminal_wrong.append(f"a client failed: {task.exception()!r}")

    return kept


def open_now(store: Path) -> frozenset[str]:
    """Give the jobs with a run open by the store in `store` now."""
    return open_jobs(read_unsettled(store))


class TicksSeen:
    """The job ledger, keeping each tick that returned. Satisfies JobLedger.

    Each tick kept holds the horizons and rows it saved, the wall clock at
    its call, and the jobs open by the store before it and at it, which
    `open_now` gives.
    """

    def __init__(
        self,
        inner: JobLedger,
        ticks: list[SeenTick],
        open_now: Callable[[], frozenset[str]],
        clock: Clock,
    ) -> None:
        """Pass each call to `inner`, and keep each tick that returned on `ticks`."""
        self._inner, self._ticks, self._open_now = inner, ticks, open_now
        self._clock = clock
        # The jobs open when the ticker last read the unsettled rows, which
        # it does just before it plans a tick.
        self._open_at_read: frozenset[str] = frozenset()

    async def horizons(self) -> Mapping[str, str] | Failure:
        return await self._inner.horizons()

    async def newest_due(self) -> Mapping[str, str] | Failure:
        return await self._inner.newest_due()

    async def record_tick(
        self,
        rows: Sequence[OccurrenceRow],
        horizons: Mapping[str, str],
        removed: Sequence[str],
        marks: Sequence[SavedMailMark] = (),
    ) -> None | Failure:
        wall = utc_text(self._clock.now())
        # Only a tick's rows are judged by what was open, so a tick with none
        # reads nothing: most ticks of a long run write no row.
        open_at_write = self._open_now() if rows else frozenset[str]()
        recorded = await self._inner.record_tick(rows, horizons, removed, marks)
        if recorded is None:
            self._ticks.append(
                SeenTick(
                    dict(horizons), wall, tuple(rows), self._open_at_read, open_at_write
                )
            )
        return recorded

    async def mail_marks(self) -> Mapping[tuple[str, str], MailMark] | Failure:
        return await self._inner.mail_marks()

    async def unsettled(self) -> tuple[OccurrenceRow, ...] | Failure:
        unsettled = await self._inner.unsettled()
        # No unsettled row, no job open: nothing to read.
        self._open_at_read = self._open_now() if unsettled else frozenset[str]()
        return unsettled

    async def move(
        self, key: str, state: OccurrenceState, reason: str | None, at: str
    ) -> None | Failure:
        return await self._inner.move(key, state, reason, at)

    async def rows(self, since: str, limit: int) -> tuple[OccurrenceRow, ...] | Failure:
        return await self._inner.rows(since, limit)

    async def page(self, query: RowsQuery) -> tuple[OccurrenceRow, ...] | Failure:
        return await self._inner.page(query)

    async def count(self) -> int | Failure:
        return await self._inner.count()

    async def due_between(
        self, start: str, end: str
    ) -> tuple[OccurrenceRow, ...] | Failure:
        return await self._inner.due_between(start, end)

    async def ended_between(
        self, start: str, end: str
    ) -> tuple[OccurrenceRow, ...] | Failure:
        return await self._inner.ended_between(start, end)

    async def of_session(self, session_id: str) -> OccurrenceRow | None | Failure:
        return await self._inner.of_session(session_id)

    async def newest_ok(self, job_id: str) -> OccurrenceRow | None | Failure:
        return await self._inner.newest_ok(job_id)

    async def skips(self) -> tuple[JobSkip, ...] | Failure:
        return await self._inner.skips()


class _WakeWatched:
    # The world's check, noting a wake test run for a message whose answer
    # is already saved: the service promises it runs a message's test
    # again only after a kill before the answer was saved.

    def __init__(self, world: ServiceWorld) -> None:
        assert world.check is not None
        self._world, self._check = world, world.check

    async def run(self, ref: CheckRef, result: JobResult) -> CheckVerdict:
        return await self._check.run(ref, result)

    async def wake(self, ref: CheckRef, job_id: str, due_at: str) -> WakeAnswer:
        again = (
            f"the wake test of {job_id} due at {due_at} ran again after its"
            " answer was saved"
        )
        if again not in self._world.wake_wrong and _wake_saved(
            self._world.saved(), job_id, due_at
        ):
            self._world.wake_wrong.append(again)
        return await self._check.wake(ref, job_id, due_at)


def _fetching(world: ServiceWorld, url: str) -> None:
    # Pages are fetched only for a job's message whose wake test has no
    # answer saved yet, so a fetch with none is a test run again.
    world.fetched.append(url)
    saved = world.saved()
    answered = {
        str(e.payload.get("row_event"))
        for e in saved.every_event()
        if e.type == WAKE_CHECKED
    }
    untested = [
        row
        for row in saved.inbox
        if row.inbound.channel == JOBS_CHANNEL
        and inbound_event_id(JOBS_CHANNEL, row.inbound.native_id) not in answered
    ]
    again = f"{url} was fetched with every job's wake test answered"
    if not untested and again not in world.wake_wrong:
        world.wake_wrong.append(again)


def _wake_saved(saved: Saved, job_id: str, due_at: str) -> bool:
    # A job's message is named by its job's id and when it was due, and
    # its wake test's answer names the message's event id.
    messages = {
        inbound_event_id(row.inbound.channel, row.inbound.native_id)
        for row in saved.inbox
        if row.inbound.channel == JOBS_CHANNEL
        and row.inbound.sent_at == due_at
        and row.inbound.native_id.partition("@")[0] == job_id
    }
    return any(
        event.type == WAKE_CHECKED and event.payload.get("row_event") in messages
        for event in saved.every_event()
    )
