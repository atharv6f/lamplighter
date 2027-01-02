"""Entry point: builds the adapters and runs a command."""

import argparse
import asyncio
import atexit
import contextlib
import dataclasses
import functools
import getpass
import io
import logging
import os
import random
import re
import shutil
import signal
import sqlite3
import sys
import tempfile
import time
from collections.abc import (
    AsyncGenerator,
    Awaitable,
    Callable,
    Generator,
    Iterable,
    Mapping,
    Sequence,
    Set,
)
from datetime import date
from pathlib import Path
from secrets import randbelow
from typing import Literal, NoReturn, TextIO, cast
from zoneinfo import ZoneInfo

import httpx

from lamplighter.adapters import (
    HELPER,
    AdminKeyFolder,
    AppDiagramLayout,
    AppleNameFinder,
    AppleReminders,
    ChatSearch,
    EcdsaProofs,
    FakeBroker,
    FakeReminders,
    FileBlobStore,
    FileConfigStore,
    FileLedger,
    FileRolloutLedger,
    FileTraceCursor,
    JobProposals,
    JsonKeyFile,
    KeychainSecrets,
    NotifyingInbox,
    NotifyingLog,
    ReminderTool,
    ScriptedModel,
    ScriptedReply,
    SearchInTurn,
    SkillLinks,
    StoreKeyFolder,
    SystemClock,
    SystemIds,
    TerminalChannel,
    WordDocuments,
    XlsxWorkbooks,
    local_address,
)
from lamplighter.adapters.account_person import (
    calendar_person,
    gmail_person,
    notion_person,
    slack_person,
)
from lamplighter.adapters.anthropic import ADAPTER as ANTHROPIC
from lamplighter.adapters.anthropic import AnthropicKeyCheck, AnthropicModel
from lamplighter.adapters.broker import OAuthBroker, ServerSignIn, SignInParts
from lamplighter.adapters.browser import (
    BrowserSettings,
    BrowserTools,
    DockerRunner,
    Fixture,
    Leftovers,
    Live,
    ReaderPlace,
    Swept,
    browser_opener,
    site_hosts,
    sweep_browsers,
)
from lamplighter.adapters.builtin_tools import (
    HIDDEN_NAMES,
    PDF_PROGRAM,
    BuiltinTools,
    BuiltinUndoer,
    FolderCopies,
    ImageUse,
    WebAccess,
    WorkFolder,
    builtin_entries,
    closed_web,
    command_env,
    open_work_folder,
    system_web,
)
from lamplighter.adapters.chatgpt import (
    ChatGptPlan,
    PlanModel,
    PlanParts,
    PlanSignInParts,
    tokens_in,
)
from lamplighter.adapters.coding_tools import CodingTools, Pushing, PushPlace
from lamplighter.adapters.container import AsRoot, ContainerExecutor
from lamplighter.adapters.docx_reader import CHILD as WORD_CHILD
from lamplighter.adapters.docx_reader import DocxReader
from lamplighter.adapters.extra_tools import ExtraTools
from lamplighter.adapters.git_remote import GitRemote, script_helper
from lamplighter.adapters.git_workspace import GitWorkspace, git_problem
from lamplighter.adapters.github_account import TokenOwner, github_token_owner
from lamplighter.adapters.github_repos import GitHubRepos
from lamplighter.adapters.gmail_mailbox import GmailMailbox
from lamplighter.adapters.google_drive import GoogleDrive
from lamplighter.adapters.google_files import DriveTools
from lamplighter.adapters.google_tools import (
    CalendarTools,
    GmailTools,
)
from lamplighter.adapters.harbor_jobs import HarborJobs, HarborPaths
from lamplighter.adapters.heartbeat_ping import PING_NAME, HeartbeatPing, has_ping_form
from lamplighter.adapters.in_memory import InMemoryBlobStore, InMemoryEventLog
from lamplighter.adapters.ironcalc_calculator import CHILD as SHEET_CHILD
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.mcp import (
    Launcher,
    McpCompensator,
    McpPlaceNames,
    McpToolProvider,
    ServerLink,
    WallPrefix,
)
from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.adapters.mcp_stdio import StdioTransport
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.adapters.mlx_screen import MlxScreen, ScreenServerSpec
from lamplighter.adapters.model_files import (
    LM_STUDIO_FOLDERS,
    MODEL_FOLDERS,
    model_files,
    projector_of,
)
from lamplighter.adapters.model_servers import (
    INSTALLED,
    LocalServers,
    linked_models,
    listener_on,
    works_here,
)
from lamplighter.adapters.ollama import OllamaModel
from lamplighter.adapters.openai_chat import (
    GOOGLE,
    GOOGLE_ADDRESS,
    ChatAccount,
    FileModel,
    HostedChatModel,
    LmStudioModel,
    OpenAIChatModel,
    chat_provider,
    held_from,
    port_listener,
    port_owner,
)
from lamplighter.adapters.openpyxl_workbooks import CHILD as WORKBOOK_CHILD
from lamplighter.adapters.openpyxl_workbooks import OpenpyxlReader
from lamplighter.adapters.owner_socket_server import SOCKET_FILE, OwnerSocketServer
from lamplighter.adapters.page_form import AppPageTrial, PageForm
from lamplighter.adapters.pdfium_reader import CHILD as PDF_CHILD
from lamplighter.adapters.pdfium_reader import PdfiumReader
from lamplighter.adapters.phoenix import PhoenixHealth, PhoenixSink, PhoenixViewer
from lamplighter.adapters.pillow_images import CHILD, PillowImagePreparer
from lamplighter.adapters.powerpoint import PowerPointFile
from lamplighter.adapters.redacting import (
    RedactingActStore,
    RedactingArtifactComments,
    RedactingArtifactStore,
    RedactingBlobStore,
    RedactingEffectLedger,
    RedactingEventLog,
    RedactingInbox,
    RedactingMemoryStore,
    RedactingOperationStore,
    RedactingTraceSink,
    Redaction,
    ScrubbingFormatter,
    scrubbing_excepthook,
)
from lamplighter.adapters.repo_listing import RepoListing
from lamplighter.adapters.responses import (
    CHATGPT,
    OPENAI,
    OPENROUTER,
    ResponsesKeyCheck,
    ResponsesModel,
)
from lamplighter.adapters.script_check import CheckWall, ScriptCheck
from lamplighter.adapters.seatbelt import (
    SeatbeltExecutor,
    SeatbeltWallProcesses,
    opener_wall,
    server_wall,
)
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.adapters.slack_tools import SlackTools
from lamplighter.adapters.slides import AppSlidesLayout, SlidesForm
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteArtifactComments,
    SqliteArtifactLibrary,
    SqliteArtifactSends,
    SqliteArtifactStore,
    SqliteChangesMade,
    SqliteConversations,
    SqliteDeletedStore,
    SqliteDiskFolderStore,
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteFilesKeptHere,
    SqliteFindingStore,
    SqliteFolderStore,
    SqliteInbox,
    SqliteJobLedger,
    SqliteJobStore,
    SqliteOperationStore,
    SqliteOutbox,
    SqliteSessionSearch,
    export_session,
    hashes_in_copies,
    hashes_in_use,
    open_database,
    open_read_only,
    sessions_running,
    store_sizes,
)
from lamplighter.adapters.telegram import PairingBot, TelegramChannel
from lamplighter.adapters.test_runner import TestsWalls, WallTestRunner
from lamplighter.adapters.web_search import KeenableSearch, ParallelSearch
from lamplighter.adapters.whiteboards import WhiteboardForm
from lamplighter.app.account_models import HostedClients
from lamplighter.app.account_naming import AskWhose, NamingParts, name_accounts
from lamplighter.app.accounts import read_accounts
from lamplighter.app.active_config import active_config
from lamplighter.app.app_build import built_app
from lamplighter.app.app_models import (
    AppModelsParts,
    file_called,
    none_downloaded,
)
from lamplighter.app.artifact_stores import ArtifactStores
from lamplighter.app.audit import AuditParts, add_audit_parts, audit_report
from lamplighter.app.audit_label import LabelParts, label_runs
from lamplighter.app.bakeoff import BakeoffParts, rule_in
from lamplighter.app.bakeoff_command import add_bakeoff_parts, bakeoff_command
from lamplighter.app.bakeoff_measure import MeasureParts
from lamplighter.app.bench_commands import add_bench_parts, bench_command
from lamplighter.app.bench_connectors import BenchFakes, TrialLinks
from lamplighter.app.bench_parts import BenchParts, ServeScreen
from lamplighter.app.bench_screen import screen_fault, serve_side
from lamplighter.app.bench_settings import (
    ROLLOUT_RULE,
    BenchSettings,
    harbor_version,
    load_bench_settings,
    read_rollout_rule,
)
from lamplighter.app.bench_trial import (
    TrialParts,
    TrialRequest,
    TrialStore,
    run_trial,
)
from lamplighter.app.browser_cmd import (
    BrowserParts,
    browser_pull,
    browser_sign_in,
    browser_sign_out,
    browser_sites,
    browser_sweep,
)
from lamplighter.app.capture_set import Rebuild
from lamplighter.app.chat import (
    OFF_THIS_MAC,
    ChatParts,
    Connectors,
    Stores,
    Tooling,
    chat,
    run_spec,
)
from lamplighter.app.chat_delete import (
    A_HELPER,
    ChatToDelete,
    delete_change,
    helps_a_chat,
)
from lamplighter.app.chatgpt_command import (
    PlanCommandParts,
    plan_sign_in,
    plan_sign_out,
)
from lamplighter.app.check_parts import CHECKS_FOLDER, CheckParts
from lamplighter.app.checks import add_checks_parts, checks_command
from lamplighter.app.child_tools import OpenChild, OpenedChild
from lamplighter.app.clone_only import NEEDS_CLONE, needs_clone
from lamplighter.app.code_commands import (
    CodeParts,
    code_on_copy,
    discard_workspace,
    list_workspaces,
    show_diff,
    start_coding,
    start_review,
)
from lamplighter.app.code_copies import (
    code_workspace,
    copy_executor,
    copy_path,
    listed_workspace,
)
from lamplighter.app.code_place import CODE, VERSIONS_FOLDER
from lamplighter.app.code_settings import CodeSettings, rules_of_repo
from lamplighter.app.coding_parts import CodingBuild, CopyTooling
from lamplighter.app.config import (
    Config,
    Place,
    StoreSettings,
    load_config,
    read_place,
    servers_now,
    with_servers,
)
from lamplighter.app.config_commands import (
    ConfigParts,
    add_config_parts,
    config_command,
)
from lamplighter.app.config_record import (
    config_record,
    read_draft,
    refused_config,
    why_refused,
)
from lamplighter.app.connector_commands import (
    ConnectorParts,
    check_command,
    folder_servers,
    list_command,
    sign_in_command,
    sign_out_command,
)
from lamplighter.app.connector_file import MappingFile, server_names
from lamplighter.app.connector_limits import connector_limits
from lamplighter.app.connector_offers import FILES as CONNECTOR_FILES
from lamplighter.app.connector_offers import REACHES
from lamplighter.app.connector_review import LinkFor, ReviewParts, review_command
from lamplighter.app.connector_servers import ReadyServers, ready_servers
from lamplighter.app.connector_states import states_needing_you
from lamplighter.app.current_compensator import CurrentCompensator
from lamplighter.app.current_place_names import CurrentPlaceNames
from lamplighter.app.daily_sweep import DailySweep
from lamplighter.app.draft_in_use import VersionStores, settings_in_use_again
from lamplighter.app.erase import IN_A_CLONE, NOT_ASKED, Erasing, erase
from lamplighter.app.file_server import (
    FileServer,
    FileServerParts,
    ServedFile,
)
from lamplighter.app.file_sweep import FileSweep
from lamplighter.app.folder_handles import handle_on
from lamplighter.app.folder_writes import writes_done_file
from lamplighter.app.github_accounts import GitHubAccounts
from lamplighter.app.held_back import HeldBackNotices
from lamplighter.app.held_secrets import HeldSecrets
from lamplighter.app.jobs_commands import jobs_list
from lamplighter.app.joined_compensator import JoinedCompensator
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.json_line import failed, step_line, worked
from lamplighter.app.keep_awake import keep_awake, keep_awake_on_power
from lamplighter.app.keyed_clients import KeyedClients
from lamplighter.app.launch_agents import LaunchAgents
from lamplighter.app.launchd import (
    AGENT_NAMES,
    Ran,
    kickstart_line,
    run_program,
    unit,
)
from lamplighter.app.levels_said import LevelsSaid
from lamplighter.app.link import (
    LinkStores,
    LinkWiring,
    OwnParts,
    SignalHub,
    WireSources,
    wired,
)
from lamplighter.app.link.bench_book import BenchBook
from lamplighter.app.link.checks_parts import CheckRunning
from lamplighter.app.link.skill_adding import LinkReader
from lamplighter.app.link.versions_shown import versions_shown
from lamplighter.app.link.wire_artifact_files import WordSource
from lamplighter.app.link.wire_connectors import ConnectorSources
from lamplighter.app.link.wire_developer import TraceParts
from lamplighter.app.link.wire_files import FileSource
from lamplighter.app.link.wire_images import ImageSource
from lamplighter.app.link.wire_improvement import LoopBuilt, LoopRead, OwnFolder
from lamplighter.app.link.wire_model_tests import FreeMemory
from lamplighter.app.link.wire_self_tests import SelfTestPlace
from lamplighter.app.link.wire_sheets import SheetSource
from lamplighter.app.link.wire_sites import SiteSecrets
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.link_status import ask_status, is_working
from lamplighter.app.llama_cpp import llama_server
from lamplighter.app.local_models import not_fetched
from lamplighter.app.loop_commands import add_loop_parts, loop_command
from lamplighter.app.loop_parts import LoopParts
from lamplighter.app.loop_report import LoopReportParts, loop_not_read, loop_section
from lamplighter.app.loop_settings import read_loop_settings, wait_is_on
from lamplighter.app.memory_command import add_memory_parts, run_memory
from lamplighter.app.memory_parts import MemoryParts
from lamplighter.app.memory_probe import ProbeParts, ProbeRequest, run_probes
from lamplighter.app.memory_watch import (
    free_memory_percent,
    pressure_level,
    server_footprint,
)
from lamplighter.app.model_compare import CompareParts
from lamplighter.app.model_downloads import (
    DownloadParts,
    ModelDownloads,
    ModelHub,
)
from lamplighter.app.model_file_add import FileAddParts, add_model_file
from lamplighter.app.model_keys import (
    KeyChecks,
    ModelKeys,
    held_keys,
    provider_needed,
    providers_of,
)
from lamplighter.app.model_set import ModelSet
from lamplighter.app.model_settings import (
    KNOWN_CALL_MARKERS,
    MODELS_FOLDER,
    PROVIDERS,
    LocalServer,
    YourServer,
)
from lamplighter.app.model_test_run import ModelTestParts
from lamplighter.app.models_command import entry_field, list_models
from lamplighter.app.new_version import (
    Versions,
    VersionStart,
    begin_start_locked,
    is_kept,
    keep_version,
)
from lamplighter.app.offer_marks import offer_book
from lamplighter.app.offers import (
    OfferParts,
    known_jobs,
    mark_offers,
    model_on_this_mac,
)
from lamplighter.app.only_tools import OnlyTools
from lamplighter.app.open_url import open_in_browser
from lamplighter.app.opened_folders import ToolsOn
from lamplighter.app.other_version import other_version
from lamplighter.app.owner import Owner, read_owner, today_for_you, told_zone
from lamplighter.app.probe_set import load_probe_set
from lamplighter.app.prompt_stop import stops_at_ctrl_c
from lamplighter.app.protected import env_notice
from lamplighter.app.protection_drill import DrillPlayer, Turn
from lamplighter.app.reader import (
    STORE_IN_USE,
    STORE_IN_USE_TEXT,
    STORE_UNREADABLE,
    ReaderFacts,
    input_closed,
    reader_link,
    serve_reader,
    service_holds,
)
from lamplighter.app.readers import ChatReader
from lamplighter.app.reminder_undo import ReminderUndo
from lamplighter.app.repo_map import RepoMap
from lamplighter.app.report import audit_line, audit_not_checked, day_lines
from lamplighter.app.run_offers import any_sees, offers_of
from lamplighter.app.screen_adapters import KeptAdapter, kept_adapters
from lamplighter.app.screen_agents import ScreenAgents
from lamplighter.app.screen_commands import (
    ScreenParts,
    add_screen_parts,
    screen_command,
)
from lamplighter.app.screen_dataset_job import DatasetParts
from lamplighter.app.screen_env import run_uv
from lamplighter.app.screen_fit import FitParts
from lamplighter.app.screen_fit_run import RunParts
from lamplighter.app.screen_forget import ForgetParts
from lamplighter.app.screen_inputs import InputSources
from lamplighter.app.screen_mark import MarkParts
from lamplighter.app.screen_python import run_python
from lamplighter.app.screen_survey import SurveyParts
from lamplighter.app.screen_sweep import SweptStore, sweep_datasets
from lamplighter.app.screen_test import ScreenTestParts
from lamplighter.app.secret_change import (
    OLD_GIT_TOKEN,
    PUT_NAMES,
    SECRET_NAMES,
    change_secret,
)
from lamplighter.app.secrets import (
    ENV_KEY,
    KEY_IN_SHELL,
    KEY_NAME,
    check_key,
    hit_line,
    key_refusal,
    scan_store,
)
from lamplighter.app.served_screens import Screens, served_screens
from lamplighter.app.service import (
    EXIT_STORE,
    ServiceParts,
    ServiceStores,
    serve,
)
from lamplighter.app.service_commands import (
    BOOTOUT_S,
    Mac,
    install,
    install_trial,
    local_model,
    refused,
    restart,
    resume,
    start,
    status,
    status_fields,
    stop,
    uninstall,
)
from lamplighter.app.service_log import log_folder, log_shown, log_to_file
from lamplighter.app.service_update import update
from lamplighter.app.setup_write import SetupParts, write_setup
from lamplighter.app.shared_work_folder import SharedWorkFolder
from lamplighter.app.shut_ports import listening_now, shut_ports
from lamplighter.app.sign_in_window import Window
from lamplighter.app.signing_keys import KeySources
from lamplighter.app.single_instance import lock_store
from lamplighter.app.slides_files import SlidesFiles
from lamplighter.app.stored_configs import configs_folder
from lamplighter.app.telegram_pair import TOKEN_NAME, PairParts, pair
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.app.trace_address import (
    viewer_port,
    your_trace_port,
    your_trace_url,
)
from lamplighter.app.trace_viewer import start_viewer
from lamplighter.app.traces import export_spans, reset_cursor
from lamplighter.app.training_server import Served, ServerStart
from lamplighter.app.trial_secrets import TrialSecrets, keychain_service
from lamplighter.app.tried_server import TriedServer, start_tried
from lamplighter.app.undo import UndoParts, add_undo_parts, undo_command
from lamplighter.app.updated_clone import clone_start
from lamplighter.app.weights_fetch import FetchParts, fetch, plan
from lamplighter.app.weights_hash import weights_hash
from lamplighter.bench import IMAGE_PYTHON, TESTS_RUNS, TESTS_USER, TrialRecord
from lamplighter.core import (
    NO_CODE_SETTINGS,
    RUN_PORTS,
    SCREEN_HOME,
    SPAN_LAYOUT,
    UPCASTERS,
    Around,
    ArtifactParts,
    Held,
    NoCoding,
    ReviewStartParts,
    ScreenSettings,
    Thing,
    TraceProjector,
    Wake,
    asking_run_spec,
    described,
    front_texts,
    granted_sets,
    helpers_of,
    review_tools,
    run_tools,
    secret_shape,
    texts_for_any_model,
    with_asking,
    with_asking_rule,
)
from lamplighter.core.following_numbers import FollowingNumbers
from lamplighter.core.kept_file import FileReaders, keep_page
from lamplighter.core.kept_image import keep_image, keep_image_part
from lamplighter.core.link.use_tally import OwnUse
from lamplighter.core.page_breaks import PageBreaks
from lamplighter.core.page_layouts import PageLayouts
from lamplighter.core.sheet_excel import ExcelMaker
from lamplighter.ports import (
    REMINDERS_SERVER,
    ActStore,
    Anchor,
    ArtifactForm,
    BlobStore,
    Check,
    ChildStart,
    Clock,
    Compensator,
    ConfirmRule,
    ConnectorServer,
    CopyWall,
    Event,
    EventLog,
    Executor,
    Failure,
    HttpServer,
    IdSource,
    ImagePart,
    KeepImage,
    ModelClient,
    ModelProfile,
    OAuthSignIn,
    OperationStore,
    PlaceNames,
    Reminders,
    Screen,
    Secret,
    SecretStore,
    ServerTransport,
    SignedInAs,
    SignIn,
    StdioServer,
    TestRules,
    TestRunner,
    ToolCallPart,
    ToolEntry,
    ToolProvider,
    ToolSpec,
    TraceCursor,
    TraceSink,
    Undoer,
    WordReader,
    WorkbookReader,
    WorkspaceHandle,
    canonical_json,
    config_record_id,
    is_account_id,
    is_missing,
    repos_in,
    thing_name,
    utc_text,
)
from lamplighter.ports.owner_link import NewConnection
from lamplighter.ports.owner_records import ROUTE_CHOICE_VALUES

BENCH = CODE.files / "bench"
# A local connector server's own folder, its HOME and TMPDIR: a cache,
# since nothing in it is kept for you.
SERVER_HOMES = Path.home() / "Library" / "Caches" / "Lamplighter" / "connectors"
# How long a write waits for another process that holds the store's lock.
STORE_TIMEOUT_S = 5.0
# How long an image you added waits in a message not sent yet, before the
# service's sweep takes it as left there.
_UNSENT_KEPT_S = 24 * 60 * 60
# Where each tests run's scratch folder is made: a short path, which every
# other wall closes to reads, as it closes all of `/Users`, and in which no
# other user may rename or remove what is yours.
TESTS_SCRATCHES = "/Users/Shared"
# The commands that read only where things are from your settings file.
_ON_THE_CONFIG_IN_USE = (
    "config",
    "setup",
    "chat",
    "code",
    "review",
    "loop",
    "offers",
)
# The commands that may read the Keychain.
_KEYED = (
    "secrets",
    "memory",
    "telegram",
    "service",
    "connectors",
    "browser",
    "chatgpt",
)
# What the cursor's name says for a store with a project for each folder. It
# is the one project there was before, so an update sends nothing again.
_PROJECT_IN_CURSOR = "lamplighter"
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_UNINSTALL = "stop the agents and remove them"
_ERASE = "delete all Lamplighter keeps on this Mac, before you remove the app"
_ERASE_SURE = "delete the chats, jobs, memory, settings, sign-ins and models"
_RESTART = "kill the service and start it again"
_UPDATE = "bring the service, and the app built on this Mac, to the newest code"
_JSON_HELP = "print one JSON line, for the app"
_PULL_NUMBER = re.compile(r"[1-9][0-9]*")
_ON_COPY_ALONE = (
    "lamplighter code --workspace takes nothing else: the workspace names"
    " its repository and its base."
)
_NOTHING_NAMED = (
    "lamplighter code needs a repository's name, list, diff, discard,"
    " or --workspace ID."
)
_log = logging.getLogger(__name__)


# The clients of a model on this Mac, each its own health check too.
type LocalClient = OpenAIChatModel | LmStudioModel | OllamaModel | FileModel


def build_models(config: Config, key: Secret | None, clock: Clock) -> ModelSet:
    """Build a client for each model entry of the settings, by its name, with `key`.

    `key` is one provider's, by its name. The set holds no model of any
    other provider, and with no key it holds no hosted model at all: a
    command that calls none of them needs none.
    """
    return models_with_keys(config, held_keys(key), clock)


def models_with_keys(config: Config, keys: ModelKeys, clock: Clock) -> ModelSet:
    """Build a client for each model entry, each reading its provider's held key.

    The set holds a provider's models only while `keys` holds one for it,
    so a key put there later is used by the next run (see `KeyedClients`).

    The hosted models share one HTTP client, which reads no proxy, no
    `.netrc` and no key-log setting from the environment. Each model on
    this Mac builds its own client, which reads no proxy either, and is
    also its health check. Each reads the images of its requests from the
    store's blobs.
    """
    http = httpx.AsyncClient(trust_env=False)
    blobs = _kept_blobs(config.store, clock)
    hosted: dict[str, ModelClient] = {}
    key_of: dict[str, Callable[[], Secret | None]] = {}
    local: dict[str, LocalClient] = {}
    for entry in config.models:
        if entry.local is not None:
            local[entry.name] = _own_server_model(
                entry.profile, entry.local, clock, blobs
            )
        elif entry.yours is not None:
            local[entry.name] = _your_server_model(
                entry.profile, entry.yours, clock, blobs
            )
        else:
            key = keys[entry.profile.adapter].get
            hosted[entry.name] = _hosted_model(entry.profile, keys, http, clock, blobs)
            key_of[entry.name] = key
    clients = KeyedClients({**local, **hosted}, key_of)
    screen = build_screen(config.screen, clock)

    async def close() -> None:
        await http.aclose()
        for client in local.values():
            await client.aclose()
        if screen is not None:
            await screen.aclose()

    return ModelSet(clients, dict(local), close, screen, screen)


def _kept_blobs(store: StoreSettings, clock: Clock) -> FileBlobStore:
    return FileBlobStore(Path(store.dir) / "blobs", clock, store.max_blob_bytes)


def _own_server_model(
    profile: ModelProfile, server: LocalServer, clock: Clock, blobs: BlobStore
) -> LocalClient:
    return OpenAIChatModel(
        profile,
        server.base_url,
        held_from(server.server_dir),
        clock,
        blobs,
        server_kind=server.kind,
        count=server.count,
        call_markers=server.call_markers,
    )


def _your_server_model(
    profile: ModelProfile, server: YourServer, clock: Clock, blobs: BlobStore
) -> LocalClient:
    linked = functools.partial(linked_models, Path.home())
    here = works_here(server.kind, profile.model, listener_on, linked)
    if server.kind == "llama_cpp":
        return OpenAIChatModel(
            profile,
            server.base_url,
            here,
            clock,
            blobs,
            server_kind="llama.cpp",
            count="llama_cpp",
            call_markers=KNOWN_CALL_MARKERS,
        )
    if server.kind == "lm_studio":
        return LmStudioModel(
            profile,
            server.base_url,
            here,
            clock,
            blobs,
            call_markers=KNOWN_CALL_MARKERS,
        )
    if server.kind == "lamplighter":
        return _file_model(profile, Path(server.file), clock, blobs)
    return OllamaModel(
        profile, server.base_url, here, clock, blobs, call_markers=KNOWN_CALL_MARKERS
    )


def _file_model(
    profile: ModelProfile, path: Path, clock: Clock, blobs: BlobStore
) -> FileModel:
    server = file_server()

    def file() -> ServedFile:
        # Looked up at each call: a model can be chosen while it is being
        # downloaded, before the file it sees images with is here. Settings
        # written before a model's images could be read say it sees none.
        projector = projector_of(path) if profile.images else None
        return ServedFile(path, profile.model, profile.window, projector)

    return FileModel(
        profile,
        lambda seconds: server.serving(file(), seconds),
        lambda: server.ready(file()),
        clock,
        blobs,
        call_markers=KNOWN_CALL_MARKERS,
    )


@functools.cache
def file_server() -> FileServer:
    """Give the one server of model files this process has.

    A service holds the clients of more than one config at a time, and two
    servers would each hold a model in memory.
    """
    models = Path(os.path.expanduser(MODELS_FOLDER))
    server = FileServer(
        FileServerParts(
            program=functools.partial(llama_server, _download_client, models),
            # Its path is short enough for a socket's, also on a Mac.
            folder=lambda: Path(tempfile.mkdtemp(prefix="lamplighter-")),
            log=models / "logs" / "model-file.log",
            home=Path.home(),
            clock=SystemClock(),
        )
    )
    # launchd ends the server with the service, and nothing else would end
    # one that a command in your terminal started.
    atexit.register(server.end)
    return server


def _hosted_model(
    profile: ModelProfile,
    keys: ModelKeys,
    http: httpx.AsyncClient,
    clock: Clock,
    blobs: BlobStore,
) -> ModelClient:
    name = profile.adapter
    key = keys[name].get
    for provider in (OPENAI, OPENROUTER):
        if name == provider.name:
            return ResponsesModel(provider, profile, key, http, clock, blobs)
    if name == CHATGPT.name:
        plan = keys.plan
        token = (lambda: None) if plan is None else plan.access
        inner = ResponsesModel(CHATGPT, profile, token, http, clock, blobs)
        return PlanModel(inner, plan)
    if name == ANTHROPIC:
        return AnthropicModel(profile, key, http, clock, blobs)
    if name == GOOGLE.name:
        return HostedChatModel(
            GOOGLE, lambda: GOOGLE_ADDRESS, profile, key, http, clock, blobs
        )
    # An account you may add, move or take out while the service runs, so
    # where it is is asked for at each call.
    account = keys.account(name)
    provider = chat_provider(name, name if account is None else account.label)
    return HostedChatModel(
        provider, lambda: keys.addresses.get(name), profile, key, http, clock, blobs
    )


def hosted_clients(clock: Clock, store: StoreSettings) -> HostedClients:
    """Build what makes the client of one hosted model, to try it with."""
    http = httpx.AsyncClient(trust_env=False)
    blobs = _kept_blobs(store, clock)
    return HostedClients(
        lambda profile, keys: _hosted_model(profile, keys, http, clock, blobs)
    )


def key_checks(plan: ChatGptPlan | None) -> KeyChecks:
    """Build what asks each model provider whether it takes a key.

    Your ChatGPT plan is asked with the sign-in that `plan` keeps good.
    """
    http = httpx.AsyncClient(trust_env=False)
    return KeyChecks(
        {
            **({} if plan is None else {CHATGPT.name: plan}),
            ANTHROPIC: AnthropicKeyCheck(http),
            OPENAI.name: ResponsesKeyCheck(OPENAI, http),
            GOOGLE.name: ChatAccount(GOOGLE.label, GOOGLE_ADDRESS, http),
            OPENROUTER.name: ResponsesKeyCheck(OPENROUTER, http),
        },
        lambda account: ChatAccount(account.label, account.address, http),
    )


def _download_client() -> httpx.AsyncClient:
    # Hugging Face and GitHub answer a file's address with a redirect to
    # their own download hosts. A read may wait long on a busy host, never
    # forever.
    return httpx.AsyncClient(
        follow_redirects=True, timeout=httpx.Timeout(60.0, connect=30.0)
    )


def _downloads_folder() -> Path:
    return Path(os.path.expanduser(MODELS_FOLDER)) / "downloads"


def _free_bytes(folder: Path) -> int:
    return shutil.disk_usage(folder).free


def _model_hub(instance: str) -> ModelHub | None:
    # The folder is one for all instances, and two that went on with one
    # download would write into the same file.
    if instance != "main":
        return None
    downloads = ModelDownloads(
        DownloadParts(
            http=_download_client,
            clock=SystemClock(),
            folder=_downloads_folder(),
            free_bytes=_free_bytes,
        )
    )
    return ModelHub(_download_client, downloads, physical_memory())


def _names_coming(hub: ModelHub | None) -> frozenset[str]:
    coming = () if hub is None else hub.downloads.coming()
    return frozenset(file_called(model.name) for model in coming)


def _app_models(hub: ModelHub | None, said: LevelsSaid) -> AppModelsParts:
    linked = functools.partial(linked_models, Path.home())
    own = Path(os.path.expanduser(MODELS_FOLDER))
    servers = LocalServers(own, INSTALLED, listener_on, linked)
    home = Path.home()
    return AppModelsParts(
        servers,
        files=functools.partial(model_files, home, MODEL_FOLDERS),
        of_lm_studio=tuple(home / folder for folder in LM_STUDIO_FOLDERS),
        memory_bytes=physical_memory(),
        coming=none_downloaded if hub is None else hub.downloads.coming,
        said=said,
    )


def build_screen(settings: ScreenSettings, clock: Clock) -> MlxScreen | None:
    """Build the screen of the settings, or None when it is off.

    A run finds its own adapter on whichever of the screen's run ports
    serves it, so the service's servers and the bench's both serve it.
    """
    if not settings.enabled:
        return None
    spec = ScreenServerSpec(
        screen_home=os.path.expanduser(SCREEN_HOME),
        server_dir=os.path.expanduser(settings.server_dir),
        weights_sha256=settings.weights_sha256,
        adapter_sha256=settings.adapter_sha256,
        yes_token_id=settings.yes_token_id,
        concurrency=settings.concurrency,
        ports=RUN_PORTS,
    )
    return MlxScreen(spec, port_owner, clock)


def trace_sink(config: Config, clock: Clock, redaction: Redaction) -> TraceSink:
    """Build the sink for the trace store the settings name, on your port.

    The port is read from your owner file now, once: a command's sink
    lives no longer than the command.
    """
    return trace_sinks(config, clock, redaction)(your_trace_url(config))


def trace_sinks(
    config: Config, clock: Clock, redaction: Redaction
) -> Callable[[str], TraceSink]:
    """Give what builds the sink for a trace store's address, all on one client.

    Spans hold the text of your chats, so each is scrubbed with `redaction`
    just before it is sent.

    The client takes no proxy from the environment, so spans for an
    address on this Mac can never be routed through another machine.
    """
    http = httpx.AsyncClient(trust_env=False, follow_redirects=False)
    project = config.traces.project
    return lambda address: RedactingTraceSink(
        PhoenixSink(address, project, http, clock), redaction
    )


def trace_cursor(config: Config) -> FileTraceCursor:
    """Build the cursor of the trace store, project and span layout in the settings.

    The target holds the address the loopback rule gives back, or none.
    The setting itself never goes in: one that fails the rule may hold any
    text. With no address, every command refuses the sink first, so that
    cursor is never read or written. Your trace port is not in it: a port
    you set moves the same viewer, with the same folder of spans, so the
    spans it holds are not sent again.
    """
    address = local_address(config.traces.phoenix_url) or ""
    project = config.traces.project or _PROJECT_IN_CURSOR
    target = canonical_json([address, project, SPAN_LAYOUT])
    return FileTraceCursor(Path(config.store.dir), target)


def main(argv: Sequence[str] | None = None, secrets: SecretStore | None = None) -> int:
    """Run the command on the command line, and give the exit code.

    The key is read from `secrets`, or from the Keychain when it is None.
    """
    args = _parser().parse_args(argv)
    if args.command is None:
        print("lamplighter: nothing to run yet")
        return 0
    if CODE.build is not None and needs_clone(args.command, vars(args).get("action")):
        print(NEEDS_CLONE, file=sys.stderr)
        return 1
    if args.command == "bench":
        # The settings file is the bench's to load: a plan refuses one that
        # does not load, with its own line. The key stays in the bench's
        # environment, because Harbor's own agents read it there.
        return _bench(args)
    # Taken out before anything is built, so nothing this process starts
    # can be given it.
    key_in_shell = os.environ.pop(ENV_KEY, None) is not None
    if args.command in _ON_THE_CONFIG_IN_USE:
        return _without_draft(args, secrets, key_in_shell)
    if args.command in _NO_KEY_NO_STORE:
        return _NO_KEY_NO_STORE[args.command](args)
    config = load_config(args.config)
    if args.command in _KEYED:
        return _keyed(args, config, secrets, key_in_shell)
    done = _without_store(args, config)
    if done is not None:
        return done
    return _with_store(args, config, secrets)


def _with_store(
    args: argparse.Namespace, config: Config, secrets: SecretStore | None
) -> int:
    state = Path(config.store.dir) / "state.db"
    # A store command never makes a store, so a mistyped path cannot leave
    # a new empty one behind.
    if not state.is_file():
        print(f"There is no store at {state}.", file=sys.stderr)
        return 1
    if args.command == "undo":
        store = KeychainSecrets() if secrets is None else secrets
        return undo_command(args, undo_parts(config, store, guarded()))
    connection = open_database(state, STORE_TIMEOUT_S)
    if isinstance(connection, Failure):
        return _failed(connection)
    try:
        return asyncio.run(_store_command(args, config, connection, secrets))
    finally:
        connection.close()


def _without_store(args: argparse.Namespace, config: Config) -> int | None:
    # The exit code of a command that opens no store, or None for one that does.
    if args.command != "traces":
        return None
    if args.action == "viewer":
        return _trace_viewer(config)
    # Refused before the cursor is touched, so none is ever kept for an
    # address off this Mac.
    if local_address(your_trace_url(config)) is None:
        print(OFF_THIS_MAC, file=sys.stderr)
        return 1
    if args.action == "reset":
        cursor = trace_cursor(config)
        return asyncio.run(reset_cursor(cursor, sys.stdout, sys.stderr))
    return None


def _trace_viewer(config: Config) -> NoReturn:
    # The viewer starts only once the settings file loads, as the service
    # does; launchd tries again until it does.
    port = viewer_port(config.traces.phoenix_url, your_trace_port(config))
    start_viewer(CODE.files / "scripts" / "phoenix" / "start.sh", port)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lamplighter")
    parser.add_argument(
        "--config",
        type=Path,
        default=CODE.settings_to_read(),
        help="settings file",
    )
    commands = parser.add_subparsers(dest="command")
    talk = commands.add_parser("chat", help="talk to one session in the terminal")
    talk.add_argument(
        "--session",
        help="carry on this session; with the service down, a new id starts it",
    )
    coding = commands.add_parser(
        "code", help="change a repository of yours, in a copy, through the service"
    )
    coding.add_argument(
        "repo",
        nargs="?",
        help=(
            "the repository's name in your settings; or list, to list the"
            " workspaces; or diff, to show one's newest change; or discard,"
            " to remove one"
        ),
    )
    coding.add_argument(
        "workspace", nargs="?", help="the workspace's id, for diff and discard"
    )
    coding.add_argument(
        "--base", help="a branch, or a full commit id on one of your branches"
    )
    coding.add_argument(
        "--workspace",
        dest="on_copy",
        metavar="ID",
        help="work on in this existing workspace, in place of a repository",
    )
    reviewing = commands.add_parser(
        "review", help="review a pull request of a repository of yours"
    )
    reviewing.add_argument("repo", help="the repository's name in your settings")
    reviewing.add_argument(
        "pull", type=_pull_number, help="the pull request's number, from 1"
    )
    reviewing.add_argument(
        "--base", help="the branch to review against, if not the default branch"
    )
    store = commands.add_parser("store", help="look after the saved state")
    actions = store.add_subparsers(dest="action", required=True)
    actions.add_parser("sessions", help="list every session")
    actions.add_parser("sizes", help="report how large the store is")
    export = actions.add_parser("export", help="copy one session into a new folder")
    export.add_argument("session")
    export.add_argument("folder", type=Path)
    delete = actions.add_parser(
        "delete", help="delete one session, kept for 30 days to bring back in the app"
    )
    delete.add_argument("session")
    traces = commands.add_parser("traces", help="send spans to the trace store")
    steps = traces.add_subparsers(dest="action", required=True)
    steps.add_parser("export", help="send every span not yet sent")
    steps.add_parser("reset", help="send every span again at the next export")
    steps.add_parser("viewer", help="start the trace viewer on the port in force")
    report = commands.add_parser("report", help="report one day from the log")
    report.add_argument("--day", type=_day, help="the day in UTC, as YYYY-MM-DD")
    keys = commands.add_parser("secrets", help="check the key, or scan the store")
    reads = keys.add_subparsers(dest="action", required=True)
    reads.add_parser("check", help="read the key from the Keychain")
    reads.add_parser(
        "scan", help="look for the secrets in the log, inbox, ledger, blobs"
    )
    putting = reads.add_parser(
        "put", help="save one secret from standard input, for the app"
    )
    known = f"one of {', '.join(PUT_NAMES)}, or a provider's name"
    putting.add_argument("name", help=known)
    placing = reads.add_parser(
        "put-at", help="save the key of the account at an address, for the app"
    )
    placing.add_argument("name", metavar="address", help="such as https://…/v1")
    removing = reads.add_parser("remove", help="delete one secret, for the app")
    removing.add_argument("name", help=known)
    add_memory_parts(
        commands.add_parser("memory", help="look at and look after what is kept")
    )
    telegram = commands.add_parser("telegram", help="pair the Telegram bot with you")
    bot_steps = telegram.add_subparsers(dest="action", required=True)
    pairing = bot_steps.add_parser("pair", help="tell the bot which account is yours")
    pairing.add_argument(
        "--zone", required=True, help="your time zone, such as Europe/Lisbon"
    )
    setup = commands.add_parser("setup", help="write the first settings, for the app")
    setup_steps = setup.add_subparsers(dest="action", required=True)
    first = setup_steps.add_parser(
        "write", help="which models work and your zone, before the first start"
    )
    first.add_argument("--route", required=True, choices=ROUTE_CHOICE_VALUES)
    first.add_argument(
        "--zone", required=True, help="your time zone, such as Europe/Lisbon"
    )
    jobs = commands.add_parser("jobs", help="the jobs that run on their own")
    job_steps = jobs.add_subparsers(dest="action", required=True)
    job_steps.add_parser("list", help="list your jobs and the last runs")
    reader = commands.add_parser(
        "reader", help="answer the app from the store while the service is down"
    )
    reader.add_argument(
        "--socket", type=Path, required=True, help="the socket to answer on"
    )
    erasing = commands.add_parser("erase", help=_ERASE)
    erasing.add_argument("--delete-everything", action="store_true", help=_ERASE_SURE)
    service = commands.add_parser("service", help="the service that runs all day")
    service.set_defaults(json=False)
    service_steps = service.add_subparsers(dest="action", required=True)
    service_steps.add_parser("run", help="run the service, as launchd does")
    setup = service_steps.add_parser("install", help="write the agents and start them")
    setup.add_argument("--model", help="also run this local model entry")
    setup.add_argument("--weights", type=Path, help="the local model's weights")
    stepped = [setup, service_steps.add_parser("uninstall", help=_UNINSTALL)]
    for verb in ("stop", "start"):
        each = service_steps.add_parser(verb, help=f"{verb} one agent, or all")
        each.add_argument("agent", nargs="?", choices=AGENT_NAMES)
        stepped.append(each)
    stepped.append(service_steps.add_parser("restart", help=_RESTART))
    stepped.append(service_steps.add_parser("status", help="show the service's status"))
    stepped.append(service_steps.add_parser("update", help=_UPDATE))
    service_steps.add_parser("resume", help="leave safe mode, and restart")
    service_steps.add_parser("check", help="load the settings as the service does")
    # The steps the app runs: each prints one line of JSON for it.
    for step in stepped:
        step.add_argument("--json", action="store_true", help="print one JSON line")
    add_bench_parts(commands.add_parser("bench", help="run the bench and the gate"))
    add_loop_parts(
        commands.add_parser("loop", help="read the failure cases, and propose changes")
    )
    add_config_parts(
        commands.add_parser("config", help="show the config in use, or use your draft")
    )
    add_checks_parts(commands.add_parser("checks", help="list, show and plant checks"))
    add_audit_parts(commands.add_parser("audit", help="label runs that passed"))
    commands.add_parser("offers", help="mark what your chats would have offered")
    add_undo_parts(commands.add_parser("undo", help="put back what a run changed"))
    _add_models_parts(commands.add_parser("models", help="list the models, and more"))
    _add_chatgpt_parts(
        commands.add_parser("chatgpt", help="use the models of your ChatGPT plan")
    )
    _add_connectors_parts(
        commands.add_parser("connectors", help="review, sign in to and check servers")
    )
    add_screen_parts(
        commands.add_parser("screen", help="make, train and test the screen")
    )
    _add_browser_parts(
        commands.add_parser("browser", help="pull, list and sign in to the sites")
    )
    return parser


def _add_chatgpt_parts(chatgpt: argparse.ArgumentParser) -> None:
    actions = chatgpt.add_subparsers(dest="action", required=True)
    actions.add_parser("sign-in", help="sign in to use your ChatGPT plan")
    actions.add_parser("sign-out", help="end that sign-in")


def _add_browser_parts(browser: argparse.ArgumentParser) -> None:
    browser.set_defaults(json=False)
    actions = browser.add_subparsers(dest="action", required=True)
    actions.add_parser("pull", help="fetch the browser's and the guard's images")
    actions.add_parser("sites", help="list the sites, and which have a sign-in")
    sign_in = actions.add_parser("sign-in", help="sign in to a site in a window")
    sign_in.add_argument("site", help="its name, or its first origin's host")
    sign_in.add_argument("--json", action="store_true", help=_JSON_HELP)
    sign_out = actions.add_parser("sign-out", help="remove a site's sign-in")
    sign_out.add_argument("site")
    actions.add_parser("sweep", help="remove what browsers of ended processes left")


def _add_connectors_parts(connectors: argparse.ArgumentParser) -> None:
    connectors.set_defaults(json=False)
    actions = connectors.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="one line for each server file")
    actions.add_parser("check", help="check each server as a job would use it")
    review = actions.add_parser("review", help="show a server, and approve it")
    review.add_argument("server")
    sign_in = actions.add_parser("sign-in", help="sign in to a server")
    sign_in.add_argument("server")
    sign_in.add_argument(
        "--register", action="store_true", help="use a new client, not the one kept"
    )
    sign_in.add_argument(
        "--key-of", help="an account of the same person, whose client this one uses"
    )
    sign_in.add_argument("--json", action="store_true", help=_JSON_HELP)
    sign_out = actions.add_parser("sign-out", help="remove a server's sign-in")
    sign_out.add_argument("server")


def _add_models_parts(models: argparse.ArgumentParser) -> None:
    # Each part names its own settings file, after the command words, so the
    # start script can pass one that is not the default.
    models.add_argument(
        "--settings", dest="list_settings", type=Path, help="settings file"
    )
    actions = models.add_subparsers(dest="action")
    hashed = actions.add_parser("weights-hash", help="print the hash of the weights")
    hashed.add_argument("path", type=Path)
    field = actions.add_parser("field", help="print one field of one model entry")
    field.add_argument("--settings", type=Path, help="settings file")
    field.add_argument("name")
    field.add_argument("field")
    add_bakeoff_parts(
        actions.add_parser("bakeoff", help="choose the model to run on this Mac")
    )
    added = actions.add_parser("add", help="add a model file you have, for the app")
    added.add_argument("file", type=Path)
    fetched = actions.add_parser("fetch", help="download a model's weights")
    fetched.add_argument("--settings", type=Path, help="settings file")
    fetched.add_argument(
        "--plan", action="store_true", help="say what it would fetch, fetch nothing"
    )
    fetched.add_argument(
        "name", nargs="?", help="the model; left out, the one that runs on this Mac"
    )


async def _chatgpt(action: str, secrets: SecretStore) -> int:
    redaction = guarded()
    plan = chatgpt_plan(held_keys(), secrets, redaction.add)
    to_log = functools.partial(print, file=sys.stderr)
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as http:
        browser = PlanSignInParts(
            http=http,
            entropy=os.urandom,
            clock=SystemClock(),
            say=to_log,
            open_url=open_in_browser,
            keep_app=plan.keep_app,
        )
        parts = PlanCommandParts(plan, browser, sys.stdout, to_log)
        run = plan_sign_in if action == "sign-in" else plan_sign_out
        return await run(parts)


async def _connectors(
    args: argparse.Namespace, config: Config, secrets: SecretStore
) -> int:
    # Each secret the broker reads is added to the scrub as it is read.
    redaction = guarded()
    # One client for every request of the command, in one event loop. A
    # proxy named in the environment would see each token, and a redirect
    # could take one to another host.
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as http:
        parts = connector_parts(config, http, secrets, redaction)
        if args.action == "list":
            return await list_command(parts)
        if args.action == "check":
            return await check_command(parts)
        if args.action == "review":
            return await review_command(args.server, review_parts(parts))
        if args.action == "sign-in" and args.json:
            return await _sign_in_json(args, parts)
        if args.action == "sign-in":
            return await sign_in_command(args.server, args.register, parts, args.key_of)
        return await sign_out_command(args.server, parts)


async def _sign_in_json(args: argparse.Namespace, parts: ConnectorParts) -> int:
    piped = piped_parts(parts)
    ended = await sign_in_command(args.server, args.register, piped, args.key_of)
    sys.stdout.write(step_line(ended, piped.refusals))
    return ended


def piped_parts(parts: ConnectorParts) -> ConnectorParts:
    """Give the commands' parts for the app, which reads standard output as JSON.

    Every word for a person, the prompts too, goes to standard error, for
    the log. A value the app pipes in, a secret too, is read from standard
    input as a line.
    """
    to_log = functools.partial(print, file=sys.stderr)
    client = functools.partial(
        typed_client,
        on_new_secret=parts.on_new_secret,
        ask=_piped_line,
        read_hidden=_piped_line,
    )
    sign_in = dataclasses.replace(parts.sign_in, say=to_log, typed_client=client)
    return dataclasses.replace(
        parts, sign_in=sign_in, read_hidden=_piped_line, say=to_log
    )


def _piped_line(prompt: str) -> str:
    print(prompt, file=sys.stderr)
    return sys.stdin.readline()


def connector_parts(
    config: Config,
    http: httpx.AsyncClient,
    secrets: SecretStore,
    redaction: Redaction,
) -> ConnectorParts:
    """Build the connectors commands on your folder, the store and the Keychain."""
    clock = SystemClock()
    broker = connector_broker(config, http, secrets, redaction.add)
    sign_in = SignInParts(
        http=http,
        entropy=os.urandom,
        clock=clock,
        say=print,
        open_url=open_in_browser,
        typed_client=functools.partial(
            typed_client,
            on_new_secret=redaction.add,
            ask=stops_at_ctrl_c(input),
            read_hidden=stops_at_ctrl_c(getpass.getpass),
        ),
    )
    return ConnectorParts(
        own_dir=config.context.own_dir,
        store_dir=config.store.dir,
        limits=connector_limits(config),
        broker=broker,
        sign_in=sign_in,
        # A command prints a link's refusal itself, so a link says nothing.
        link_for=connector_link_for(config, lambda server, text: None),
        read_hidden=stops_at_ctrl_c(getpass.getpass),
        on_new_secret=redaction.add,
        token_owner=token_owner,
        clock=clock,
        say=print,
    )


async def token_owner(
    transport: ServerTransport, token: Secret
) -> TokenOwner | Failure | None:
    """Give whose token you typed, and its end, when its server is GitHub's own.

    GitHub is the one service known to say. A token for any other server is
    never sent to GitHub.
    """
    if not isinstance(transport, HttpServer) or transport.url != GITHUB_SERVER:
        return None
    return await github_token_owner(token)


def whose_account(connectors: ConnectorSources) -> AskWhose:
    """Give what asks an account's own app whose it is, with its saved sign-in.

    A sign-in is sent only to the company that gave it. A file of yours that
    names another address, or signs in elsewhere, is never asked for.
    """

    async def ask(mapping: MappingFile, token: Secret) -> SignedInAs | Failure | None:
        at = mapping.transport
        if not isinstance(at, HttpServer):
            return None
        sign_in = mapping.sign_in
        issuer = sign_in.issuer if isinstance(sign_in, OAuthSignIn) else ""
        if (at.url, issuer) == (NOTION_SERVER, NOTION_SIGN_IN):
            return await _notion_says(connectors.link_for, mapping, token)
        person = _PERSON_AT.get((at.url, issuer))
        if person is not None:
            async with httpx.AsyncClient(trust_env=False) as http:
                return await person(http, token)
        owner = await token_owner(at, token)
        return owner.who if isinstance(owner, TokenOwner) else owner

    return ask


async def _notion_says(
    link_for: LinkFor, mapping: MappingFile, token: Secret
) -> SignedInAs | Failure:
    # With no approved tool to compare, the session opens whatever is listed.
    link = link_for(mapping.server, mapping.transport, mapping.sign_in, {}, None)
    seconds = mapping.timeout_seconds
    try:
        async with asyncio.timeout(seconds):
            session = await link.ready(token, seconds)
            if isinstance(session, Failure):
                return session
            if isinstance(session, SessionFailure):
                return Failure("unavailable", "none", session.message, "notion")
            return await notion_person(session)
    except TimeoutError:
        return Failure("timeout", "none", "Notion did not answer in time.", "notion")
    finally:
        await link.close()


def connector_broker(
    config: Config,
    http: httpx.AsyncClient,
    secrets: SecretStore,
    on_secret: Callable[[Secret], None],
) -> OAuthBroker:
    """Build the broker of your folder's sign-ins, on the store and the Keychain.

    `on_secret` is told of each secret the broker reads, as it reads it.
    """
    servers = folder_servers(config.context.own_dir, connector_limits(config))
    return OAuthBroker(
        servers.signed,
        secrets,
        SystemClock(),
        http,
        str(Path(config.store.dir) / "connectors"),
        on_secret,
        unread_files=servers.unread,
    )


def review_parts(parts: ConnectorParts) -> ReviewParts:
    """Build the review command on the parts the other connectors commands use."""
    return ReviewParts(
        own_dir=parts.own_dir,
        store_dir=parts.store_dir,
        limits=parts.limits,
        broker=parts.broker,
        link_for=parts.link_for,
        clock=parts.clock,
        ask=stops_at_ctrl_c(input),
        say=parts.say,
    )


def connector_sources(
    config: Config, secrets: SecretStore, on_secret: Callable[[Secret], None]
) -> ConnectorSources:
    """Build what the owner link's connector calls read through.

    Each read gets a broker of the folder as it is then, on a web client of
    its own that is closed after, as a command's is.
    """

    @contextlib.asynccontextmanager
    async def brokers() -> AsyncGenerator[OAuthBroker]:
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as http:
            yield connector_broker(config, http, secrets, on_secret)

    # A listing's refusal is in the answer, so a link says nothing.
    link_for = connector_link_for(config, lambda server, text: None)
    return ConnectorSources(brokers, link_for, connector_limits(config))


def connector_link_for(
    config: Config, on_held_back: Callable[[str, str], None]
) -> LinkFor:
    """Give the builder of a server's link: its HTTP address, or its program walled.

    `on_held_back(server, text)` hears once of a server whose live tools
    changed since its review.
    """
    version = CODE.version
    blobs = _kept_blobs(config.store, SystemClock())

    def link_for(
        server: str,
        transport: ServerTransport,
        sign_in: SignIn,
        hashes: Mapping[str, str],
        confirm: ConfirmRule | None,
    ) -> ServerLink:
        wall = connector_wall(config, sign_in)

        async def open_transport(
            token: Secret | None,
        ) -> HttpTransport | StdioTransport | SessionFailure | Failure:
            if isinstance(transport, HttpServer):
                extra = extra_tools(transport.url, blobs)
                opened = HttpTransport(transport.url, extra=extra)
                opened.use_token(token)
                return opened
            launcher = Launcher(server, transport, sign_in, str(SERVER_HOMES), wall)
            return await launcher.start(token)

        return ServerLink(
            server,
            hashes,
            open_transport,
            SystemClock(),
            on_held_back,
            version,
            confirm,
        )

    return link_for


def connector_wall(config: Config, sign_in: SignIn) -> WallPrefix:
    """Give the words before a local server's command: its wall, from the settings.

    A server with no sign-in is only ever the bench's made-up one, which
    runs unwalled, as the bench runs it.
    """
    if sign_in.kind == "none":
        return lambda program, folder: ()
    return lambda program, folder: server_wall(
        program, folder, config.store.dir, config.protected
    )


def typed_client(
    with_secret: bool,
    on_new_secret: Callable[[Secret], None],
    ask: Callable[[str], str],
    read_hidden: Callable[[str], str],
) -> tuple[str, Secret | None]:
    """Read the id of a client you made at the service, and its secret unshown.

    The scrub is told of the secret before it is first sent.
    """
    client_id = ask("Client id: ").strip()
    if not with_secret:
        return client_id, None
    secret = Secret("connector_client_secret", read_hidden("Client secret: ").strip())
    on_new_secret(secret)
    return client_id, secret


def _day(text: str) -> str:
    try:
        if _DAY.fullmatch(text):
            return date.fromisoformat(text).isoformat()
    except ValueError:
        pass
    raise argparse.ArgumentTypeError(f"not a day as YYYY-MM-DD: {text!r}")


def _chat(
    config: Config,
    place: Place,
    session_id: str | None,
    secrets: SecretStore,
    key_in_shell: bool,
) -> int:
    keys = _keys(config, secrets)
    if isinstance(keys, Failure):
        return _failed(keys)
    _notices(config, key_in_shell)
    redaction = guarded_keys(keys, secrets)
    clock = SystemClock()
    reminders = _reminders(config, clock)
    connectors = ProcessConnectors(secrets, redaction.add, reminders)
    # Every config's tools work in the place's one folder, through one handle.
    work = SharedWorkFolder(config.tools.work_dir)
    browsers = _reader_place(config, secrets, clock)
    if browsers is not None:
        sweep_leftovers(browsers, sys.stderr)
    parts = chat_parts(
        config,
        place,
        lambda each: models_with_keys(each, keys, clock),
        lambda each, blobs: connectors.joined(
            each, blobs, builtin_tooling(each, clock, open_web(), work)(blobs)
        ),
        trace_sink(config, clock, redaction),
        trace_cursor(config),
        sys.stdin.fileno(),
        sys.stdout,
        sys.stderr,
        CODE.revision(),
        config_readers(browsers),
        redaction,
    )
    return chat(config, session_id, parts)


def _without_draft(
    args: argparse.Namespace, secrets: SecretStore | None, key_in_shell: bool
) -> int:
    # The commands that do not run on your draft. A chat runs the active
    # config, and `config` reads your draft itself, so a draft that does not
    # load stops neither: they read only where things are from the settings
    # file.
    if args.command == "config":
        parts = config_parts(args.config, read_place(args.config))
        return asyncio.run(config_command(args, parts))
    if args.command == "setup":
        # Set-up reads your draft itself, to change it.
        return _setup(args, KeychainSecrets() if secrets is None else secrets)
    if args.command == "loop":
        return _loop(args, KeychainSecrets() if secrets is None else secrets)
    active = _active(args.config)
    if isinstance(active, Failure):
        return _failed(active)
    if args.command == "offers":
        return _offers(active)
    if args.command == "code":
        # Only the service reads the key: the command just talks to it.
        return _code(args, active)
    if args.command == "review":
        # As with code, the command just talks to the service.
        parts = code_parts(active)
        return asyncio.run(start_review(args.repo, args.pull, args.base, parts))
    return _keyed(args, active, secrets, key_in_shell)


def _code(args: argparse.Namespace, config: Config) -> int:
    # `repo` is a repository's name, or one of the command's own words.
    parts = code_parts(config)
    if args.on_copy is not None:
        # A positional workspace id comes only after a repository word, so
        # checking the repository covers it.
        if args.repo is not None or args.base is not None:
            print(_ON_COPY_ALONE, file=sys.stderr)
            return 2
        return asyncio.run(code_on_copy(args.on_copy, parts))
    if args.repo is None:
        print(_NOTHING_NAMED, file=sys.stderr)
        return 2
    if args.repo not in ("list", "diff", "discard"):
        if args.workspace is not None:
            print(
                f"lamplighter code {args.repo} takes no workspace id.", file=sys.stderr
            )
            return 2
        return asyncio.run(start_coding(args.repo, args.base, parts))
    refused = _refused_words(args)
    if refused is not None:
        print(refused, file=sys.stderr)
        return 2
    if config.code is None:
        print(NO_CODE_SETTINGS, file=sys.stderr)
        return 1
    workspace = listed_workspace(config, config.code, SystemClock())
    if args.repo == "list":
        return asyncio.run(list_workspaces(workspace, parts))
    if args.repo == "diff":
        return asyncio.run(show_diff(workspace, args.workspace, parts))
    return asyncio.run(discard_workspace(workspace, args.workspace, parts))


def _refused_words(args: argparse.Namespace) -> str | None:
    # Why the words given do not fit `code list`, `diff` or `discard`, or None.
    if args.base is not None:
        return f"lamplighter code {args.repo} takes no --base."
    if args.repo == "list" and args.workspace is not None:
        return "lamplighter code list takes no workspace id."
    if args.repo != "list" and args.workspace is None:
        return f"lamplighter code {args.repo} needs a workspace id."
    return None


def _pull_number(text: str) -> int:
    # A whole number from 1 in plain digits, as a pull request is numbered:
    # `int` alone would also take a sign, spaces and other scripts' digits.
    if _PULL_NUMBER.fullmatch(text) is None:
        raise argparse.ArgumentTypeError(f"{text!r} is not a pull request's number")
    return int(text)


def code_parts(config: Config) -> CodeParts:
    """Build the code command on this terminal and the service's socket."""
    clock, ids = SystemClock(), SystemIds()

    def terminal(session_id: str) -> TerminalChannel:
        return TerminalChannel(session_id, clock, ids, sys.stdin.fileno(), sys.stdout)

    return CodeParts(
        socket=Path(config.store.dir) / SOCKET_FILE,
        terminal=terminal,
        writer=sys.stdout,
        errors=sys.stderr,
        ask=_terminal_question,
        ids=ids,
    )


def _active(settings: Path) -> Config | Failure:
    place = read_place(settings)
    return asyncio.run(
        active_config(
            rollout_ledger(place.store.dir), config_store(place.store.dir), place
        )
    )


def _loop(args: argparse.Namespace, secrets: SecretStore) -> int:
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return _failed(settings)
    version = harbor_version(BENCH / "harbor" / "uv.lock")
    if isinstance(version, Failure):
        return _failed(version)
    parts = loop_parts(args.config, bench_parts(settings, version, secrets))
    return asyncio.run(loop_command(args, parts))


def loop_built(
    settings: Path, config: Config, clock: Clock, secrets: SecretStore
) -> LoopBuilt:
    """Build where the improvement calls read the loop from, and write your folder.

    The bench's settings are read at each call, as `lamplighter loop`
    reads them at each start, so a change of its folder is taken up with
    no restart. Only files are read: no key, no git and no new folder, so
    the reader may build it too. A try is built at its start, on the key
    in `secrets`, as `lamplighter loop try` builds it.
    """
    store_dir = config.store.dir
    # A book keeps the rows it has parsed, so each is built once and kept:
    # one built at each call parsed every row again, at every status.
    rollout = rollout_ledger(store_dir)
    configs = config_store(store_dir)
    ledgers: dict[Path, FileLedger] = {}

    def read() -> LoopRead | Failure:
        bench = load_bench_settings(BENCH / "bench.toml", Path.home())
        if isinstance(bench, Failure):
            return bench
        folder = Path(bench.dir)
        # A book is read in its folder, and reading it makes no folder.
        ledger = _kept_ledger(ledgers, folder) if folder.is_dir() else None
        return LoopRead(
            rollout=rollout,
            configs=configs,
            ledger=ledger,
            rule_file=CODE.files / ROLLOUT_RULE,
            settings_file=settings,
            clock=clock,
        )

    folder = OwnFolder(
        own_dir=Path(config.context.own_dir),
        done_file=writes_done_file(store_dir),
    )

    def trying(out: TextIO, stop_asked: Callable[[], bool]) -> LoopParts | Failure:
        bench = load_bench_settings(BENCH / "bench.toml", Path.home())
        if isinstance(bench, Failure):
            return bench
        version = harbor_version(BENCH / "harbor" / "uv.lock")
        if isinstance(version, Failure):
            return version
        built = bench_parts(bench, version, secrets)
        # Every line of the try and of its bench goes to the one stream.
        parts = loop_parts(settings, dataclasses.replace(built, out=out, errors=out))
        return dataclasses.replace(
            parts, ask=None, out=out, errors=out, stop_asked=stop_asked
        )

    return LoopBuilt(read, folder, SystemIds(), trying)


def _kept_ledger(ledgers: dict[Path, FileLedger], folder: Path) -> FileLedger:
    # The bench's folder is read from its settings at each call, so a
    # moved folder gets a book of its own.
    path = folder / "ledger.jsonl"
    if path not in ledgers:
        ledgers[path] = FileLedger(path)
    return ledgers[path]


def loop_parts(settings: Path, bench: BenchParts) -> LoopParts:
    """Build the `loop` commands on the ledgers, the store, the bench and terminal.

    `settings` is the settings file the command was given. Nothing is made
    in the store. A provider's key is read from the bench's store of secrets
    only when a command builds a config's models and one of them is at that
    provider, or when `loop try` runs the bench, which reads it
    as `bench run` does.
    """
    place = read_place(settings)
    clock = bench.clock

    def models(config: Config) -> ModelSet | Failure:
        keys = _keys(config, bench.secrets)
        if isinstance(keys, Failure):
            return keys
        guarded_keys(keys, bench.secrets)
        return models_with_keys(config, keys, clock)

    async def read_log(session_id: str) -> Sequence[Event] | Failure:
        # Read only and without the store's lock, beside the service.
        connection = open_read_only(Path(place.store.dir) / "state.db", STORE_TIMEOUT_S)
        if isinstance(connection, Failure):
            return connection
        try:
            log = SqliteEventLog(connection, UPCASTERS, place.store.max_record_bytes)
            return await log.read(session_id, 0)
        finally:
            connection.close()

    return LoopParts(
        rollout=rollout_ledger(place.store.dir),
        configs=config_store(place.store.dir),
        settings_file=settings,
        place=place,
        models=models,
        bench=bench,
        clock=clock,
        ids=SystemIds(),
        revision=CODE.revision(),
        ask=_terminal_question if sys.stdin.isatty() else None,
        read_log=read_log,
        out=sys.stdout,
        errors=sys.stderr,
    )


def config_store(store_dir: str) -> FileConfigStore:
    """Build the store of configs in the store's folder, each checked as it is put."""
    return FileConfigStore(configs_folder(store_dir), refused_config, SystemIds())


def rollout_ledger(store_dir: str) -> FileRolloutLedger:
    """Build the rollout ledger in the store's folder."""
    return FileRolloutLedger(Path(store_dir) / "loop" / "rollout.jsonl")


def _setup(args: argparse.Namespace, secrets: SecretStore) -> int:
    try:
        place = read_place(args.config)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        sys.stdout.write(failed("bad_draft", f"Your settings do not load: {error}"))
        return 1
    parts = SetupParts(
        settings=args.config,
        store_dir=Path(place.store.dir),
        # Only whether the key is there is asked; its value goes nowhere.
        has_key=lambda name: not isinstance(secrets.get(name), Failure),
        versions=lambda: _version_stores(args.config, place),
        out=sys.stdout,
        errors=sys.stderr,
    )
    return asyncio.run(write_setup(parts, args.route, args.zone))


def _version_stores(settings: Path, place: Place) -> VersionStores:
    # The same stores `config use` puts your draft in use with.
    return VersionStores(
        settings=settings,
        own_dir=Path(place.own_dir),
        writes_done=writes_done_file(place.store.dir),
        configs=config_store(place.store.dir),
        rollout=rollout_ledger(place.store.dir),
        ids=SystemIds(),
        clock=SystemClock(),
        revision=CODE.revision(),
    )


def config_parts(settings: Path, place: Place) -> ConfigParts:
    """Build the `config` commands on the store's files and this terminal.

    `settings` is the settings file, read as your draft.
    """
    return ConfigParts(
        settings=settings,
        own_dir=Path(place.own_dir),
        writes_done=writes_done_file(place.store.dir),
        configs=config_store(place.store.dir),
        rollout=rollout_ledger(place.store.dir),
        clock=SystemClock(),
        ids=SystemIds(),
        revision=CODE.revision(),
        ask=_terminal_question if sys.stdin.isatty() else None,
        out=sys.stdout,
        errors=sys.stderr,
    )


def _service(
    config: Config,
    place: Place,
    settings: Path,
    secrets: SecretStore,
    key_in_shell: bool,
) -> int:
    # Each of them may be missing: the service starts, so the app can tell
    # you which one it needs, and takes it up once you add it.
    keys = _every_key(secrets)
    token = read_if_set(secrets, TOKEN_NAME)
    ping_url = read_if_set(secrets, PING_NAME)
    # Before any file is made, the log's among them.
    os.umask(0o077)
    # From here on, every log line and traceback is scrubbed of all of them.
    redaction = guarded_keys(keys, secrets, token, ping_url)
    unlogged = log_to_file(Path.home() / log_folder(config.service.instance), redaction)
    if unlogged is not None:
        print(unlogged, file=sys.stderr)
        return EXIT_STORE
    version = _version_start(config, place, settings)
    if isinstance(version, Failure):
        return _failed(version)
    if version == "older":
        _log.error("A newer Lamplighter was used on this Mac. Install that one.")
        # An exit of 0 is one macOS doesn't start again.
        return 0
    _notices(config, key_in_shell)
    clock = SystemClock()
    browsers = _reader_place(config, secrets, clock)
    if browsers is not None:
        sweep_leftovers(browsers, sys.stderr)
    parts = service_parts(
        config,
        place,
        keys,
        secrets,
        token,
        ping_url,
        redaction,
        clock,
        config_readers(browsers),
    )
    wired = link_wired(parts, config, settings, secrets, redaction, clock)
    if isinstance(wired, Failure):
        return _failed(wired)
    whole = with_screen_jobs(wired, place, settings, clock)
    return serve(config, dataclasses.replace(whole, version=version))


def _version_start(
    config: Config, place: Place, settings: Path
) -> VersionStart | Literal["older"] | Failure | None:
    """Prepare this start of a version, or give None when a clone's is not new.

    It comes before anything reads the store, since a version of the installed app
    that didn't work may have left it changed, and that is put back here.
    """
    build = CODE.build
    store = Path(config.store.dir)
    if build is None:
        return clone_start(_version_stores(settings, place), store)
    versions = Versions(
        folder=Path(os.path.expanduser(VERSIONS_FOLDER)),
        number=build.number,
        held={"store": store, "own": Path(config.context.own_dir)},
    )
    start = begin_start_locked(versions, store)
    if start == "older" or isinstance(start, Failure):
        return start
    stores = _version_stores(settings, place)

    async def keep() -> Failure | None:
        if is_kept(versions):
            return None
        # What is new in our settings counts only once it is in use. On a Mac
        # that isn't set up yet, set-up puts the first ones in use.
        used = await settings_in_use_again(stores, f"Version {build.version}.")
        return used if used is not None else keep_version(versions)

    return VersionStart(on_trial=start == "trial", keep=keep)


def image_keeper(config: Config, blobs: BlobStore) -> KeepImage:
    """Give what prepares an image from outside and keeps it in `blobs`."""
    return functools.partial(keep_image, image_preparer(config), blobs)


def image_use(config: Config, blobs: BlobStore) -> ImageUse | None:
    """Give what the built-in tools do with an image, or None when no model sees."""
    if not any_sees(config.models):
        return None
    preparer = image_preparer(config)
    return ImageUse(
        functools.partial(keep_image, preparer, blobs),
        functools.partial(keep_image_part, preparer, blobs),
        functools.partial(keep_page, pdf_reader(config), blobs),
    )


def image_preparer(config: Config) -> PillowImagePreparer:
    """Give what opens every image, each in a walled program of its own."""
    return PillowImagePreparer(
        opener_wall(str(CHILD), config.store.dir, config.protected)
    )


def pdf_reader(config: Config) -> PdfiumReader:
    """Give what opens every PDF you add, each in a walled program of its own."""
    return PdfiumReader(opener_wall(str(PDF_CHILD), config.store.dir, config.protected))


def pdf_wall(config: Config) -> tuple[str, ...]:
    """Give the wall of what reads a PDF's text for the tools."""
    return opener_wall(str(PDF_PROGRAM), config.store.dir, config.protected)


def workbook_reader(config: Config) -> OpenpyxlReader:
    """Give what opens every Excel file you add, each in a walled program."""
    wall = opener_wall(str(WORKBOOK_CHILD), config.store.dir, config.protected)
    return OpenpyxlReader(wall)


def word_reader(config: Config) -> DocxReader:
    """Give what opens every Word file you add, each in a walled program."""
    return DocxReader(opener_wall(str(WORD_CHILD), config.store.dir, config.protected))


def file_readers(config: Config) -> FileReaders:
    """Give what opens the files you add to a message."""
    return FileReaders(
        pdf_reader(config),
        workbook_reader(config),
        word_reader(config),
        MarkdownDocuments(),
    )


def sheet_source(config: Config) -> SheetSource:
    """Give what works out a sheet, in a walled program, and what writes Excel files."""
    wall = opener_wall(str(SHEET_CHILD), config.store.dir, config.protected)
    return SheetSource(IronCalcCalculator(wall), XlsxWorkbooks())


def _word_source(pages: PageLayouts | None) -> WordSource:
    # Waits nobody connects say that the app isn't open.
    waits = PageLayouts(SystemIds()) if pages is None else pages
    return WordSource(WordDocuments(), AppDiagramLayout(waits.measured))


def _slides_parts(pages: PageLayouts | None) -> tuple[object, ...]:
    # Only the app can lay slides out, so without its waits there is no file.
    if pages is None:
        return ()
    layout = AppSlidesLayout(pages.measured)
    return pages, SlidesFiles(layout, PowerPointFile())


def link_wired(
    parts: ServiceParts,
    config: Config,
    settings: Path,
    secrets: SecretStore,
    redaction: Redaction,
    clock: Clock,
) -> ServiceParts | Failure:
    """Give the service's parts with what the owner link's capabilities work on.

    A failure when the bench's folder, which holds the audit's labels,
    cannot be read or made.
    """
    book = _bench_book()
    if isinstance(book, Failure):
        return book
    loop = loop_built(settings, config, clock, secrets)
    connectors = connector_sources(config, secrets, redaction.add)
    hub = _model_hub(config.service.instance)
    files = file_sweep(config, clock)
    # The runs of the memory test and of a model's test scrub the secrets the
    # service's own stores do, and ask the models with the keys held now, so a
    # new key is used at once.
    keys = parts.held.keys
    probe = probe_parts(
        lambda each: models_with_keys(each, keys, clock),
        redaction,
        clock,
    )
    own = OwnParts(
        [
            loop,
            SiteSecrets(secrets),
            connectors,
            _launch_agents(config),
            DrillPlayer(_drill_model),
            _self_test_place(),
            book,
            check_running(config, clock, SystemIds()),
            key_checks(parts.held.keys.plan),
            hosted_clients(clock, config.store),
            ImageSource(image_preparer(config)),
            FileSource(file_readers(config)),
            sheet_source(config),
            _word_source(parts.page_layouts),
            _link_reader(),
            _app_models(hub, parts.levels_said),
            *(() if hub is None else (hub,)),
            FreeMemory(free_memory_percent),
            ModelTestParts(
                probe,
                lambda each, web: builtin_tooling(
                    each, clock, web, SharedWorkFolder(each.tools.work_dir)
                ),
                config,
            ),
            files,
            *_slides_parts(parts.page_layouts),
        ]
    )
    wiring = LinkWiring(
        settings,
        WIRES,
        built=own,
        bench_ledger=_bench_ledger(config),
        compare=compare_parts(settings, secrets),
    )
    # The wait is read from the settings file at each use, so switching it
    # needs no restart.
    loop_waits = functools.partial(wait_is_on, settings)
    return dataclasses.replace(
        parts,
        wiring=wiring,
        loop_waits=loop_waits,
        servers_now=functools.partial(servers_now, settings),
        memory_probe=probe,
        coming=functools.partial(_names_coming, hub),
        not_fetched=lambda: not_fetched(servers_now(settings), Path.home()),
        file_sweep=files,
        name_accounts=functools.partial(
            name_accounts,
            NamingParts(
                own_dir=config.context.own_dir,
                store_dir=config.store.dir,
                limits=connectors.limits,
                brokers=connectors.brokers,
                ask=whose_account(connectors),
                clock=clock,
            ),
        ),
    )


def _bench_ledger(config: Config) -> FileLedger:
    # The bench's book in the folder the config's checks found, which
    # holds the comparisons of models among its rows.
    return FileLedger(Path(config.bench_dir) / "ledger.jsonl")


def compare_parts(settings: Path, secrets: SecretStore) -> CompareParts | None:
    """Give what the service compares models on, or None when the bench is not set up.

    The chats are read from your store read only and without its lock, as
    the survey reads them, since the service holds the store open. The
    tried model's server is started with the script and settings file the
    model in use is started with, and its output kept in the bench folder.
    """
    bench = load_bench_settings(BENCH / "bench.toml", Path.home())
    version = harbor_version(BENCH / "harbor" / "uv.lock")
    if isinstance(bench, Failure) or isinstance(version, Failure):
        return None
    measure = measure_parts(bench, version, secrets)
    bakeoff = dataclasses.replace(measure.bakeoff, open_log=survey_log)
    server = TriedServer(
        script=CODE.files / "scripts" / "local_model.sh",
        settings=settings,
        logs=Path(bench.dir) / "compare",
    )
    clock = bakeoff.bench.clock
    return CompareParts(
        measure=dataclasses.replace(measure, bakeoff=bakeoff),
        start=lambda name, weights, health: start_tried(
            server, name, weights, health, clock
        ),
        home=Path.home(),
        memory_bytes=physical_memory(),
    )


def physical_memory() -> int:
    """Give this Mac's memory in bytes, as the kernel counts its pages."""
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


def with_screen_jobs(
    parts: ServiceParts, place: Place, settings: Path, clock: Clock
) -> ServiceParts:
    """Give your instance's service the screen's jobs: its agents and its sweep.

    The trial shares your instance's screen agents and datasets, as it
    shares its model server, so its service gets neither. Two services
    each restarting the agents for their own configs would undo each other.
    An installed app has no such agents: the trained screen needs the clone.
    """
    if place.service.instance != "main" or CODE.build is not None:
        return parts
    return dataclasses.replace(
        parts,
        screen_agents=screen_agents(settings, place),
        screen_sweep=screen_sweep(settings, clock),
    )


def _service_command(args: argparse.Namespace, config: Config) -> int:
    if args.json:
        return _service_json(args, config)
    return _service_step(args, config, _mac(config, sys.stdout, sys.stderr))


def _self_test_place() -> SelfTestPlace:
    # The tests are the clone's own, run by the Python this process runs on,
    # which is the clone's.
    return SelfTestPlace(CODE.files, Path(sys.executable), Path.home())


def _drill_model(profile: ModelProfile, turns: Sequence[Turn]) -> ModelClient:
    # The drill's model plays its script: one reply a turn, a call's turn
    # ending as a reply that asks for tools does. The cuts of its text
    # need no chance, so they are the same each time.
    replies = [
        ScriptedReply(
            turn,
            "tool_calls"
            if any(isinstance(part, ToolCallPart) for part in turn)
            else "end",
        )
        for turn in turns
    ]
    return ScriptedModel(profile, replies, random.Random(0))


def _launch_agents(config: Config) -> LaunchAgents:
    # How the link asks launchd which of the settings' instance's programs
    # run, as the service commands ask.
    return LaunchAgents(Path.home(), os.getuid(), config.service.instance, run_program)


def _mac(config: Config, out: TextIO, err: TextIO) -> Mac:
    return Mac(
        Path.home(),
        CODE.files,
        os.getuid(),
        run_program,
        time.sleep,
        out,
        err,
        config.service.instance,
    )


def _service_step(args: argparse.Namespace, config: Config, mac: Mac) -> int:
    store = Path(config.store.dir)
    if args.action == "install" and mac.instance == "trial":
        return _install_trial(mac, store, args)
    if args.action == "install":
        return _install(mac, config, args)
    if args.action == "status":
        return status(mac, store, asyncio.run(ask_status(store / SOCKET_FILE)))
    if args.action == "resume":
        return resume(mac, store)
    if args.action == "check":
        # The settings were loaded before any command ran, so getting here
        # means they load; a file that does not raises its ValueError. An update
        # puts them in use as well, which asks more of them.
        draft = read_draft(args.config)
        refused = draft if isinstance(draft, str) else why_refused(draft.record)
        if refused is not None:
            mac.err.write(f"{refused}\n")
            return 1
        mac.out.write(f"The settings in {args.config} load.\n")
        return 0
    if args.action == "stop":
        return stop(mac, args.agent)
    if args.action == "start":
        return start(mac, args.agent)
    if args.action == "update":
        return update(mac, lambda: asyncio.run(is_working(store / SOCKET_FILE)))
    steps: dict[str, Callable[[Mac], int]] = {
        "uninstall": uninstall,
        "restart": restart,
    }
    return steps[args.action](mac)


def _service_json(args: argparse.Namespace, config: Config) -> int:
    # The app reads one line of JSON on standard output. The words for a
    # person go to standard error, for the log. A status never asks the
    # service: the app asks for it only when the socket does not open.
    words = io.StringIO()
    mac = _mac(config, words, words)
    store = Path(config.store.dir)
    if args.action == "status":
        sys.stdout.write(worked(status_fields(mac, store)))
        return 0
    ended = _service_step(args, config, mac)
    sys.stderr.write(words.getvalue())
    if ended != 0:
        reason, message = mac.failures[0]
        sys.stdout.write(failed(reason, message))
        return ended
    # The app reads where a service it started will listen, the trial's too.
    socket = str((store / SOCKET_FILE).absolute())
    given = {"socket": socket} if args.action == "start" else {**mac.result}
    sys.stdout.write(worked(given))
    return 0


def _install(mac: Mac, config: Config, args: argparse.Namespace) -> int:
    if (args.model is None) != (args.weights is None):
        refused(mac, "bad_request", "--model and --weights go together.")
        return 2
    if args.model is None:
        return install(mac, None)
    model = local_model(config, args.config, args.model, args.weights)
    if isinstance(model, str):
        return refused(mac, "bad_request", model)
    return install(mac, model)


def _install_trial(mac: Mac, store: Path, args: argparse.Namespace) -> int:
    if args.model is not None or args.weights is not None:
        why = "The trial shares your instance's model: install it there."
        refused(mac, "bad_request", why)
        return 2
    return install_trial(mac, args.config, store)


def _phoenix(config: Config) -> Callable[[str], PhoenixHealth] | None:
    # Watched only on this Mac, where its launchd agent keeps it running.
    if local_address(config.traces.phoenix_url) is None:
        return None
    http = httpx.AsyncClient(trust_env=False, follow_redirects=False)
    return lambda address: PhoenixHealth(address, http)


def _phoenix_viewer(config: Config) -> Callable[[str], PhoenixViewer] | None:
    if local_address(config.traces.phoenix_url) is None:
        return None
    http = httpx.AsyncClient(trust_env=False, follow_redirects=False)
    return lambda address: PhoenixViewer(address, http)


def read_if_set(secrets: SecretStore, name: str) -> Secret | None:
    """Read a secret the service can run without: a missing one turns its part off."""
    found = secrets.get(name)
    if isinstance(found, Failure):
        if is_missing(found):
            _log.info("The Keychain item %s is not set.", name)
            return None
        _log.warning("The Keychain item %s could not be read: %s", name, found.kind)
        return None
    return found


def service_parts(
    config: Config,
    place: Place,
    keys: ModelKeys,
    secrets: SecretStore,
    token: Secret | None,
    ping_url: Secret | None,
    redaction: Redaction,
    clock: Clock,
    readers: Callable[[Config], OpenChild | None],
) -> ServiceParts:
    """Build the service on the SQLite store, Telegram and the tools.

    Each config's models ask with the key in `keys`, or with the one you add later.
    The clients are not closed: the process ends as the service does, as a
    chat's does. Its chats that are not kept on this Mac get
    your reviewed connectors too, whose sign-ins the broker reads from
    `secrets`. `readers` builds each config's reader tools, and gives
    None for a config with no browser.
    """
    held = HeldSecrets(keys, Held(token), Held(ping_url))
    ids = SystemIds()
    pages = PageLayouts(ids)

    def open_stores(folder: Path) -> ServiceStores | Failure:
        connection = open_database(folder / "state.db", STORE_TIMEOUT_S)
        if isinstance(connection, Failure):
            return connection
        stores = stores_on(connection, folder, config, clock, redaction)
        # The owner link's feed is told of each append through this log at
        # once. The act store appends without it, so the act runner raises the
        # flag after each of its saves.
        feed_flag = Wake()
        log = NotifyingLog(stores.log, feed_flag.wake)
        # The link's signal hub is told of each message that starts or
        # stops waiting, from any channel and any run, through this inbox,
        # for the waiting set and the attention list.
        signals = SignalHub()
        inbox = NotifyingInbox(stores.inbox, signals.inbox_changed)
        title_of = ChatReader(stores.log, stores.deleted).title
        sheets = sheet_source(config)
        return ServiceStores(
            dataclasses.replace(stores, log=log, inbox=inbox),
            SqliteConversations(connection),
            SqliteJobLedger(connection),
            SqliteJobStore(connection),
            SqliteFindingStore(connection),
            act_store_on(connection, config, clock, redaction),
            operation_store_on(connection, config, redaction),
            artifact_stores_on(connection, config, clock, redaction),
            feed_flag,
            signals,
            connection,
            ChatSearch(SqliteSessionSearch(connection), "run", title_of),
            ChatSearch(SqliteSessionSearch(connection), "kept_run", title_of),
            SqliteFolderStore(connection),
            OwnUse(log),
            artifact_parts(
                artifact_stores_on(connection, config, clock, redaction),
                SheetForm(
                    sheets.calculator,
                    lambda: today_for_you(folder, clock),
                ),
                pages,
                workbook_reader(config),
                word_reader(config),
                ExcelMaker(sheets.calculator, sheets.writer),
            ),
        )

    def telegram(
        token: Secret, user_id: int, zone: Callable[[], ZoneInfo], blobs: BlobStore
    ) -> TelegramChannel:
        keep = image_keeper(config, blobs)
        return TelegramChannel(token, user_id, zone, clock, keep)

    reminders = _reminders(config, clock)
    connectors = ProcessConnectors(secrets, redaction.add, reminders)
    # Every config's tools work in the place's one folder, through one
    # handle, so a new config adds none.
    work = SharedWorkFolder(config.tools.work_dir)

    def socket(folder: Path, owner_link: NewConnection) -> OwnerSocketServer:
        return OwnerSocketServer(folder / SOCKET_FILE, clock, os.getuid(), owner_link)

    rollout = rollout_ledger(config.store.dir)
    configs = config_store(config.store.dir)
    revision = CODE.revision()
    return ServiceParts(
        # Each request reads the key as it is then: a new one is used at once.
        models=lambda each: models_with_keys(each, keys, clock),
        tooling=lambda each, blobs: connectors.joined(
            each, blobs, builtin_tooling(each, clock, open_web(), work)(blobs)
        ),
        job_tools=lambda saved, zone, phone, accounts, skill, page, places: (
            JobProposals(
                Path(config.store.dir),
                saved,
                zone,
                phone,
                accounts,
                skill,
                page,
                places,
                clock,
            )
        ),
        clock=clock,
        ids=ids,
        open_stores=open_stores,
        held=held,
        secrets=secrets,
        redaction=redaction,
        telegram=telegram,
        socket=socket,
        ping=_ping(held.ping_url),
        phoenix=_phoenix(config),
        trace_viewer=_phoenix_viewer(config),
        sink=trace_sinks(config, clock, redaction),
        restart_viewer=viewer_restart(config),
        keep_awake=keep_awake_on_power,
        cursor=trace_cursor(config),
        code_revision=revision,
        pid=os.getpid(),
        coding=coding_build(config, clock, connectors),
        rollout=rollout,
        rollout_rule=read_rollout_rule(CODE.files / ROLLOUT_RULE),
        configs=configs,
        place=place,
        reader=readers,
        name_finder=AppleNameFinder(),
        swap_connectors=connectors.swap,
        connector_swaps=connectors.swaps,
        signing=_signing_keys(config),
        folder_tools=lambda each, blobs: tools_in_folders(
            each, clock, open_web(), blobs
        ),
        reminder_tools=lambda zone: (
            () if reminders is None else (ReminderTool(reminders, zone, clock, ids),)
        ),
        page_layouts=pages,
    )


def _reminders(config: Config, clock: Clock) -> Reminders | None:
    """Give your Reminders, or None where Lamplighter's app for them is not built.

    A trial service keeps its reminders in memory, so nothing you or a test
    tries there reaches your own lists.
    """
    if config.service.instance != "main":
        return FakeReminders()
    # An installed app holds the small one, and a clone holds the app it built.
    app = built_app(CODE.files) if CODE.build is None else CODE.root
    if app is None or not (app / HELPER).is_dir():
        return None
    return AppleReminders(app / HELPER, clock)


def _signing_keys(config: Config) -> KeySources:
    # Your own service takes keys only from the folder only root can write,
    # so no program running as you can put one there. A trial instance
    # takes them from a folder in its store, which its tests write.
    store = Path(config.store.dir)
    if config.service.instance == "main":
        anchor: Anchor = AdminKeyFolder()
    else:
        anchor = StoreKeyFolder(store)
    return KeySources(anchor, JsonKeyFile(store), EcdsaProofs())


def _ping(held: Held[Secret | None]) -> HeartbeatPing | None:
    # The ping is on when the Keychain had a URL at the start. It reads the
    # URL held at each ping, so a new one is used at once.
    url = held.get()
    if url is None:
        return None
    if not has_ping_form(url):
        _log.warning(
            "The heartbeat ping is off: its URL in the Keychain has the wrong form."
        )
        return None
    return HeartbeatPing(held.get)


def _telegram_pair(config: Config, zone: str, secrets: SecretStore) -> int:
    parts = PairParts(
        secrets=secrets,
        bot=_pairing_bot,
        new_code=lambda: f"{randbelow(1_000_000):06d}",
        ask=lambda question: input(f"{question} "),
        out=sys.stdout,
        errors=sys.stderr,
        instance=config.service.instance,
    )
    return asyncio.run(pair(Path(config.store.dir), zone, parts))


def _pairing_bot(token: Secret) -> PairingBot:
    # From here on, every log line and traceback is scrubbed of the token.
    guarded(token)
    return PairingBot(token, SystemClock())


def _keyed(
    args: argparse.Namespace,
    config: Config,
    secrets: SecretStore | None,
    key_in_shell: bool,
) -> int:
    store = keychain_of(config) if secrets is None else secrets
    if args.command == "connectors":
        # No key is read: the connectors' own sign-ins are their secrets.
        return asyncio.run(_connectors(args, config, store))
    if args.command == "chatgpt":
        return asyncio.run(_chatgpt(args.action, store))
    if args.command == "browser":
        # No key is read either: a site's sign-in is the browser's secret.
        return _browser(args, config, store)
    if args.command == "chat":
        place = read_place(args.config)
        return _chat(config, place, args.session, store, key_in_shell)
    if args.command == "memory":
        return _memory(args, config, store, key_in_shell)
    if args.command == "telegram":
        return _telegram_pair(config, args.zone, store)
    if args.command == "service" and args.action == "run":
        place = read_place(args.config)
        return _service(config, place, args.config, store, key_in_shell)
    if args.command == "service":
        # Only the running service reads the Keychain.
        return _service_command(args, config)
    if args.action in ("put", "put-at", "remove"):
        # No key is read: the key itself may be the secret being put.
        streams = (sys.stdin.buffer, sys.stdout, sys.stderr)
        return change_secret(args.action, args.name, store, *streams)
    return _secrets(args.action, config, store, key_in_shell)


def _memory(
    args: argparse.Namespace,
    config: Config,
    secrets: SecretStore,
    key_in_shell: bool,
) -> int:
    # The key is read for the scan's wrapping, so a command never saves a
    # secret in use, as the service never does.
    keys = _keys(config, secrets)
    if isinstance(keys, Failure):
        return _failed(keys)
    _notices(config, key_in_shell)
    if args.action == "probe":
        return _probe(args, config, keys, secrets)
    # As a store command, a memory command never makes a store, so a
    # mistyped path cannot leave a new empty one behind.
    folder = Path(config.store.dir)
    if not folder.is_dir():
        print(f"There is no store at {folder}.", file=sys.stderr)
        return 1
    ask = _terminal_question if sys.stdin.isatty() else None
    parts = memory_parts(config, guarded_keys(keys, secrets), SystemClock(), ask)
    return asyncio.run(run_memory(args, parts))


def memory_parts(
    config: Config,
    redaction: Redaction,
    clock: Clock,
    ask: Callable[[str], str | None] | None,
) -> MemoryParts:
    """Build what the memory commands work on: the store in the scan's wrapping.

    The log is read in SQLite's read-only mode and without the store's
    lock, so a command works while the service runs.
    """
    folder = Path(config.store.dir)
    memory = folder / "memory"
    most = config.store.max_record_bytes

    async def read_session(session_id: str) -> tuple[Event, ...] | Failure:
        state = folder / "state.db"
        if not state.is_file():
            return Failure(
                "unavailable", "none", f"There is no log at {state}.", "memory"
            )
        connection = sqlite3.connect(f"{state.as_uri()}?mode=ro", uri=True)
        try:
            return await SqliteEventLog(connection, UPCASTERS, most).read(session_id, 0)
        finally:
            connection.close()

    return MemoryParts(
        store=RedactingMemoryStore(FileMemoryStore(memory), redaction),
        read_session=read_session,
        looks_secret=secret_rule(redaction),
        clock=clock,
        ask=ask,
        out=sys.stdout,
        errors=sys.stderr,
    )


def _probe(
    args: argparse.Namespace, config: Config, keys: ModelKeys, secrets: SecretStore
) -> int:
    probe_set = load_probe_set(args.set)
    if isinstance(probe_set, Failure):
        print(probe_set.message, file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    # Made by the system, private to you, and removed whatever happens, so
    # no probe's store outlives the command.
    folder = Path(tempfile.mkdtemp(prefix="lamplighter-probe-"))
    try:
        request = ProbeRequest(
            probe_set=probe_set,
            config=config,
            arm=args.memory,
            attempts=args.attempts,
            folder=folder,
            results=args.out,
            budget_micro_dollars=round(args.budget_dollars * 1_000_000),
        )
        clock = SystemClock()
        models = functools.partial(models_with_keys, keys=keys, clock=clock)
        parts = probe_parts(models, guarded_keys(keys, secrets), clock)
        return asyncio.run(run_probes(parts, request))
    finally:
        shutil.rmtree(folder)


def probe_parts(
    models: Callable[[Config], ModelSet], redaction: Redaction, clock: Clock
) -> ProbeParts:
    """Build what a probe run is built from: new stores, the wall, `models`.

    Each attempt's stores are a chat's, with each secret of `redaction`
    scrubbed from every value, and its web access is closed: a fetch
    reaches nothing, and no reader is built, so a reader's start fails as
    a fetch does.
    """

    def open_store(folder: Path, config: Config) -> Stores | Failure:
        return sqlite_stores(folder, config, clock, redaction)

    return ProbeParts(
        clock=clock,
        ids=SystemIds(),
        code_revision=CODE.revision(),
        open_store=open_store,
        # Each attempt works in a folder of its own, so each has its own handle.
        tooling=lambda config: builtin_tooling(
            config, clock, closed_web(), SharedWorkFolder(config.tools.work_dir)
        ),
        models=models,
        memory_at=FileMemoryStore,
        out=sys.stdout,
        errors=sys.stderr,
    )


def _terminal_question(question: str) -> str | None:
    try:
        return input(question)
    except EOFError:
        return None


def keychain_of(config: Config) -> SecretStore:
    """Give the Keychain the instance of `config` keeps its secrets in.

    The trial's bot, ping and git token are under a Keychain service of
    its own; the model keys are yours for both.
    """
    if config.service.instance == "main":
        return KeychainSecrets()
    own = KeychainSecrets(keychain_service(config.service.instance))
    return TrialSecrets(KeychainSecrets(), own)


def _secrets(
    action: str, config: Config, secrets: SecretStore, key_in_shell: bool
) -> int:
    if action == "check":
        clock = SystemClock()
        code = max(
            check_key(secrets, name, clock, sys.stdout, sys.stderr)
            for name in providers_of(config) or [KEY_NAME]
        )
        if code == 0:
            _notices(config, key_in_shell)
        return code
    keys = _keys(config, secrets)
    if isinstance(keys, Failure):
        return _failed(keys)
    _notices(config, key_in_shell)
    redaction = _guarded_all(secrets)
    return scan_store(redaction.has_hit, Path(config.store.dir), sys.stdout, sys.stderr)


def _keys(config: Config, secrets: SecretStore) -> ModelKeys | Failure:
    """Read the key of each provider the settings' models are at.

    Only the one an ordinary run starts at must be there. The Failure for
    it says what to type. The models of any other with no key are skipped.
    """
    needed = provider_needed(config)
    keys: list[Secret | None] = []
    for name in providers_of(config):
        if name != needed:
            keys.append(read_if_set(secrets, name))
            continue
        found = secrets.get(name)
        if isinstance(found, Failure):
            return dataclasses.replace(found, message=key_refusal(found, name))
        keys.append(found)
    # Settings with only models on this Mac read no secret, this one included.
    addresses = read_accounts(secrets) if keys else {}
    return held_keys(*keys, addresses=addresses)


def _every_key(secrets: SecretStore) -> ModelKeys:
    """Read the key of every provider and of every account you added."""
    accounts = read_accounts(secrets)
    names = (*PROVIDERS, *accounts)
    return held_keys(
        *[read_if_set(secrets, name) for name in names], addresses=accounts
    )


def guarded_keys(
    keys: ModelKeys, secrets: SecretStore, *others: Secret | None
) -> Redaction:
    """Build the scrub of the keys and `others`, and what keeps your plan's tokens good.

    A new token is told to the scrub the moment there is one.
    """
    held = [each.get() for _, each in keys.items()]
    redaction = guarded(*_with_tokens(held), *others)
    keys.plan = chatgpt_plan(keys, secrets, redaction.add)
    return redaction


def _with_tokens(secrets: Sequence[Secret | None]) -> list[Secret]:
    # The sign-in to your ChatGPT plan is one item that holds two tokens.
    there = [secret for secret in secrets if secret is not None]
    inside = [
        token for one in there if one.name == CHATGPT.name for token in tokens_in(one)
    ]
    return [*there, *inside]


def chatgpt_plan(
    keys: ModelKeys, secrets: SecretStore, on_new_secret: Callable[[Secret], None]
) -> ChatGptPlan:
    """Build what keeps the sign-in to your ChatGPT plan good, held as a key is."""
    held = keys[CHATGPT.name]
    return ChatGptPlan(
        PlanParts(
            held=held.get,
            hold=held.put,
            store=secrets,
            http=httpx.AsyncClient(trust_env=False),
            clock=SystemClock(),
            # One for every instance, since they all use the one sign-in.
            lock_folder=str(Path.home() / ".lamplighter" / "chatgpt"),
            on_new_secret=on_new_secret,
            entropy=os.urandom,
        )
    )


def _guarded_all(secrets: SecretStore) -> Redaction:
    # The scrub of every secret the Keychain has, used by this command or not.
    names = (*SECRET_NAMES, OLD_GIT_TOKEN, *read_accounts(secrets))
    return guarded(*_with_tokens([read_if_set(secrets, name) for name in names]))


def _notices(config: Config, key_in_shell: bool) -> None:
    if key_in_shell:
        print(KEY_IN_SHELL, file=sys.stderr)
    notice = env_notice(Path(config.checkout))
    if notice is not None:
        print(notice, file=sys.stderr)


def guarded(*secrets: Secret | None) -> Redaction:
    """Build the scrub of the secrets, and scrub every log line and traceback with it.

    One handler goes on the root logger, so records that child loggers pass
    up are scrubbed too, and Python's last-resort handler, which has no
    formatter, is never used. Its formatter writes a line as that one did.
    """
    redaction = Redaction(tuple(s for s in secrets if s is not None), reached)
    handler = logging.StreamHandler()
    handler.setFormatter(ScrubbingFormatter(logging.Formatter(), redaction, "log"))
    logging.getLogger().addHandler(handler)
    sys.excepthook = scrubbing_excepthook(redaction, "traceback")
    return redaction


def reached(store: str, name: str) -> None:
    """Say that a secret's value reached a store and was replaced: a bug to find."""
    _log.warning("A secret's value (%s) reached the %s and was replaced.", name, store)
    print(hit_line(store, name), file=sys.stderr)


def open_web() -> WebAccess:
    """Give the web of a session that may reach it: any public page, and a search.

    The search needs no account and no key, so it works from the first
    start and beside any model, one on this Mac included.
    """
    version = CODE.version
    # A free service refuses past a limit it does not say, so a second one
    # stands behind the first.
    return system_web(SearchInTurn(ParallelSearch(version), KeenableSearch(version)))


def _link_reader() -> LinkReader:
    web = open_web()
    return LinkReader(SkillLinks(web.resolve, web.transport))


def builtin_tooling(
    config: Config, clock: Clock, web: WebAccess, work: SharedWorkFolder
) -> Callable[[BlobStore], Tooling]:
    """Build the built-in tools behind the wall, once their folders are made.

    `web` is how the web tools reach the web, or the closed access that
    reaches nothing. A job's check runs on the same work folder, behind
    the check's own wall. The copies, the tools and the undoer all reach
    the work folder through the one handle `work` shares, and the
    tooling's `close` closes it. Every tooling built on the same `work`
    shares that handle, so closing any of them closes it for all: a
    process closes them together, at its end, as it does their connectors.
    """
    checks_dir = str(Path(config.store.dir) / CHECKS_FOLDER)
    wall = check_wall(config, clock)

    def build(blobs: BlobStore) -> Tooling:
        tools = config.tools
        executor = SeatbeltExecutor(
            tools.work_dir, tools.scratch_dir, config.store.dir, config.protected, clock
        )
        skills = config.own.loadable()
        folder = work.opened()
        copies = FolderCopies(folder, blobs)
        built = BuiltinTools(
            tools,
            blobs,
            executor,
            clock,
            web,
            skills,
            work=folder,
            copies=copies,
            pdf_wall=pdf_wall(config),
            images=image_use(config, blobs),
        )
        undoer = BuiltinUndoer(folder, blobs)
        scratch = config.checks.scratch_dir
        check = ScriptCheck(checks_dir, tools.work_dir, scratch, wall, SystemIds())
        return Tooling(built, executor, undoer, check, close=work.close)

    return build


def tools_in_folders(
    config: Config, clock: Clock, web: WebAccess, blobs: BlobStore
) -> ToolsOn:
    """Build the file tools on a folder of this Mac you opened, for one call each.

    A search there runs behind a wall of the folder's own, since the work
    folder's wall is closed to the rest of your home folder. No command runs
    there, so nothing is copied before one.
    """
    walls: dict[str, SeatbeltExecutor] = {}

    @contextlib.contextmanager
    def tools_on(path: str) -> Generator[BuiltinTools]:
        tools = dataclasses.replace(config.tools, work_dir=path)
        if path not in walls:
            walls[path] = SeatbeltExecutor(
                path, tools.scratch_dir, config.store.dir, config.protected, clock
            )
        with handle_on(path) as folder:
            yield BuiltinTools(
                tools,
                blobs,
                walls[path],
                clock,
                web,
                work=folder,
                copies=None,
                pdf_wall=pdf_wall(config),
                images=image_use(config, blobs),
                never_searched=HIDDEN_NAMES,
            )

    return tools_on


def coding_build(
    config: Config,
    clock: Clock,
    connectors: "ProcessConnectors",
) -> CodingBuild | NoCoding:
    """Build the parts of coding sessions from `[code]`, or say why there are none.

    The git the settings name is asked for its version by the service, once,
    at its start: a git without the fix refuses every coding session. The
    tools in a copy have your connectors, as a config's tools do. Every
    fetch, push and list of your repositories signs in with one of your GitHub
    accounts: a copy's pushes with the one it was fetched with.
    """
    code = config.code
    if code is None:
        return NoCoding(NO_CODE_SETTINGS)
    rules = RepoMap(code, rules_of_repo)

    github = connectors.github(config)

    async def fetched(name: str) -> Mapping[str, str] | Failure:
        accounts = await github.accounts_for(name)
        if isinstance(accounts, Failure):
            return accounts
        got = await remote_with(code, github, accounts).fetch_for_copy(name)
        return got if isinstance(got, Failure) else accounts

    async def found_token(repo: str) -> Secret | Failure:
        accounts = await github.accounts_for(repo)
        if isinstance(accounts, Failure):
            return accounts
        return await github.token_for(accounts.get(repo))

    workspace = code_workspace(config, code, clock, fetched)
    runner = tests_runner(config, code, clock, workspace)

    def pushes(handle: WorkspaceHandle) -> Pushing | None:
        remote = remote_with(code, github, handle.accounts)
        return pushing_of(code, workspace, remote, rules, handle)

    # A review's pull request is fetched before there is a copy to ask.
    remote = code_remote(code, found_token)
    shown = copy_tooling(clock, open_web(), workspace, runner, rules, pushes)

    def joined(
        each: Config, blobs: BlobStore, handle: WorkspaceHandle
    ) -> CopyTooling | Failure:
        copy = shown(each, blobs, handle)
        if isinstance(copy, Failure):
            return copy
        return dataclasses.replace(
            copy, tooling=connectors.joined(each, blobs, copy.tooling)
        )

    return CodingBuild(
        workspace,
        rules,
        joined,
        functools.partial(git_problem, code.git),
        runner.clear_left,
        ReviewStartParts(remote, runner, RepoMap(code, lambda repo, _: repo.github)),
        RepoMap(code, lambda repo, _: repo.default_branch),
        runner,
        github,
    )


def pushing_of(
    code: CodeSettings,
    workspace: GitWorkspace,
    remote: GitRemote,
    rules: Mapping[str, TestRules],
    handle: WorkspaceHandle,
) -> Pushing | None:
    """Give where a coding copy's pushes go, or None for a copy with no push.

    A copy pushes each of its repositories that has a remote, by `[code]
    author`.
    """
    urls = remotes_of(code)
    places = tuple(
        PushPlace(repo, urls[repo], handle.workspace_id, handle.base, code.author)
        for repo in repos_in(handle.repo)
        if repo in urls
    )
    if not places:
        return None
    return Pushing(workspace, remote, rules[handle.repo], handle.repo, places)


def remotes_of(code: CodeSettings) -> Mapping[str, str]:
    """Give each repository's `https` address, for every one that has one."""
    return RepoMap(code, lambda repo, _: repo.remote)


def remote_with(
    code: CodeSettings, github: GitHubAccounts, accounts: Mapping[str, str]
) -> GitRemote:
    """Build the remote that reaches each repository with the account given for it."""
    return code_remote(code, lambda repo: github.token_for(accounts.get(repo)))


def code_remote(
    code: CodeSettings, token: Callable[[str], Awaitable[Secret | Failure]]
) -> GitRemote:
    """Build the remote of each repository that has one, signed in with `token`.

    It fetches into the stages under the copies' folder, which the
    workspace makes its copies from, running git as a copy's commands do.
    """
    return GitRemote(
        code.dir,
        remotes_of(code),
        code.git,
        copy_path(code),
        _token_helper(),
        token,
    )


def _token_helper() -> tuple[str, ...]:
    # The app's plain Python runs any script for anybody, so the program that
    # holds a sign-in is the one that runs Lamplighter's own code only.
    front = CODE.front_program()
    if front is None:
        return script_helper(sys.executable)
    return (str(front), "git-token")


def tests_runner(
    config: Config, code: CodeSettings, clock: Clock, workspace: GitWorkspace
) -> WallTestRunner:
    """Build the runner of the repositories' tests, each run behind a wall of its own.

    Its runs' folders are under the copies' folder, beside the copies,
    with their markers among the copies' walls. A run's id is random hex,
    which no copy's id is, so a run never takes a copy's marker. Each run's
    scratch, where its temp folder is, lies in `TESTS_SCRATCHES`, whose path
    is shorter than the temp folder macOS gives you: a test may serve a
    unix socket there, and the copies' folder may be too deep for the
    socket's path.
    """

    return WallTestRunner(
        code.dir,
        TESTS_SCRATCHES,
        workspace,
        tests_walls(config, clock),
        SeatbeltWallProcesses(clock),
        code.uv,
        code.git,
        copy_path(code),
        SystemIds(),
        clock,
    )


def tests_walls(config: Config, clock: Clock) -> TestsWalls:
    """Build each wall of a tests run, with loopback when its repository asks.

    The ports listened on are read again for each wall, as the Mac's
    services may have started or stopped since the last. The ports the
    settings name are the same for every config, so the service's own
    gives them for a run on any.
    """

    def walls(wall: CopyWall, loopback: bool) -> Executor:
        shut = (
            shut_ports(config, your_trace_port(config), listening_now)
            if loopback
            else None
        )
        return copy_executor(config, clock, wall, shut)

    return walls


def copy_tooling(
    clock: Clock,
    web: WebAccess,
    workspace: GitWorkspace,
    runner: TestRunner,
    rules: Mapping[str, TestRules],
    pushes: Callable[[WorkspaceHandle], Pushing | None],
) -> Callable[[Config, BlobStore, WorkspaceHandle], CopyTooling | Failure]:
    """Build the tools of a run in one copy, on the config it is given.

    The built-in tools work in the copy and its scratch folder in place of
    the work folder's, behind the copy's wall, and undo puts back the
    copy's paths. Beside them, `run_tests` runs the repository's tests on
    the copy's newest save, by the rules of the copy's repository, and
    `push_branch` pushes it where `pushes` says, when it says anywhere. A
    review's copy lists only the reads `review_tools` names.
    They all reach the copy through one handle, which closing them closes,
    and they are busy while a change of theirs is still being written.
    When the copy's folder cannot be opened, as when it is gone, or its
    repository is no longer in your settings, they are `unavailable`.
    """

    def build(
        config: Config, blobs: BlobStore, handle: WorkspaceHandle
    ) -> CopyTooling | Failure:
        tools = dataclasses.replace(
            config.tools, work_dir=handle.folder, scratch_dir=handle.scratch
        )
        # The settings are read as they are now, and you may have taken the
        # copy's repository out of them since the copy was made.
        rule = rules.get(handle.repo)
        if rule is None:
            return Failure(
                kind="unavailable",
                effect="none",
                message=(
                    f"The copy's repository, {handle.repo}, is no longer in your"
                    " settings."
                ),
                source="workspace",
            )
        # A fork's head runs nothing, so its copy never has the network.
        asks = rule.loopback and (handle.mode == "code" or handle.head_is_own)
        shut = (
            shut_ports(config, your_trace_port(config), listening_now) if asks else None
        )
        executor = copy_executor(config, clock, workspace.wall_of(handle), shut)
        skills = config.own.loadable()
        try:
            folder = open_work_folder(handle.folder)
        except OSError as error:
            return Failure(
                kind="unavailable",
                effect="none",
                message=f"The copy's folder cannot be opened: {error.strerror}.",
                source="workspace",
            )
        copies = FolderCopies(folder, blobs)
        built = BuiltinTools(
            tools,
            blobs,
            executor,
            clock,
            web,
            skills,
            work=folder,
            copies=copies,
            pdf_wall=pdf_wall(config),
            images=image_use(config, blobs),
        )
        undoer = BuiltinUndoer(folder, blobs)
        close = folder.close
        if handle.mode == "review":
            # A review reads its copy and changes nothing, so it lists no
            # tool that writes and runs no tests.
            reads = OnlyTools(built, review_tools(handle.head_is_own))
            return CopyTooling(
                Tooling(reads, executor, undoer), close, built.is_writing
            )
        tests = CodingTools(
            workspace,
            runner,
            handle.workspace_id,
            rule,
            config.tools.output_cap_chars,
            pushes(handle),
        )
        tooling = Tooling(JoinedTools(built, tests), executor, undoer)
        return CopyTooling(tooling, close, built.is_writing)

    return build


# The address the GitHub file shipped with the app gives, GitHub's own.
GITHUB_SERVER = "https://api.githubcopilot.com/mcp/"
# What Gmail's shipped file gives: Google's own address, and who signs you in.
GMAIL_SERVER = "https://gmailmcp.googleapis.com/mcp/v1self"
DRIVE_SERVER = "https://drivemcp.googleapis.com/mcp/v1self"
GOOGLE_SIGN_IN = "https://accounts.google.com"
CALENDAR_SERVER = "https://calendarmcp.googleapis.com/mcp/v1self"
SLACK_SERVER = "https://mcp.slack.com/mcp"
NOTION_SERVER = "https://mcp.notion.com/mcp"
NOTION_SIGN_IN = "https://mcp.notion.com"
# What asks each company whose sign-in it is, by the server and who signs you in.
_PERSON_AT = {
    (GMAIL_SERVER, GOOGLE_SIGN_IN): gmail_person,
    (CALENDAR_SERVER, GOOGLE_SIGN_IN): calendar_person,
    (SLACK_SERVER, "https://mcp.slack.com"): slack_person,
}


# Google's and Slack's own addresses, and no other: the tools beside each use
# its sign-in on that company's web API, so no other server's token may ever
# get there.
def extra_tools(url: str, blobs: BlobStore) -> ExtraTools | None:
    """Give the tools beside those of the server at this address, if it has any.

    `blobs` holds the files that a call may send.
    """
    known: Mapping[str, ExtraTools] = {
        GMAIL_SERVER: GmailTools(blobs),
        CALENDAR_SERVER: CalendarTools(),
        DRIVE_SERVER: DriveTools(blobs),
        SLACK_SERVER: SlackTools(),
    }
    return known.get(url)


class ProcessConnectors:
    """Your connectors, shared by every config's tools, and built again on a change.

    A chat or the service builds the tools of each config a run takes. The
    first config built starts the links to your servers, and every later
    one is given the same: one server never runs as two processes, a
    server held back stays held back for every config, and an undo goes
    over the sessions the runs used. Your servers come from your own
    folder, which is this Mac's and not a config's, so the first config's
    output cap is the one their files are read under.

    `swap` reads your folder again after you approved, switched or signed
    out of a connector, so the runs that start from then on are given the
    new links with no restart. Each swap is one more generation. The old
    links are closed at the swap; a run that began before it and calls
    one again opens it again, and the end closes it with the rest.

    The broker reads each sign-in from the Keychain when a call needs it,
    and `on_new_secret` hears of each before it is sent. An undo of a reminder
    goes to `reminders`, which no swap changes.
    """

    def __init__(
        self,
        secrets: SecretStore,
        on_new_secret: Callable[[Secret], None],
        reminders: Reminders | None = None,
    ) -> None:
        self._secrets = secrets
        self._on_new_secret = on_new_secret
        self._reminders = None if reminders is None else ReminderUndo(reminders)
        # The config the first tools were built on, whose limits a swap
        # reads your files under too.
        self._built_on: tuple[Config, BlobStore] | None = None
        self._now: _Generation | None = None
        self._before: list[_Generation] = []
        self._first_given = False
        self._compensator = CurrentCompensator(self._compensator_now)
        self._place_names = CurrentPlaceNames(self._place_names_now)

    def joined(self, config: Config, blobs: BlobStore, tooling: Tooling) -> Tooling:
        """Give `tooling` with the rows of every server that passed its checks.

        The images a server gives are kept in `blobs`, which is the one store
        of the process.
        """
        if self._now is None:
            self._built_on = (config, blobs)
            self._now = self._built(config, blobs)
        provider = self._now.provider
        connectors = self._given()
        if provider is None:
            return dataclasses.replace(tooling, connectors=connectors)
        return dataclasses.replace(
            tooling, tools=JoinedTools(tooling.tools, provider), connectors=connectors
        )

    def github(self, config: Config) -> GitHubAccounts:
        """Give your GitHub accounts, as they are at each call.

        They are the ones the chats' GitHub tools sign in with, so connecting
        one is enough for both.
        """

        def ids() -> tuple[str, ...]:
            ready = ready_servers(
                config.context.own_dir, config.store.dir, connector_limits(config)
            )
            return github_ids(ready)

        async def token(account: str) -> Secret | Failure:
            return await self._token_of(config, account)

        return GitHubAccounts(
            ids, lambda each: GitHubRepos(functools.partial(token, each)), token
        )

    async def _token_of(self, config: Config, server: str) -> Secret | Failure:
        if self._now is not None:
            return await _token_of(self._now.connectors, server)
        # Asked before any tools were built. No tool is called through
        # these, so no image comes to be kept.
        alone = self._built_keeping(config, _keep_none).connectors
        try:
            return await _token_of(alone, server)
        finally:
            await alone.close()

    async def swap(self) -> Connectors | None:
        """Build your connectors again from your folder.

        It gives the connectors as the next tools built hold them, or None
        when no tools were built yet: the first build reads the
        folder as it is then.
        """
        if self._now is None or self._built_on is None:
            return None
        old = self._now
        self._now = self._built(*self._built_on)
        self._before.append(old)
        await old.close_links()
        return self._given()

    def swaps(self) -> int:
        """Give how many times the connectors were built again."""
        return len(self._before)

    def _given(self) -> Connectors:
        # The connectors as one config's tools hold them. Only the first
        # tools given end the sessions of every generation, once, when the
        # chat or the service ends; any tools kill every generation's.
        assert self._now is not None
        now = self._now.connectors
        close = _closed_by_the_first if self._first_given else self._close_all
        self._first_given = True
        # Undo goes to the generation of the time it runs, as a run that
        # began before a swap undoes over the links of now.
        compensator = _undone_by(
            self._reminders, None if now.compensator is None else self._compensator
        )
        return dataclasses.replace(
            now,
            close=close,
            kill=self._kill_all,
            compensator=compensator,
            place_names=self._place_names,
        )

    def _place_names_now(self) -> PlaceNames | None:
        return None if self._now is None else self._now.connectors.place_names

    def _compensator_now(self) -> Compensator | None:
        return None if self._now is None else self._now.connectors.compensator

    async def _close_all(self) -> None:
        for generation in (*self._before, *(() if self._now is None else (self._now,))):
            await generation.connectors.close()

    def _kill_all(self) -> None:
        for generation in (*self._before, *(() if self._now is None else (self._now,))):
            generation.connectors.kill()

    def _built(self, config: Config, blobs: BlobStore) -> "_Generation":
        return self._built_keeping(config, image_keeper(config, blobs))

    def _built_keeping(self, config: Config, keep: KeepImage) -> "_Generation":
        ready = ready_servers(
            config.context.own_dir, config.store.dir, connector_limits(config)
        )
        if not ready.servers:
            return _Generation(None, Connectors(left_out=ready.left_out), _no_links)
        return _connectors_of(config, self._secrets, self._on_new_secret, ready, keep)


def _undone_by(
    reminders: Compensator | None, connectors: Compensator | None
) -> Compensator | None:
    if reminders is None:
        return connectors
    return JoinedCompensator({REMINDERS_SERVER: reminders}, connectors)


@dataclasses.dataclass(frozen=True)
class _Generation:
    # One build of your connectors: the tools on its links, what the tools
    # hold of them, and the close of its links alone, which leaves the
    # client of its sign-ins open for a run that still calls one.
    provider: ToolProvider | None
    connectors: Connectors
    close_links: Callable[[], Awaitable[None]]


async def _no_links() -> None:
    return None


async def _closed_by_the_first() -> None:
    return None


def github_ids(ready: ReadyServers) -> tuple[str, ...]:
    """Give the accounts of GitHub itself that any chat may use, the main one first.

    A file of yours that names another address is not GitHub's, whatever it
    calls itself, so its token is never sent there. An account only for kept
    chats is not said to the others to be there.
    """
    server = HttpServer("http", GITHUB_SERVER)
    theirs = [
        ready.accounts[each.name] for each in ready.servers if each.transport == server
    ]
    usable = (each for each in theirs if each.use != "private")
    # The ids of an app's accounts grow with each one added.
    ordered = sorted(usable, key=lambda each: (not each.main, len(each.id), each.id))
    return tuple(each.id for each in ordered)


async def _token_of(connectors: Connectors, server: str) -> Secret | Failure:
    if connectors.broker is None or server not in connectors.signed_in:
        return Failure(
            kind="needs_user",
            effect="none",
            message="Connect GitHub on the Connections page first.",
            source="connectors",
        )
    return await connectors.broker.token(server)


def is_google_s(server: ConnectorServer, address: str) -> bool:
    """Say whether a server is Google's own at this address, which may see its sign-in.

    A file of yours that signs in elsewhere is not, whatever its name.
    """
    return (
        server.transport == HttpServer("http", address)
        and isinstance(server.sign_in, OAuthSignIn)
        and server.sign_in.issuer == GOOGLE_SIGN_IN
    )


def _google_accounts(
    servers: Iterable[ConnectorServer], address: str
) -> frozenset[str]:
    return frozenset(each.name for each in servers if is_google_s(each, address))


def _connectors_of(
    config: Config,
    secrets: SecretStore,
    on_new_secret: Callable[[Secret], None],
    ready: ReadyServers,
    keep: KeepImage,
) -> _Generation:
    """Build the links of the ready servers, and the provider and compensator on them.

    Both share the links, so one server never runs as two processes.
    """
    # One client for every call of the process, as for the commands: no
    # proxy from the environment, and no redirect, sees a token.
    http = httpx.AsyncClient(trust_env=False, follow_redirects=False)
    clock = SystemClock()
    broker = OAuthBroker(
        {s.name: ServerSignIn(s.transport, s.sign_in) for s in ready.servers},
        secrets,
        clock,
        http,
        str(Path(config.store.dir) / "connectors"),
        on_new_secret,
    )
    held_back = HeldBackNotices()
    link_for = connector_link_for(config, held_back.say)
    links = {
        s.name: link_for(s.name, s.transport, s.sign_in, s.hashes, s.confirm)
        for s in ready.servers
    }

    async def close_links() -> None:
        # Together, since each local program may take seconds to end.
        async with asyncio.TaskGroup() as closing:
            for link in links.values():
                closing.create_task(link.close())

    async def close() -> None:
        try:
            await close_links()
        finally:
            await http.aclose()

    def kill() -> None:
        for link in links.values():
            link.kill_now()

    granted = granted_sets(ready.servers, ready.accounts, REACHES, ready.answers)
    connectors = Connectors(
        tuple(each for each in granted if not each.by_hand),
        ready.left_out,
        close,
        held_back,
        kill=kill,
        broker=broker,
        signed_in=frozenset(s.name for s in ready.servers if s.sign_in.kind != "none"),
        compensator=McpCompensator(ready.servers, links, broker, clock),
        place_names=McpPlaceNames(ready.servers, links, broker, clock),
        mailbox=GmailMailbox(broker.token, broker.renew, clock),
        sent_documents=GoogleDrive(broker.token, broker.renew),
        document_accounts=_google_accounts(ready.servers, DRIVE_SERVER),
        mail_accounts=_google_accounts(ready.servers, GMAIL_SERVER),
        by_hand=tuple(each for each in granted if each.by_hand),
    )
    provider: ToolProvider = McpToolProvider(ready.servers, links, broker, keep, clock)
    # The list is asked of GitHub itself, so an account that signs in elsewhere
    # never has its token sent there.
    for server in ready.servers:
        if server.transport == HttpServer("http", GITHUB_SERVER):
            token = functools.partial(broker.token, server.name)
            listing = RepoListing(server.name, GitHubRepos(token))
            provider = JoinedTools(provider, listing)
    return _Generation(provider, connectors, close_links)


@contextlib.contextmanager
def _undoer_on(folder: WorkFolder, blobs: BlobStore) -> Generator[Undoer]:
    # The undo command's undoer, whose handle closes as the command ends.
    try:
        yield BuiltinUndoer(folder, blobs)
    finally:
        folder.close()


def undo_parts(config: Config, secrets: SecretStore, redaction: Redaction) -> UndoParts:
    """Build the undo command on the SQLite store and the work folder's undoer.

    It reads no model key: every value it writes is made of values that
    were scrubbed when they were saved, and of the work folder's paths,
    which the tools saved the same way. A connector's token is read from
    `secrets` only when an undo calls its server, and `redaction` scrubs
    it from the store, the log and any traceback from then on.
    """
    clock, ids = SystemClock(), SystemIds()
    work_dir = config.tools.work_dir

    def open_stores(folder: Path) -> Stores | Failure:
        return sqlite_stores(folder, config, clock, redaction)

    def connectors() -> Connectors:
        ready = ready_servers(
            config.context.own_dir, config.store.dir, connector_limits(config)
        )
        found = _reminders(config, clock)
        reminders = None if found is None else ReminderUndo(found)
        if not ready.servers:
            return Connectors(
                left_out=ready.left_out, compensator=_undone_by(reminders, None)
            )
        # The undo makes no tool call, so the provider is left unused.
        built = _connectors_of(
            config, secrets, redaction.add, ready, _keep_none
        ).connectors
        return dataclasses.replace(
            built, compensator=_undone_by(reminders, built.compensator)
        )

    def undoer(blobs: BlobStore) -> contextlib.AbstractContextManager[Undoer] | Failure:
        try:
            folder = open_work_folder(work_dir)
        except OSError as error:
            message = (
                f"The work folder {work_dir} could not be opened: {error.strerror}."
            )
            return Failure(
                kind="invalid_input", effect="none", message=message, source="undo"
            )
        return _undoer_on(folder, blobs)

    return UndoParts(
        store_dir=Path(config.store.dir),
        open_stores=open_stores,
        undoer=undoer,
        connectors=connectors,
        clock=clock,
        ask=sys.stdin.readline,
        out=sys.stdout,
        errors=sys.stderr,
        ids=ids,
    )


def tool_entries(config: Config) -> tuple[ToolEntry, ...]:
    """List the built-in tools the settings and your own folder give.

    It is the list the tools give, without a wall or a store: the list
    does not depend on either.
    """
    return builtin_entries(config.tools, config.own.loadable(), any_sees(config.models))


def chat_parts(
    config: Config,
    place: Place,
    models: Callable[[Config], ModelSet],
    tooling: Callable[[Config, BlobStore], Tooling],
    sink: TraceSink,
    cursor: TraceCursor,
    reader: int,
    writer: TextIO,
    errors: TextIO,
    revision: str,
    readers: Callable[[Config], OpenChild | None],
    redaction: Redaction,
) -> ChatParts:
    """Build a chat on the SQLite store and a terminal that reads `reader`.

    The chat sends the spans of its log to `sink`, and keeps how far it got
    in `cursor`. Every run saves `revision` as the code that made it. The stores
    scrub the forms of `redaction` out of every value they save. A run on
    a stored config builds that config's models and tools with `models`
    and `tooling`, on this Mac's `place`.
    `readers` builds each config's reader tools, and gives None for a
    config with no browser.
    """
    clock = SystemClock()
    ids = SystemIds()

    def open_stores(folder: Path) -> Stores | Failure:
        return sqlite_stores(folder, config, clock, redaction)

    def terminal(session_id: str) -> TerminalChannel:
        return TerminalChannel(session_id, clock, ids, reader, writer)

    return ChatParts(
        models=models,
        tooling=tooling,
        clock=clock,
        ids=ids,
        open_stores=open_stores,
        terminal=terminal,
        writer=writer,
        errors=errors,
        sink=sink,
        cursor=cursor,
        code_revision=revision,
        rollout=rollout_ledger(config.store.dir),
        configs=config_store(config.store.dir),
        place=place,
        reader=readers,
        name_finder=AppleNameFinder(),
    )


# Each Docker command of a reader's start and close waits at most this long.
_DOCKER_SECONDS = 20
# An image is fetched once, and may be some hundreds of megabytes.
_PULL_SECONDS = 1_800
# The most a sign-in window stays open.
_SIGN_IN_SECONDS = 30 * 60


def _reader_place(
    config: Config, secrets: SecretStore, clock: Clock
) -> ReaderPlace | None:
    # The one place every browser of this process is started from, with
    # one Docker runner, one list of leftovers and one run token.
    if config.browser is None:
        return None
    return reader_place(config.browser, secrets, Path(config.store.dir), clock)


def reader_place(
    browser: BrowserSettings, secrets: SecretStore, store_dir: Path, clock: Clock
) -> ReaderPlace:
    """Give what every browser of this process starts with.

    The run token is new for each process, so the sweep of a later
    process with the same id knows these containers are not its own. The
    guard's lines of each browser go to `browser/<name>.jsonl` in the
    store's folder.
    """
    ids = SystemIds()
    logs = store_dir / "browser"
    return ReaderPlace(
        settings=browser,
        mode=Live(None, browser.refused_networks),
        docker=DockerRunner(browser.docker, str(Path.home()), clock, _DOCKER_SECONDS),
        leftovers=Leftovers(),
        clock=clock,
        ids=ids,
        owner=os.getpid(),
        token=ids.new_id(),
        client_version=CODE.version,
        log_path=lambda unique: logs / f"{unique}.jsonl",
        secrets=secrets,
    )


def reader_tools(place: ReaderPlace) -> OpenChild:
    """Give the builder of a reader's tools, for the site its start names.

    A reader of a site reaches only that site's hosts, and an open reader
    the public web. A site the settings no longer have, as when a child
    is carried on after the settings changed, gives a failure, which ends
    the child or answers its parent's call.
    """

    async def open_reader(start: ChildStart) -> OpenedChild | Failure:
        name = start.settings.get("site")
        site = next((s for s in place.settings.sites if s.name == name), None)
        if name is not None and site is None:
            return Failure(
                kind="invalid_input",
                effect="none",
                message=f"The settings have no site named {name}.",
                source="main",
            )
        hosts = None if site is None else site_hosts(site)
        mode = Live(hosts, place.settings.refused_networks)
        opener = browser_opener(dataclasses.replace(place, mode=mode), site)
        tools = BrowserTools(place.settings, site, opener, place.clock)
        return OpenedChild(tools, tools.close)

    return open_reader


def fixture_reader(place: ReaderPlace) -> OpenChild:
    """Give the builder of a trial's reader, which reads only the place's pages.

    A trial's reader names no site, since the trial offers none, so it
    loads no sign-in and the Keychain in the place is never read.
    """

    async def open_reader(start: ChildStart) -> OpenedChild:
        opener = browser_opener(place, None)
        tools = BrowserTools(place.settings, None, opener, place.clock)
        return OpenedChild(tools, tools.close)

    return open_reader


def _browser(args: argparse.Namespace, config: Config, secrets: SecretStore) -> int:
    if config.browser is None:
        said = "The settings have no [browser] section."
        print(said, file=sys.stderr)
        if args.json:
            sys.stdout.write(failed("bad_request", said))
        return 1
    parts = browser_parts(config.browser, secrets, SystemClock())
    if args.action == "pull":
        return browser_pull(parts)
    if args.action == "sites":
        return browser_sites(parts)
    if args.action == "sign-in" and args.json:
        return _site_sign_in_json(args.site, parts)
    if args.action == "sign-in":
        return browser_sign_in(args.site, parts)
    if args.action == "sign-out":
        return browser_sign_out(args.site, parts)
    return browser_sweep(parts)


def _site_sign_in_json(site: str, parts: BrowserParts) -> int:
    # As a connector's: one line of JSON out, the words for the log.
    told = dataclasses.replace(parts, out=sys.stderr, errors=sys.stderr)
    ended = browser_sign_in(site, told)
    sys.stdout.write(step_line(ended, told.refusals))
    return ended


def browser_parts(
    browser: BrowserSettings, secrets: SecretStore, clock: Clock
) -> BrowserParts:
    """Build what the browser commands need, for the browser of these settings.

    The sign-in window runs the Playwright pinned in this checkout's
    `browser/sign_in`, which `npm ci` installs there.
    """
    home = str(Path.home())
    cli = CODE.files / "browser" / "sign_in" / "node_modules" / "playwright" / "cli.js"
    return BrowserParts(
        settings=browser,
        secrets=secrets,
        pulling=DockerRunner(browser.docker, home, clock, _PULL_SECONDS),
        docker=DockerRunner(browser.docker, home, clock, _DOCKER_SECONDS),
        window=Window(browser.node, cli, home, _SIGN_IN_SECONDS),
        owner=os.getpid(),
        token=SystemIds().new_id(),
        out=sys.stdout,
        errors=sys.stderr,
    )


def config_readers(
    place: ReaderPlace | None,
) -> Callable[[Config], OpenChild | None]:
    """Give the builder of each config's reader tools, None for one with no browser.

    Every config's browsers start from the one place of this process, with
    its one Docker runner, list of leftovers and run token, and each with
    that config's own browser settings. A config has a browser only when
    these settings have one, so `place` is None only when no config has.
    """

    def readers(config: Config) -> OpenChild | None:
        if place is None or config.browser is None:
            return None
        return reader_tools(dataclasses.replace(place, settings=config.browser))

    return readers


def sweep_leftovers(place: ReaderPlace, errors: TextIO) -> None:
    """Remove what earlier processes' browsers left, and say what stays.

    It runs before any run starts, so nothing of this process exists yet.
    A leftover that stays does not stop the start: it is a stopped
    container or an empty network, and the next start tries again.
    """
    swept = asyncio.run(sweep_browsers(place.docker, place.owner, place.token))
    _say_leftovers(swept, errors)


async def sweep_before_trials(config: Config, errors: TextIO) -> None:
    """Remove what readers of ended trials left, for a config with a browser.

    A bench run runs it before each job: a trial's process killed with a
    reader open leaves the reader's network, and Docker has room for only
    some dozens. This process has no browser, so nothing of its own is
    removed.
    """
    if config.browser is None:
        return
    home = str(Path.home())
    docker = DockerRunner(config.browser.docker, home, SystemClock(), _DOCKER_SECONDS)
    swept = await sweep_browsers(docker, os.getpid(), SystemIds().new_id())
    _say_leftovers(swept, errors)


def _say_leftovers(swept: Swept, errors: TextIO) -> None:
    if swept.failed:
        errors.write(
            "The browser's leftovers could not all be removed:"
            f" {', '.join(swept.failed)}. The next start of chat, the service"
            " or a bench run tries again.\n"
        )


def sqlite_stores(
    folder: Path, config: Config, clock: Clock, redaction: Redaction
) -> Stores | Failure:
    """Open the store file and the blob folder in `folder`, and build the stores."""
    connection = open_database(folder / "state.db", STORE_TIMEOUT_S)
    if isinstance(connection, Failure):
        return connection
    return stores_on(connection, folder, config, clock, redaction)


def stores_on(
    connection: sqlite3.Connection,
    folder: Path,
    config: Config,
    clock: Clock,
    redaction: Redaction,
) -> Stores:
    """Build the stores on an open store file, with the blob folder in `folder`.

    The event log, inbox, ledger and blob store scrub the forms of
    `redaction` out of every value they save. A chat and a trial both build
    their stores here. The outbox holds only what the log or harness code
    gave it. Closing the stores closes the connection.
    """
    max_record_bytes = config.store.max_record_bytes
    blobs = FileBlobStore(folder / "blobs", clock, config.store.max_blob_bytes)
    return Stores(
        log=RedactingEventLog(
            SqliteEventLog(connection, UPCASTERS, max_record_bytes), redaction
        ),
        inbox=RedactingInbox(SqliteInbox(connection, max_record_bytes), redaction),
        outbox=SqliteOutbox(connection, clock, max_record_bytes),
        ledger=RedactingEffectLedger(
            SqliteEffectLedger(connection, clock, max_record_bytes), redaction
        ),
        blobs=RedactingBlobStore(blobs, redaction),
        memory=RedactingMemoryStore(FileMemoryStore(folder / "memory"), redaction),
        deleted=SqliteDeletedStore(connection),
        folders=SqliteFolderStore(connection),
        disk_folders=SqliteDiskFolderStore(connection),
        looks_secret=secret_rule(redaction),
        close=connection.close,
        changes_made=SqliteChangesMade(connection),
        files_here=SqliteFilesKeptHere(
            connection, config.tools.work_dir, config.tools.scratch_dir
        ),
    )


def act_store_on(
    connection: sqlite3.Connection, config: Config, clock: Clock, redaction: Redaction
) -> ActStore:
    """Build the store of the owner link's acts, which scrubs out `redaction`."""
    acts = SqliteActStore(connection, clock, config.store.max_record_bytes)
    return RedactingActStore(acts, redaction)


def operation_store_on(
    connection: sqlite3.Connection, config: Config, redaction: Redaction
) -> OperationStore:
    """Build the store of long work's rows, which scrubs out `redaction`."""
    operations = SqliteOperationStore(connection, config.store.max_record_bytes)
    return RedactingOperationStore(operations, redaction)


def artifact_stores_on(
    connection: sqlite3.Connection, config: Config, clock: Clock, redaction: Redaction
) -> ArtifactStores:
    """Build the stores of the artifacts, which scrub out `redaction`."""
    bare = bare_artifact_stores(connection, clock, config.store.max_record_bytes)
    return ArtifactStores(
        store=RedactingArtifactStore(bare.store, redaction),
        library=bare.library,
        comments=RedactingArtifactComments(bare.comments, redaction),
        sends=bare.sends,
    )


def bare_artifact_stores(
    connection: sqlite3.Connection, clock: Clock, max_record_bytes: int
) -> ArtifactStores:
    """Build the stores of the artifacts with no scrub, for one who only reads."""
    return ArtifactStores(
        store=SqliteArtifactStore(connection, clock, max_record_bytes),
        library=SqliteArtifactLibrary(connection),
        comments=SqliteArtifactComments(connection, clock, max_record_bytes),
        sends=SqliteArtifactSends(connection),
    )


def artifact_parts(
    stores: ArtifactStores,
    sheets: SheetForm,
    pages: PageLayouts,
    workbooks: WorkbookReader,
    words: WordReader,
    excel: ExcelMaker,
) -> ArtifactParts:
    """Give what a run makes artifacts with: the stores, and a form for each type.

    A deck and a page are checked as they are seen, so their forms wait in
    `pages` for the app.
    """
    breaks = PageBreaks()
    forms: tuple[ArtifactForm, ...] = (
        MarkdownDocuments(),
        sheets,
        WhiteboardForm(),
        SlidesForm(AppSlidesLayout(pages.measured)),
        PageForm(stores.library, AppPageTrial(pages.measured), breaks.of),
    )
    return ArtifactParts(
        stores.store,
        FollowingNumbers(stores.library, sheets.calculator, sheets.today),
        stores.comments,
        {each.type: each for each in forms},
        workbooks,
        words,
        excel,
        breaks,
    )


def secret_rule(redaction: Redaction) -> Callable[[str], str | None]:
    """Give the rule that keeps a secret out of memory: one in use, or its shape.

    The secret in use is the scan's to know, and core never holds a secret,
    so the two are joined here.
    """

    def looks_secret(text: str) -> str | None:
        if redaction.has_hit(text.encode("utf-8")):
            return "known_secret"
        return secret_shape(text)

    return looks_secret


def trial_store(
    folder: Path, config: Config, clock: Clock, redaction: Redaction
) -> TrialStore | Failure:
    """Open a new store for one trial in `folder`, and say how to export its session.

    The trial holds the connection, because the export reads it. Its memory
    store is new and empty, and closing the stores removes it, so a trial
    never reads the person's memory and keeps none of its own.
    """
    folder.mkdir(mode=0o700)
    connection = open_database(folder / "state.db", STORE_TIMEOUT_S)
    if isinstance(connection, Failure):
        return connection
    opened = stores_on(connection, folder, config, clock, redaction)
    memory_folder = folder / "memory"
    memory_folder.mkdir(mode=0o700)

    def close() -> None:
        opened.close()
        shutil.rmtree(memory_folder)

    stores = dataclasses.replace(opened, close=close)

    async def export(session_id: str, into: Path) -> int | Failure:
        made = await export_session(connection, stores.blobs, session_id, into, clock)
        return made if isinstance(made, Failure) else made.events

    return TrialStore(stores, export)


def trial_parts(key: Secret, revision: str) -> TrialParts:
    """Build the parts of a trial on the real stores, the container and the model.

    Web access is closed in a trial: every fetch gets the tool's own result
    for a name that cannot be found, and a reader reaches only the pages
    the trial gives it, through a guard that opens no connection. The
    stores scrub the key out of every value, as a chat's do. The bench's
    ledger file and run sets folder are protected in it, so the settings
    are read here too, and a file that cannot be read raises ValueError,
    as the trial's own copy does.
    """
    bench = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(bench, Failure):
        raise ValueError(bench.message)
    folder = Path(bench.dir)
    clock = SystemClock()
    redaction = Redaction((key,), reached)

    def executor(
        as_root: AsRoot, user: tuple[int, int], work: Path
    ) -> ContainerExecutor:
        return ContainerExecutor(as_root, user[0], user[1], work, SystemIds(), clock)

    def tools(config: Config, blobs: BlobStore, wall: Executor) -> Tooling:
        # No copy: a command's writes outside the work folder land in its
        # container, so a copy of the folder would not be whole.
        folder = open_work_folder(config.tools.work_dir)
        built = BuiltinTools(
            config.tools,
            blobs,
            wall,
            clock,
            closed_web(),
            config.own.loadable(),
            work=folder,
            copies=None,
            pdf_wall=pdf_wall(config),
            images=image_use(config, blobs),
        )
        return Tooling(built, wall, close=folder.close)

    def models(config: Config) -> ModelSet:
        return build_models(config, key, clock)

    def reader(browser: BrowserSettings, pages: Path, log: Path) -> OpenChild:
        # Every browser of the trial logs to its one file. Each line is
        # written whole and flushed at once to a file opened to append, so
        # two readers' lines do not mix.
        def log_path(unique: str) -> Path:
            return log

        place = dataclasses.replace(
            reader_place(browser, KeychainSecrets(), log.parent, clock),
            mode=Fixture(pages),
            log_path=log_path,
        )
        return fixture_reader(place)

    return TrialParts(
        clock=clock,
        ids=SystemIds(),
        code_revision=revision,
        open_store=lambda folder, config: trial_store(folder, config, clock, redaction),
        executor=executor,
        tools=tools,
        models=models,
        protected=(str(folder / "ledger.jsonl"), str(folder / "run_sets")),
        reader=reader,
        fakes=bench_fakes(),
        links=bench_links,
        python=IMAGE_PYTHON,
        test_runs=TESTS_RUNS,
        tests_user=TESTS_USER,
    )


def bench_fakes() -> BenchFakes:
    """Give where the bench's made-up connector servers are, run by this Python."""
    return BenchFakes(sys.executable, BENCH / "connectors", CONNECTOR_FILES)


async def _keep_none(data: bytes) -> ImagePart | Failure:
    # For a provider that is never called, or whose made-up servers give no
    # image.
    del data
    return Failure("unavailable", "none", "No image is kept here.", "app")


def bench_links(servers: tuple[ConnectorServer, ...], homes: Path) -> TrialLinks:
    """Reach a trial's made-up servers, each run unwalled from its folder in `homes`.

    The made-up server is this repo's own code, as the bench is, and every
    one has no sign-in, so the broker is never asked for a token.
    """
    version = CODE.version
    clock = SystemClock()
    links = {
        server.name: ServerLink(
            server.name,
            server.hashes,
            _bench_start(server, homes),
            clock,
            # Its live tools are read from the same file as the approved
            # ones, so none is ever held back.
            lambda name, text: None,
            version,
            server.confirm,
        )
        for server in servers
    }

    async def ready() -> str | None:
        for server in servers:
            opened = await links[server.name].ready(None, server.timeout_seconds)
            if isinstance(opened, SessionFailure | Failure):
                return f"The made-up {server.name} server: {opened.message}"
        return None

    async def close() -> None:
        for link in links.values():
            await link.close()

    provider = McpToolProvider(servers, links, FakeBroker({}), _keep_none, clock)
    return TrialLinks(provider, ready, close)


def _bench_start(
    server: ConnectorServer, homes: Path
) -> Callable[[Secret | None], Awaitable[StdioTransport | SessionFailure | Failure]]:
    launcher = Launcher(
        server.name,
        cast(StdioServer, server.transport),
        server.sign_in,
        str(homes),
        lambda program, folder: (),
    )
    return launcher.start


def _models(args: argparse.Namespace) -> int:
    if args.action == "bakeoff":
        return _bakeoff(args)
    if args.action == "weights-hash":
        return _printed(weights_hash(args.path))
    if args.action == "add":
        return _add_model_file(args.file)
    if args.action == "fetch":
        return _fetch(args)
    if args.action == "field":
        config = load_config(args.settings or args.config)
        return _printed(entry_field(config.models, args.name, args.field))
    config = load_config(args.list_settings or args.config)
    # Listing calls no model, so the hosted clients need no key.
    models = build_models(config, None, SystemClock())

    async def listed() -> None:
        try:
            await list_models(config, models.health, sys.stdout)
        finally:
            await models.close()

    asyncio.run(listed())
    return 0


def _exit_through(number: int, frame: object) -> None:
    # The app's "Cancel" ends the command with a signal. As an exit it leaves
    # through the copy under way, which removes what it wrote.
    del number, frame
    sys.exit(1)


def _add_model_file(file: Path) -> int:
    signal.signal(signal.SIGTERM, _exit_through)
    parts = FileAddParts(
        folder=_downloads_folder(),
        link=os.link,
        free_bytes=_free_bytes,
        memory_bytes=physical_memory(),
        out=sys.stdout,
        say=functools.partial(print, file=sys.stderr),
    )
    return add_model_file(parts, file)


def _fetch(args: argparse.Namespace) -> int:
    entries = load_config(args.settings or args.config).models
    parts = FetchParts(
        http=_download_client,
        clock=SystemClock(),
        home=Path.home(),
        free_bytes=_free_bytes,
        memory_bytes=physical_memory(),
        memory_limit=_memory_limit,
        out=sys.stdout,
    )
    chosen = plan if args.plan else fetch
    return asyncio.run(chosen(parts, entries, args.name))


def _memory_limit() -> int | Failure:
    rule = rule_in(CODE.files)
    return rule if isinstance(rule, Failure) else rule.memory_limit_bytes


def _screen(args: argparse.Namespace) -> int:
    # Only the survey and a dataset's build read the Keychain, for the
    # scan. They and the sweep open your store read only, and no model is
    # called.
    home = Path(os.path.expanduser(SCREEN_HOME))
    parts = ScreenParts(
        home=home,
        user_home=str(Path.home()),
        repo=CODE.files,
        path=os.environ.get("PATH", "/usr/bin:/bin"),
        run_uv=run_uv,
        run_python=run_python,
        open_survey=lambda: open_survey(args.config, home),
        open_mark=lambda: open_mark(home),
        open_dataset=lambda: open_dataset(args.config, home),
        open_fit=lambda: open_fit(home),
        open_test=lambda: open_test(home),
        read_screens=lambda: read_screens(args.config),
        open_forget=lambda: open_forget(args.config, home),
        read_adapters=lambda: read_adapters(home),
        sweep=lambda: asyncio.run(
            sweep_datasets(lambda: sweep_store(args.config), home)
        ),
        clock=SystemClock(),
        out=sys.stdout,
        errors=sys.stderr,
    )
    return screen_command(args, parts)


def screen_sources(
    config_path: Path,
) -> tuple[InputSources, Callable[[], None]] | Failure:
    """Open what the screen's dataset reads: your store, the bench, and the scan.

    The scan holds every secret of the Keychain, as the store's own scan
    does, so a result that holds one is never counted for a dataset. The
    secrets never leave this process.
    """
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return settings
    secrets = KeychainSecrets()
    key = secrets.get(KEY_NAME)
    if isinstance(key, Failure):
        return dataclasses.replace(key, message=key_refusal(key, KEY_NAME))
    scan = _guarded_all(secrets)
    opened = survey_log(load_config(config_path))
    if isinstance(opened, Failure):
        return opened
    log, close = opened
    bench = Path(settings.dir)
    sources = InputSources(
        log=log,
        ledger=FileLedger(bench / "ledger.jsonl"),
        jobs=harbor_jobs(bench),
        repo=CODE.files,
        has_secret=lambda text: scan.has_hit(text.encode("utf-8")),
    )
    return sources, close


def open_survey(
    config_path: Path, home: Path
) -> tuple[SurveyParts, Callable[[], None]] | Failure:
    """Open what the screen's survey reads, and the training port's server."""
    opened = screen_sources(config_path)
    if isinstance(opened, Failure):
        return opened
    sources, close = opened
    clock = SystemClock()
    parts = SurveyParts(
        sources=sources,
        job_file=BENCH / "screen" / "job.toml",
        home=home,
        server=server_start(home, "training-server.log", clock),
        clock=clock,
        out=sys.stdout,
    )
    return parts, close


def open_dataset(
    config_path: Path, home: Path
) -> tuple[DatasetParts, Callable[[], None]] | Failure:
    """Open what a dataset build reads, and the ledger its row goes to."""
    opened = screen_sources(config_path)
    if isinstance(opened, Failure):
        return opened
    sources, close = opened
    parts = DatasetParts(
        sources=sources,
        repo=CODE.files,
        home=home,
        revision=CODE.revision(),
        store=dataset_store_name(load_config(config_path)),
        clock=SystemClock(),
        ids=SystemIds(),
        out=sys.stdout,
    )
    return parts, close


def open_fit(home: Path) -> FitParts | Failure:
    """Open what a fit runs with, and the bench's ledger its rows go to."""
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return settings
    run = RunParts(
        home=home,
        scripts=CODE.files / "models" / "screen",
        user_home=str(Path.home()),
        run_python=run_python,
        clock=SystemClock(),
    )
    return FitParts(
        run=run,
        ledger=FileLedger(Path(settings.dir) / "ledger.jsonl"),
        revision=CODE.revision(),
        ids=SystemIds(),
        out=sys.stdout,
    )


def open_forget(settings: Path, home: Path) -> ForgetParts | Failure:
    """Open what a forget reads: the rollout, its configs and the bench's ledger."""
    bench = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(bench, Failure):
        return bench
    place = read_place(settings)
    return ForgetParts(
        home=home,
        rollout=rollout_ledger(place.store.dir),
        configs=config_store(place.store.dir),
        ledger=FileLedger(Path(bench.dir) / "ledger.jsonl"),
        out=sys.stdout,
    )


def read_adapters(home: Path) -> tuple[KeptAdapter, ...] | Failure:
    """Give each kept adapter, with its test and decision from the bench's ledger."""
    bench = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(bench, Failure):
        return bench
    ledger = FileLedger(Path(bench.dir) / "ledger.jsonl")
    return asyncio.run(kept_adapters(home, ledger))


def viewer_restart(config: Config) -> Callable[[], Awaitable[None]] | None:
    """Build what starts your trace viewer's agent again, or None for the trial's.

    The trial shares your viewer, so its service never starts it again.
    """
    if config.service.instance != "main":
        return None
    uid = os.getuid()

    async def restart() -> None:
        # A kill waits for the viewer to stop, so it runs off the loop.
        line = kickstart_line(uid, unit("main", "phoenix"))
        ran = await asyncio.to_thread(run_program, line, None, BOOTOUT_S)
        if ran.status != 0:
            # The health watch tells you once the viewer stays down on its
            # new port; the log says why it was not started.
            _log.warning("The trace viewer did not start again: %s", ran.output)

    return restart


def screen_agents(settings: Path, place: Place) -> ScreenAgents:
    """Build what keeps the screen's launchd agents serving the configs in use."""
    rollout = rollout_ledger(place.store.dir)
    configs = config_store(place.store.dir)
    uid = os.getuid()

    async def kickstart(agent: str) -> Ran:
        # A kill waits for the server to stop, which may take launchd's
        # exit time, so it runs off the loop.
        line = kickstart_line(uid, agent)
        return await asyncio.to_thread(run_program, line, None, BOOTOUT_S)

    # A model added while the service runs is in the settings and not in `place`.
    return ScreenAgents(
        lambda: served_screens(
            rollout, configs, with_servers(place, servers_now(settings))
        ),
        kickstart,
    )


def screen_sweep(settings: Path, clock: Clock) -> DailySweep:
    """Build the service's daily sweep of the screen's datasets."""
    home = Path(os.path.expanduser(SCREEN_HOME))
    return DailySweep(
        home, lambda: sweep_datasets(lambda: sweep_store(settings), home), clock
    )


def file_sweep(config: Config, clock: Clock) -> FileSweep:
    """Build the service's removal of the saved files that no chat uses."""
    folder = Path(config.store.dir)
    blobs = FileBlobStore(folder / "blobs", clock, config.store.max_blob_bytes)

    # It reads every row, which takes seconds in a large store, so it runs
    # off the loop.
    async def swept(deleted: Set[str]) -> bool | Failure:
        return await asyncio.to_thread(_files_swept, folder, blobs, deleted)

    return FileSweep(swept, clock)


def _files_swept(
    folder: Path, blobs: FileBlobStore, deleted: Set[str]
) -> bool | Failure:
    # A connection serves one thread, so this one opens its own.
    connection = open_read_only(folder / "state.db", STORE_TIMEOUT_S)
    if isinstance(connection, Failure):
        return connection
    with contextlib.closing(connection):
        running = sessions_running(connection)
        if isinstance(running, Failure):
            return running
        if running:
            return False
        # An image added to a message not sent yet is named by no row.
        lately = blobs.put_within(_UNSENT_KEPT_S)
        if isinstance(lately, Failure):
            return lately
        removed = asyncio.run(_sweep(connection, blobs, lately - deleted))
    return removed if isinstance(removed, Failure) else True


def read_screens(settings: Path) -> Screens | Failure:
    """Give the screens of the active config and the candidate in rollout."""
    place = read_place(settings)
    rollout = rollout_ledger(place.store.dir)
    return asyncio.run(served_screens(rollout, config_store(place.store.dir), place))


def open_test(home: Path) -> ScreenTestParts | Failure:
    """Open what a test scores with, and the bench's ledger its row goes to."""
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return settings
    clock = SystemClock()
    return ScreenTestParts(
        home=home,
        server=server_start(home, "training-server.log", clock),
        ledger=FileLedger(Path(settings.dir) / "ledger.jsonl"),
        revision=CODE.revision(),
        clock=clock,
        ids=SystemIds(),
        out=sys.stdout,
    )


def open_mark(home: Path) -> MarkParts | Failure:
    """Open what a mark reads and writes: the checkout and the bench's ledger."""
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return settings
    return MarkParts(
        repo=CODE.files,
        home=home,
        ledger=FileLedger(Path(settings.dir) / "ledger.jsonl"),
        revision=CODE.revision(),
        clock=SystemClock(),
        ids=SystemIds(),
    )


def sweep_store(config_path: Path) -> SweptStore | Failure:
    """Give your store to read only, for the sweep, or refuse a missing store.

    The sweep opens it only when there are datasets to check, so a store
    that is not there is a wrong config, never a store with no sessions:
    read as empty, it would delete every dataset.
    """
    config = load_config(config_path)
    database = Path(config.store.dir) / "state.db"
    if not database.is_file():
        message = f"No store is at {database}, so no dataset can be checked against it."
        return Failure("unavailable", "none", message, "screen sweep")
    opened = survey_log(config)
    if isinstance(opened, Failure):
        return opened
    log, close = opened
    return SweptStore(log, dataset_store_name(config), close)


def dataset_store_name(config: Config) -> str:
    """Give the store's folder, as a dataset names the store it read.

    The settings give it whole already, `~` and links resolved, so the
    build and the sweep name one store alike.
    """
    return config.store.dir


def survey_log(config: Config) -> tuple[EventLog, Callable[[], None]] | Failure:
    """Give your store's log, opened to read only, and how to close it.

    With no store, the log is empty. A store at a layout other than this
    code's is refused, not brought up to date.
    """
    database = Path(config.store.dir) / "state.db"
    limit = config.store.max_record_bytes
    if not database.is_file():
        # With no store there are no results of yours, and none is made.
        return InMemoryEventLog(UPCASTERS, limit), lambda: None
    # Read only and without the store's lock, beside the service, so the
    # survey changes nothing of it, not even its layout.
    connection = open_read_only(database, STORE_TIMEOUT_S)
    if isinstance(connection, Failure):
        return connection
    return SqliteEventLog(connection, UPCASTERS, limit), connection.close


def server_start(home: Path, log_name: str, clock: Clock) -> ServerStart:
    """Give how a command serves a base for its work, with output to `log_name`."""
    return ServerStart(
        script=CODE.files / "scripts" / "screen_server.sh",
        server_dir=str(home / "env"),
        log=home / "logs" / log_name,
        listener=port_listener,
        screen_on=lambda served, port, concurrency: port_screen(
            home, served, port, concurrency, clock
        ),
    )


@contextlib.asynccontextmanager
async def port_screen(
    home: Path, served: Served, port: int, concurrency: int, clock: Clock
) -> AsyncGenerator[Screen]:
    """Give a screen that sends to one port alone, for the base served."""
    spec = ScreenServerSpec(
        screen_home=str(home),
        server_dir=str(home / "env"),
        weights_sha256=served.weights_sha256,
        adapter_sha256=served.adapter_sha256,
        yes_token_id=served.yes_token_id,
        concurrency=concurrency,
        ports=(port,),
    )
    screen = MlxScreen(spec, port_owner, clock)
    try:
        yield screen
    finally:
        await screen.aclose()


def _bakeoff(args: argparse.Namespace) -> int:
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return _failed(settings)
    version = harbor_version(BENCH / "harbor" / "uv.lock")
    if isinstance(version, Failure):
        return _failed(version)
    parts = measure_parts(settings, version, KeychainSecrets())
    return asyncio.run(bakeoff_command(parts, args))


def measure_parts(
    settings: BenchSettings, version: str, secrets: SecretStore
) -> MeasureParts:
    """Build the bake-off on the bench, the stores, this Mac's servers and its kernel.

    No model off this Mac is called, so the clients need no key. The
    bake-off's own client reads no proxy setting, so it reaches only the
    server on 127.0.0.1, and it waits up to ten minutes for a long prompt.
    """
    clock = SystemClock()

    def open_log(config: Config) -> tuple[EventLog, Callable[[], None]] | Failure:
        folder = Path(config.store.dir)
        # With no store there is no chat to capture, and none is made.
        if not (folder / "state.db").is_file():
            empty = InMemoryEventLog(UPCASTERS, config.store.max_record_bytes)
            return empty, lambda: None
        # It only reads the log, and no key is in this process to scrub.
        stores = sqlite_stores(folder, config, clock, Redaction((), reached))
        return stores if isinstance(stores, Failure) else (stores.log, stores.close)

    bakeoff = BakeoffParts(
        bench=bench_parts(settings, version, secrets),
        models=lambda config: build_models(config, None, clock),
        chat_ids=lambda config: chat_config_ids(config, clock),
        chat_rebuild=chat_rebuild,
        trial_rebuild=trial_rebuild,
        open_log=open_log,
    )
    return MeasureParts(
        bakeoff=bakeoff,
        http=lambda: httpx.AsyncClient(trust_env=False, timeout=600.0),
        footprint=server_footprint,
        pressure=pressure_level,
        keep_awake=keep_awake,
    )


def chat_config_ids(config: Config, clock: Clock) -> frozenset[str] | Failure:
    """Give the config ids a chat with no connector sets saves, kept on this Mac or not.

    The tools are built as `chat` builds them, with blobs in memory, only
    to be listed and hashed. A chat granted connector sets saves another
    id, so the bake-off passes over its runs, counted in
    `runs_passed_over`: `chat_rebuild` lists none of their tools, and those
    tools change with each review. It passes over a run that can make
    artifacts in the same way. The tools' folders are made first, as
    `chat` makes them, because the tools open the work folder when they
    are built.
    """
    refused = make_tool_folders(config.tools)
    if refused is not None:
        return Failure(
            kind="invalid_input", effect="none", message=refused, source="settings"
        )
    found: set[str] = set()
    with contextlib.closing(SharedWorkFolder(config.tools.work_dir)) as work:
        blobs = InMemoryBlobStore(config.store.max_blob_bytes)
        tooling = builtin_tooling(config, clock, open_web(), work)(blobs)
        for kept_here in (False, True):
            spec = asking_run_spec(run_spec(config, tooling, "", kept_here))
            found.add(spec.config_id)
    return frozenset(found)


def chat_rebuild(config: Config) -> Rebuild:
    """Give what a chat's request takes from the settings beside its messages."""
    trial = trial_rebuild(config)
    entries = with_asking(_listed_entries(config))
    return dataclasses.replace(
        trial,
        system_texts=with_asking_rule(trial.system_texts),
        tools=_specs(config, entries),
    )


def _listed_entries(config: Config) -> tuple[ToolEntry, ...]:
    offers = offers_of(config.sub_runs, config.browser, config.models)
    return run_tools(
        tool_entries(config),
        config.memory,
        offers.kinds,
        config.tools.output_cap_chars,
        offers.site_names,
    )


def _specs(config: Config, entries: tuple[ToolEntry, ...]) -> tuple[ToolSpec, ...]:
    own = dict(config.own.tool_descriptions)
    return tuple(entry.spec for entry in described(entries, own))


def trial_rebuild(config: Config) -> Rebuild:
    """Give the same for a trial of the bench, which has nobody to ask."""
    run = config.run
    return Rebuild(
        system_texts=texts_for_any_model(
            front_texts(run.system, config.own.instructions, config.own.index())
        ),
        tools=_specs(config, _listed_entries(config)),
        max_output=run.model_max_output,
        deadline_ms=run.model_deadline_ms,
        retries=run.model_retries,
    )


def _printed(answer: str | Failure) -> int:
    if isinstance(answer, Failure):
        return _failed(answer)
    print(answer)
    return 0


def _bench(args: argparse.Namespace) -> int:
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return _failed(settings)
    version = harbor_version(BENCH / "harbor" / "uv.lock")
    if isinstance(version, Failure):
        return _failed(version)
    parts = bench_parts(settings, version, KeychainSecrets())
    return asyncio.run(bench_command(parts, args, args.config))


def _checks(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return _failed(settings)
    return asyncio.run(checks_command(check_parts(config, settings), args))


def _audit(args: argparse.Namespace) -> int:
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return _failed(settings)
    # Labels go in the bench's ledger, beside the planted rows, and the
    # ledger is read under a lock in its folder, which is made here as the
    # bench's own command makes it.
    folder = Path(settings.dir)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    ledger = FileLedger(folder / "ledger.jsonl")
    if args.action == "report":
        parts = AuditParts(ledger, SystemClock(), sys.stdout, sys.stderr)
        return asyncio.run(audit_report(parts))
    return _label(load_config(args.config), ledger)


def _bench_book() -> BenchBook | Failure:
    # The bench's book, which the audit's labels are kept in, for the
    # owner link. The settings loaded once already, as a config's load
    # reads them to keep the bench's folder out of a tool's reach, so a
    # failure here is a file changed since. The folder is made as the
    # bench's own command makes it, so a first read finds an empty book.
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return settings
    folder = Path(settings.dir)
    ledger = BenchBook(FileLedger(folder / "ledger.jsonl"))
    if CODE.build is not None:
        # An installed app has no bench, so it makes no folder for one.
        return ledger
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError as error:
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"The bench's folder {folder} could not be made: {error.strerror}.",
            source="audit",
        )
    return ledger


def _label(config: Config, ledger: FileLedger) -> int:
    # Read only and without the store's lock, beside the service. It reads
    # no key: every value was scrubbed of it when it was saved.
    store = Path(config.store.dir)
    connection = open_read_only(store / "state.db", STORE_TIMEOUT_S)
    if isinstance(connection, Failure):
        return _failed(connection)
    clock = SystemClock()
    limit = config.store.max_record_bytes
    parts = LabelParts(
        log=SqliteEventLog(connection, UPCASTERS, limit),
        effects=SqliteEffectLedger(connection, clock, limit),
        store_dir=store,
        ledger=ledger,
        clock=clock,
        ids=SystemIds(),
        root=CODE.files,
        ask=sys.stdin.readline,
        out=sys.stdout,
        errors=sys.stderr,
    )
    try:
        return asyncio.run(label_runs(parts))
    finally:
        connection.close()


def _offers(config: Config) -> int:
    # Beside the service and read only, as the audit is.
    store = Path(config.store.dir)
    connection = open_read_only(store / "state.db", STORE_TIMEOUT_S)
    if isinstance(connection, Failure):
        return _failed(connection)
    try:
        return asyncio.run(_offers_marked(config, store, connection))
    finally:
        connection.close()


async def _offers_marked(
    config: Config, store: Path, connection: sqlite3.Connection
) -> int:
    around = await _around_chats(config, store, connection)
    if isinstance(around, Failure):
        return _failed(around)
    owner = read_owner(store)
    clock = SystemClock()
    # With no key, the set holds no model that is not on this Mac.
    models = build_models(config, None, clock)
    try:
        model = await model_on_this_mac(config, models, service_holds(store))
        if isinstance(model, Failure):
            return _failed(model)
        parts = OfferParts(
            log=SqliteEventLog(connection, UPCASTERS, config.store.max_record_bytes),
            book=offer_book(store),
            around=around,
            # An owner file that does not read is taken as the defaults, as
            # the service takes it.
            zone=told_zone(Owner() if isinstance(owner, Failure) else owner),
            clock=clock,
            model=model,
            ask=sys.stdin.readline,
            out=sys.stdout,
            errors=sys.stderr,
        )
        return await mark_offers(parts)
    finally:
        await models.close()


async def _around_chats(
    config: Config, store: Path, connection: sqlite3.Connection
) -> Around | Failure:
    jobs = await known_jobs(SqliteJobStore(connection))
    if isinstance(jobs, Failure):
        return jobs
    facts = await FileMemoryStore(store / "memory").items()
    if isinstance(facts, Failure):
        return facts
    ready = ready_servers(
        config.context.own_dir, config.store.dir, connector_limits(config)
    )
    # Said, since a fact or an account left out can lead to a wrong offer.
    for line in (*facts.skipped, *ready.left_out):
        print(f"Left out: {line}", file=sys.stderr)
    connected = tuple({server.service for server in ready.servers})
    return Around(jobs, facts.items, connected)


# The commands that read no key, and open no store database or only read
# one. Each loads the settings it needs itself.
def _reader(args: argparse.Namespace) -> int:
    # The app reads the first line on standard output as data. The reader
    # takes no lock and reads no key: every value was scrubbed when saved.
    config = load_config(args.config)
    store = Path(config.store.dir)
    if service_holds(store):
        sys.stdout.write(failed(STORE_IN_USE, STORE_IN_USE_TEXT))
        return 1
    connection = open_read_only(store / "state.db", STORE_TIMEOUT_S)
    if isinstance(connection, Failure):
        sys.stdout.write(failed(STORE_UNREADABLE, connection.message))
        return 1
    try:
        return asyncio.run(
            _read_until_closed(args.socket, args.config, config, connection)
        )
    finally:
        connection.close()


async def _read_until_closed(
    path: Path, settings: Path, config: Config, connection: sqlite3.Connection
) -> int:
    clock, limit = SystemClock(), config.store.max_record_bytes
    stores = LinkStores(
        log=SqliteEventLog(connection, UPCASTERS, limit),
        inbox=SqliteInbox(connection, limit),
        outbox=SqliteOutbox(connection, clock, limit),
        jobs=SqliteJobLedger(connection),
        operations=SqliteOperationStore(connection, limit),
        artifacts=bare_artifact_stores(connection, clock, limit),
        connection=connection,
    )
    folder = Path(config.store.dir)
    owner = read_owner(folder)
    revision = CODE.revision()
    # Both files are only read here: a read of either makes nothing.
    rollout = rollout_ledger(config.store.dir)
    facts = ReaderFacts(
        # An owner file that does not read is taken as the defaults, as the
        # service takes it.
        owner=Owner() if isinstance(owner, Failure) else owner,
        day_caps=config.service.day_caps,
        code_revision=revision,
        other_version=other_version(config.service.instance),
        trace_setting=config.traces.phoenix_url,
        log=log_shown(config.service.instance),
        versions=functools.partial(versions_shown, settings, rollout),
    )
    book = _bench_book()
    if isinstance(book, Failure):
        sys.stdout.write(failed(STORE_UNREADABLE, book.message))
        return 1
    # The reader reads the loop where the service would. It refuses every
    # act, so it never tries a candidate and never reads the key. It reads
    # whether each site's sign-in is kept, as the service does.
    keychain = KeychainSecrets()
    loop = loop_built(settings, config, clock, keychain)
    # It reads the connectors as the service does, and lists a server's
    # tools when asked. A sign-in it reads is never logged.
    connectors = connector_sources(config, keychain, lambda secret: None)
    # It finds a run's trace as the service does: how far spans were sent,
    # and whether the viewer holds the trace.
    traces = TraceParts(trace_cursor(config), _phoenix_viewer(config))
    agents = _launch_agents(config)
    # It lists the connection points as the service does.
    place = _self_test_place()
    # It reads the audit's labels from the bench's book, as the service does.
    built = OwnParts(
        [
            loop,
            SiteSecrets(keychain),
            connectors,
            traces,
            agents,
            place,
            book,
            # A sheet can be read while the service is down too.
            sheet_source(config),
            # Its diagrams wait for the service, since only the app places them.
            _word_source(None),
        ]
    )
    sources = WireSources(
        config,
        settings,
        folder,
        clock,
        revision,
        stores,
        configs=config_store(config.store.dir),
        rollout=rollout,
        service=None,
        built=built,
        bench_ledger=_bench_ledger(config),
    )
    link = await reader_link(stores, facts, clock, wired(WIRES, sources))
    if isinstance(link, Failure):
        sys.stdout.write(failed(STORE_UNREADABLE, link.message))
        return 1
    socket = OwnerSocketServer(path, clock, os.getuid(), link.connect)
    return await serve_reader(
        socket, path, sys.stdout, input_closed(sys.stdin.fileno())
    )


def _erase(args: argparse.Namespace) -> int:
    # A clone shares its store and its sign-ins with an installed app, and its
    # owner works on it.
    if CODE.build is None:
        print(IN_A_CLONE, file=sys.stderr)
        return 1
    if not args.delete_everything:
        print(NOT_ASKED, file=sys.stderr)
        return 1
    place = Erasing(Path.home(), KeychainSecrets(), args.config)
    return erase(place, sys.stdout, sys.stderr)


_NO_KEY_NO_STORE: dict[str, Callable[[argparse.Namespace], int]] = {
    "erase": _erase,
    "reader": _reader,
    "models": _models,
    "screen": _screen,
    "checks": _checks,
    "audit": _audit,
}


def check_parts(config: Config, settings: BenchSettings) -> CheckParts:
    """Build the checks command on the store's checks and the bench's ledger.

    A planted row goes in the bench's ledger, beside the experiments, so
    the bench folder is made here as the bench's own command makes it.
    """
    folder = Path(settings.dir)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    clock = SystemClock()
    ids = SystemIds()
    running = check_running(config, clock, ids)
    checks_dir = Path(config.store.dir) / CHECKS_FOLDER
    return CheckParts(
        checks_dir=checks_dir,
        store_dir=Path(config.store.dir),
        scratch_dir=running.scratch_dir,
        check_in=lambda work: running.check_in(checks_dir, work),
        ledger=FileLedger(folder / "ledger.jsonl"),
        clock=clock,
        ids=ids,
        root=CODE.files,
        work_dir=config.tools.work_dir,
        ask=sys.stdin.readline,
        out=sys.stdout,
        errors=sys.stderr,
    )


def check_running(config: Config, clock: Clock, ids: IdSource) -> CheckRunning:
    """Give a check run on a planted case's copy, behind the check's own wall.

    `lamplighter checks plant`, a try from the app and a draft's try all run
    cases so, each on the checks folder it names.
    """
    scratch = config.checks.scratch_dir
    wall = check_wall(config, clock)

    def check_in(checks_dir: Path, work: str) -> Check:
        return ScriptCheck(str(checks_dir), work, scratch, wall, ids)

    return CheckRunning(check_in, Path(scratch))


def check_wall(config: Config, clock: Clock) -> CheckWall:
    """Give the wall a check runs behind, for its work folder and its own scratch.

    The run's scratch folder is protected for a check, as the store and the
    settings are: the run's commands could write there what a check would
    read as its own, and the check judges what the run left in the work
    folder alone.
    """
    protected = (*config.protected, config.tools.scratch_dir)

    def wall(work: str, scratch: str) -> tuple[Executor, dict[str, str]]:
        executor = SeatbeltExecutor(work, scratch, config.store.dir, protected, clock)
        settings = dataclasses.replace(config.tools, work_dir=work, scratch_dir=scratch)
        return executor, command_env(settings)

    return wall


def bench_parts(
    settings: BenchSettings, version: str, secrets: SecretStore
) -> BenchParts:
    """Build the bench command on Harbor, the ledger file, this checkout and terminal.

    The bench folder is made here, so that the ledger and the job folders
    have somewhere to go. The harness's key is read from `secrets`.
    """
    folder = Path(settings.dir)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return BenchParts(
        jobs=harbor_jobs(folder),
        check_jobs=harbor_jobs(folder / "checks"),
        ledger=FileLedger(folder / "ledger.jsonl"),
        clock=SystemClock(),
        ids=SystemIds(),
        root=CODE.files,
        settings=settings,
        harbor_version=version,
        portable_id=settings_portable_id,
        configs=config_store,
        environ=os.environ,
        secrets=secrets,
        user=(os.getuid(), os.getgid()),
        screen_fault=lambda port, screen: screen_fault(
            Path(os.path.expanduser(SCREEN_HOME)), port, screen
        ),
        serve_screen=bench_screen(SystemClock()),
        sweep=sweep_before_trials,
        out=sys.stdout,
        errors=sys.stderr,
    )


def bench_screen(clock: Clock) -> ServeScreen:
    """Give how the bench serves a side's screen on its port while its run set runs."""
    home = Path(os.path.expanduser(SCREEN_HOME))
    server = server_start(home, "bench-server.log", clock)
    return lambda port, screen, run: serve_side(home, server, clock, port, screen, run)


def harbor_jobs(bench: Path) -> HarborJobs:
    """Build the job runner on the pinned Harbor, with its job folders in `bench`."""
    harbor = BENCH / "harbor"
    return HarborJobs(
        HarborPaths(
            start_script=harbor / "start.sh",
            bench=bench,
            checkout=CODE.files,
            compose=harbor / "no_network.yaml",
            agent_class="harbor_shim.agent:HarnessAgent",
            reference_class="harbor_shim.reference:ReferenceAsCommandUser",
            environment_class="harbor_shim.environment:SharedFolderDocker",
        )
    )


def settings_portable_id(config: Config) -> str:
    """Give the portable config id of a settings file: the id of its record."""
    return config_record_id(config_record(config))


async def bench_trial(request: TrialRequest) -> TrialRecord:
    """Run one trial of the bench on the real parts. Harbor's agent class calls it.

    The key is read from the Keychain, as `chat` reads it. One that cannot
    be read raises ValueError, as a settings file that cannot be read does.
    The read runs in a thread, since Harbor runs other trials on this loop
    and the Keychain may take seconds to answer.
    """
    key = await asyncio.to_thread(KeychainSecrets().get, KEY_NAME)
    if isinstance(key, Failure):
        raise ValueError(key_refusal(key, KEY_NAME))
    parts = trial_parts(key, _loaded_revision())
    return await run_trial(parts, request)


@functools.cache
def _loaded_revision() -> str:
    # Worked out at the first trial and kept: it names the code this process
    # loaded, which a later change to the checkout does not change.
    return CODE.revision()


async def _store_command(
    args: argparse.Namespace,
    config: Config,
    connection: sqlite3.Connection,
    secrets: SecretStore | None,
) -> int:
    clock = SystemClock()
    log = SqliteEventLog(connection, UPCASTERS, config.store.max_record_bytes)
    blobs = _kept_blobs(config.store, clock)
    if args.command == "traces":
        # An event saved before a secret was known still holds it.
        redaction = _guarded_all(keychain_of(config) if secrets is None else secrets)
        sink, cursor = trace_sink(config, clock, redaction), trace_cursor(config)
        folders = SqliteFolderStore(connection)
        # Read through the same scrub: a chat's title is cut from its first
        # message, and half a secret is no longer known for one.
        scrubbed = RedactingEventLog(log, redaction)
        projector = TraceProjector(scrubbed, blobs, folders, sink, cursor)
        return await export_spans(projector, clock, sys.stdout, sys.stderr)
    if args.command == "report":
        day = args.day or clock.now().date().isoformat()
        states = await _connector_states(config, secrets)
        ledger = SqliteJobLedger(connection)
        return await _report(log, config, ledger, day, states, args.config)
    if args.command == "jobs":
        ledger = SqliteJobLedger(connection)
        saved = SqliteJobStore(connection)
        return await jobs_list(saved, ledger, clock.now(), sys.stdout, sys.stderr)
    match args.action:
        case "sessions":
            return await _sessions(config, connection)
        case "sizes":
            return _sizes(connection, Path(config.store.dir), blobs)
        case "export":
            report = await export_session(
                connection, blobs, args.session, args.folder, clock
            )
            if isinstance(report, Failure):
                return _failed(report)
            print(
                f"Exported {report.events} events, {report.effects} effects,"
                f" {report.inbox} inbox rows, {report.outbox} outbox rows and"
                f" {len(report.blobs)} blobs"
                f" to {report.folder}."
            )
            _say_gone(report.blobs_gone)
            return 0
        case _:
            deleted = await _delete(config, connection, log, args.session)
            # Swept whatever the delete gave: a step after its commit can
            # fail with the session gone already.
            swept = await _screen_swept(
                SweptStore(log, dataset_store_name(config), _kept)
            )
            return max(deleted, swept)


async def _sessions(config: Config, connection: sqlite3.Connection) -> int:
    limit = config.store.max_record_bytes
    infos = await SqliteEventLog(connection, UPCASTERS, limit).sessions(None)
    if isinstance(infos, Failure):
        return _failed(infos)
    effects = await SqliteEffectLedger(connection, SystemClock(), limit).unresolved()
    if isinstance(effects, Failure):
        return _failed(effects)
    print("session  events  last event  state  unresolved effects")
    for info in infos:
        open_count = sum(1 for e in effects if e.action.session_id == info.session_id)
        print(
            f"{info.session_id}  {info.last_seq}  {info.last_at}"
            f"  {info.state}  {open_count}"
        )
    return 0


def _sizes(connection: sqlite3.Connection, folder: Path, blobs: FileBlobStore) -> int:
    report = store_sizes(connection, folder / "state.db")
    if isinstance(report, Failure):
        return _failed(report)
    totals = blobs.totals()
    if isinstance(totals, Failure):
        return _failed(totals)
    print(f"file: {report.file_bytes} bytes, write-ahead log: {report.log_bytes} bytes")
    print(
        f"pages: {report.pages} of {report.page_bytes} bytes,"
        f" {report.free_pages} free for reuse"
    )
    for table in report.tables:
        print(f"{table.table}: {table.rows} rows, {table.json_bytes} bytes of JSON")
    print(f"blobs: {totals.count}, {totals.total_bytes} bytes")
    print("largest sessions:")
    for session in report.largest_sessions:
        sizes = f"{session.events} events, {session.json_bytes} bytes"
        print(f"  {session.session_id}: {sizes}")
    return 0


async def _delete(
    config: Config, connection: sqlite3.Connection, log: EventLog, session_id: str
) -> int:
    name = thing_name("chat", session_id)
    if name is None:
        return _failed(_no_session(session_id))
    events = await log.read(session_id, 0)
    if isinstance(events, Failure):
        return _failed(events)
    found = await ChatReader(log, SqliteDeletedStore(connection))(name)
    if isinstance(found, Failure):
        return _failed(found)
    if not isinstance(found, Thing):
        return _failed(_no_session(session_id))
    helps = await helps_a_chat(log, session_id)
    if isinstance(helps, Failure):
        return _failed(helps)
    if helps:
        return _failed(_not_deleted(A_HELPER))
    filed = await SqliteFolderStore(connection).filed()
    if isinstance(filed, Failure):
        return _failed(filed)
    helpers = await helpers_of(log, session_id)
    if isinstance(helpers, Failure):
        return _failed(helpers)
    chat = ChatToDelete(
        name=name,
        title=found.title,
        kept_here=found.kept_here,
        folder=filed.get(session_id),
        events=events,
        helpers=helpers,
    )
    clock = SystemClock()
    acts = SqliteActStore(connection, clock, config.store.max_record_bytes)
    change = delete_change(chat, frozenset(), utc_text(clock.now()))
    saved = await acts.save(None, change)
    if isinstance(saved, Failure):
        return _failed(saved)
    print(f"Deleted session {session_id}. You can bring it back for 30 days.")
    return 0


def _no_session(session_id: str) -> Failure:
    return _not_deleted(f"There is no session {session_id}.")


def _not_deleted(why: str) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=why,
        source="store delete",
    )


def _kept() -> None:
    # The store's connection is the command's own, closed when it ends.
    return None


async def _screen_swept(store: SweptStore) -> int:
    # Once a session is deleted, no screen dataset may keep it. A screen
    # command that holds the lock swept when it began, so the next one
    # finds the dataset then.
    home = Path(os.path.expanduser(SCREEN_HOME))
    if not home.is_dir():
        return 0
    held = lock_store(home)
    if held is None:
        print(
            "A screen command is running, so the screen's datasets are swept"
            " at the start of the next one."
        )
        return 0
    try:
        swept = await sweep_datasets(lambda: store, home)
    finally:
        os.close(held)
    if swept is not None:
        print(f"The screen's datasets were not swept: {swept.message}", file=sys.stderr)
        return 1
    return 0


def _say_gone(gone: tuple[str, ...]) -> None:
    if gone:
        print(
            f"{len(gone)} files were no longer whole in the store, so they are"
            " not in the export, and an undo could not put them back."
        )


async def _sweep(
    connection: sqlite3.Connection, blobs: FileBlobStore, kept: Set[str]
) -> int | Failure:
    # The sweep is the one job that needs both the SQLite file and the blob
    # folder, so it is joined here and nowhere else.
    in_use = hashes_in_use(connection)
    if isinstance(in_use, Failure):
        return in_use
    in_copies = await hashes_in_copies(connection, blobs)
    if isinstance(in_copies, Failure):
        return in_copies
    return blobs.remove_unused(in_use | in_copies | kept)


async def _report(
    log: SqliteEventLog,
    config: Config,
    ledger: SqliteJobLedger,
    day: str,
    connectors: list[str] | None,
    settings: Path,
) -> int:
    # The report writes no item, so it needs no scan's wrapping. Reading the
    # store makes its memory folders if they are missing, and nothing else.
    memory = FileMemoryStore(Path(config.store.dir) / "memory")
    audit = await _audit_line(day)
    lines = await day_lines(log, memory, ledger, day, audit, connectors)
    if isinstance(lines, Failure):
        return _failed(lines)
    loop = await _loop_lines(log, config, ledger, day, settings)
    for line in [*lines, *loop]:
        print(line)
    return 0


async def _loop_lines(
    log: SqliteEventLog,
    config: Config,
    ledger: SqliteJobLedger,
    day: str,
    settings: Path,
) -> list[str]:
    # The bench's ledger and trials hold the loop's experiments and cases.
    # `_audit_line` has made the bench's folder by now, or said why not.
    bench = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(bench, Failure):
        return loop_not_read(bench.message)
    folder = Path(bench.dir)
    parts = LoopReportParts(
        rollout=rollout_ledger(config.store.dir),
        bench_ledger=FileLedger(folder / "ledger.jsonl"),
        bench_jobs=harbor_jobs(folder),
        root=CODE.files,
        settings=read_loop_settings(settings),
        rule=read_rollout_rule(CODE.files / ROLLOUT_RULE),
        jobs=ledger,
        log=log,
        configs=config_store(config.store.dir),
    )
    return await loop_section(parts, day)


async def _audit_line(day: str) -> str | None:
    # The labels are in the bench's ledger. A bench that cannot be read is
    # said in the report, and the rest of the report is still shown. The
    # folder is made as `audit` makes it, so a bench with no ledger yet
    # says the audit is due.
    if CODE.build is not None:
        # An installed app has no `audit` to run, so none is ever due.
        return None
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return audit_not_checked(settings.message)
    folder = Path(settings.dir)
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError as error:
        return audit_not_checked(f"{folder} could not be made: {error.strerror}.")
    return await audit_line(FileLedger(folder / "ledger.jsonl"), day)


async def _connector_states(
    config: Config, secrets: SecretStore | None
) -> list[str] | None:
    # None when no server is set up, so the Keychain is not read for nothing.
    # A file not named as a server is never read, so it sets none up.
    names = server_names(config.context.own_dir)
    if not any(is_account_id(name) for name in names):
        return None
    store = KeychainSecrets() if secrets is None else secrets
    # The report only reads each sign-in's end, and sends nothing, but the
    # broker is built as the commands build it.
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as http:
        broker = connector_broker(config, http, store, guarded().add)
        return await states_needing_you(
            config.context.own_dir,
            config.store.dir,
            connector_limits(config),
            broker,
            SystemClock().now(),
        )


def _failed(failure: Failure) -> int:
    print(failure.message, file=sys.stderr)
    return 1
