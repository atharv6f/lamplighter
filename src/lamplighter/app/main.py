"""Entry point: builds the adapters and runs a command."""

import argparse
import asyncio
import dataclasses
import functools
import logging
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import TextIO

import httpx

from lamplighter.adapters import (
    FileBlobStore,
    FileConfigStore,
    FileLedger,
    FileRolloutLedger,
    FileTraceCursor,
    KeychainSecrets,
    SystemClock,
    SystemIds,
    TerminalChannel,
    local_address,
)
from lamplighter.adapters.anthropic import AnthropicModel
from lamplighter.adapters.builtin_tools import (
    BuiltinTools,
    LoadableSkill,
    ToolSettings,
    WebAccess,
    builtin_entries,
    closed_web,
    system_web,
)
from lamplighter.adapters.container import AsRoot, ContainerExecutor
from lamplighter.adapters.harbor_jobs import HarborJobs, HarborPaths
from lamplighter.adapters.in_memory import InMemoryBlobStore, InMemoryEventLog
from lamplighter.adapters.memory_files import FileMemoryStore, append_change
from lamplighter.adapters.openai_chat import OpenAIChatModel, port_owner
from lamplighter.adapters.phoenix import PhoenixSink
from lamplighter.adapters.redacting import (
    RedactingBlobStore,
    RedactingEffectLedger,
    RedactingEventLog,
    RedactingInbox,
    RedactingMemoryStore,
    Redaction,
    ScrubbingFormatter,
    scrubbing_excepthook,
)
from lamplighter.adapters.seatbelt import SeatbeltExecutor
from lamplighter.adapters.sqlite import (
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteInbox,
    SqliteOutbox,
    delete_session,
    export_session,
    hashes_in_use,
    open_database,
    store_sizes,
)
from lamplighter.app.active_config import active_config
from lamplighter.app.bakeoff import BakeoffParts
from lamplighter.app.bakeoff_command import add_bakeoff_parts, bakeoff_command
from lamplighter.app.bakeoff_measure import MeasureParts
from lamplighter.app.bench_commands import add_bench_parts, bench_command
from lamplighter.app.bench_parts import BenchParts
from lamplighter.app.bench_settings import (
    BenchSettings,
    harbor_version,
    load_bench_settings,
)
from lamplighter.app.bench_trial import (
    TrialParts,
    TrialRequest,
    TrialStore,
    run_trial,
)
from lamplighter.app.capture_set import Rebuild
from lamplighter.app.chat import (
    OFF_THIS_MAC,
    ChatParts,
    Stores,
    Tooling,
    chat,
    run_spec,
)
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.config import Config, Place, load_config, read_place
from lamplighter.app.config_commands import (
    ConfigParts,
    add_config_parts,
    config_command,
)
from lamplighter.app.config_record import config_record, refused_config
from lamplighter.app.folder_writes import writes_done_file
from lamplighter.app.keep_awake import keep_awake
from lamplighter.app.loop_commands import add_loop_parts, loop_command
from lamplighter.app.loop_parts import LoopParts
from lamplighter.app.memory_command import add_memory_parts, run_memory
from lamplighter.app.memory_parts import MemoryParts
from lamplighter.app.memory_probe import ProbeParts, ProbeRequest, run_probes
from lamplighter.app.memory_watch import pressure_level, server_footprint
from lamplighter.app.model_set import ModelSet
from lamplighter.app.models_command import entry_field, list_models
from lamplighter.app.probe_set import load_probe_set
from lamplighter.app.protected import env_notice
from lamplighter.app.report import day_lines
from lamplighter.app.secrets import (
    ENV_KEY,
    KEY_IN_SHELL,
    KEY_NAME,
    check_key,
    hit_line,
    key_refusal,
    scan_store,
)
from lamplighter.app.stored_configs import configs_folder
from lamplighter.app.traces import export_spans, reset_cursor
from lamplighter.app.weights_hash import weights_hash
from lamplighter.bench import TrialRecord
from lamplighter.core import (
    SPAN_LAYOUT,
    UPCASTERS,
    described,
    front_texts,
    secret_shape,
    with_memory,
)
from lamplighter.ports import (
    BlobStore,
    Clock,
    Event,
    EventLog,
    Executor,
    Failure,
    ModelClient,
    Secret,
    SecretStore,
    ToolEntry,
    ToolProvider,
    TraceCursor,
    TraceSink,
    canonical_json,
    config_record_id,
)

BENCH = REPO_ROOT / "bench"
# How long a write waits for another process that holds the store's lock.
STORE_TIMEOUT_S = 5.0
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_log = logging.getLogger(__name__)


def build_models(config: Config, key: Secret | None, clock: Clock) -> ModelSet:
    """Build a client for each model entry of the settings, by its name.

    The Anthropic models share one HTTP client, which reads no proxy, no
    `.netrc` and no key-log setting from the environment. With no key they
    are left out: a command that calls none of them needs none. Each model
    on this Mac builds its own client, which reads no proxy either, and is
    also its health check.
    """
    http = httpx.AsyncClient(trust_env=False)
    clients: dict[str, ModelClient] = {}
    local: dict[str, OpenAIChatModel] = {}
    for entry in config.models:
        if entry.local is None:
            if key is not None:
                clients[entry.name] = AnthropicModel(entry.profile, key, http, clock)
            continue
        server = entry.local
        local[entry.name] = OpenAIChatModel(
            entry.profile,
            server.base_url,
            server.server_dir,
            port_owner,
            clock,
            server_kind=server.kind,
            count=server.count,
            call_markers=server.call_markers,
        )
    clients.update(local)

    async def close() -> None:
        await http.aclose()
        for client in local.values():
            await client.aclose()

    return ModelSet(clients, dict(local), close)


def needs_key(config: Config) -> bool:
    """Say whether any model of the settings is on Anthropic's API."""
    return any(entry.local is None for entry in config.models)


def trace_sink(config: Config, clock: Clock) -> PhoenixSink:
    """Build the sink for the trace store the settings name.

    The client takes no proxy from the environment, so spans for an
    address on this Mac can never be routed through another machine.
    """
    http = httpx.AsyncClient(trust_env=False, follow_redirects=False)
    traces = config.traces
    return PhoenixSink(traces.phoenix_url, traces.project, http, clock)


def trace_cursor(config: Config) -> FileTraceCursor:
    """Build the cursor of the trace store, project and span layout in the settings.

    The target holds the address the loopback rule gives back, or none.
    The setting itself never goes in: one that fails the rule may hold any
    text. With no address, every command refuses the sink first, so that
    cursor is never read or written.
    """
    address = local_address(config.traces.phoenix_url) or ""
    target = canonical_json([address, config.traces.project, SPAN_LAYOUT])
    return FileTraceCursor(Path(config.store.dir), target)


def main(argv: Sequence[str] | None = None, secrets: SecretStore | None = None) -> int:
    """Run the command on the command line, and give the exit code.

    The key is read from `secrets`, or from the Keychain when it is None.
    """
    args = _parser().parse_args(argv)
    if args.command is None:
        print("lamplighter: nothing to run yet")
        return 0
    if args.command == "bench":
        # The settings file is the bench's to load: a plan refuses one that
        # does not load, with its own line. The key stays in the bench's
        # environment, because Harbor's own agents read it there.
        return _bench(args)
    # Taken out before anything is built, so nothing this process starts
    # can be given it.
    key_in_shell = os.environ.pop(ENV_KEY, None) is not None
    if args.command in ("models", "config", "chat", "loop"):
        return _without_draft(args, secrets, key_in_shell)
    config = load_config(args.config)
    if args.command in ("secrets", "memory"):
        return _keyed(args, config, secrets, key_in_shell)
    if args.command == "traces":
        # Refused before the cursor is touched, so none is ever kept for an
        # address off this Mac.
        if trace_sink(config, SystemClock()).leaves_this_mac:
            print(OFF_THIS_MAC, file=sys.stderr)
            return 1
        if args.action == "reset":
            cursor = trace_cursor(config)
            return asyncio.run(reset_cursor(cursor, sys.stdout, sys.stderr))
    state = Path(config.store.dir) / "state.db"
    # A store command never makes a store, so a mistyped path cannot leave
    # a new empty one behind.
    if not state.is_file():
        print(f"There is no store at {state}.", file=sys.stderr)
        return 1
    connection = open_database(state, STORE_TIMEOUT_S)
    if isinstance(connection, Failure):
        return _failed(connection)
    try:
        return asyncio.run(_store_command(args, config, connection))
    finally:
        connection.close()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lamplighter")
    parser.add_argument(
        "--config", type=Path, default=Path("lamplighter.toml"), help="settings file"
    )
    commands = parser.add_subparsers(dest="command")
    talk = commands.add_parser("chat", help="talk to one session in the terminal")
    talk.add_argument("--session", help="carry on this session, or start it")
    talk.add_argument(
        "--private",
        action="store_true",
        help="use only models on this Mac, with web access off, from now on",
    )
    store = commands.add_parser("store", help="look after the saved state")
    actions = store.add_subparsers(dest="action", required=True)
    actions.add_parser("sessions", help="list every session")
    actions.add_parser("sizes", help="report how large the store is")
    export = actions.add_parser("export", help="copy one session into a new folder")
    export.add_argument("session")
    export.add_argument("folder", type=Path)
    delete = actions.add_parser("delete", help="export one session, then delete it")
    delete.add_argument("session")
    delete.add_argument("--export-to", type=Path, required=True)
    traces = commands.add_parser("traces", help="send spans to the trace store")
    steps = traces.add_subparsers(dest="action", required=True)
    steps.add_parser("export", help="send every span not yet sent")
    steps.add_parser("reset", help="send every span again at the next export")
    report = commands.add_parser("report", help="report one day from the log")
    report.add_argument("--day", type=_day, help="the day in UTC, as YYYY-MM-DD")
    keys = commands.add_parser("secrets", help="check the key, or scan the store")
    reads = keys.add_subparsers(dest="action", required=True)
    reads.add_parser("check", help="read the key from the Keychain")
    reads.add_parser("scan", help="look for the key in every store")
    add_memory_parts(
        commands.add_parser("memory", help="look at and look after what is kept")
    )
    add_bench_parts(commands.add_parser("bench", help="run the bench and the gate"))
    add_loop_parts(
        commands.add_parser("loop", help="read the failure cases, and propose changes")
    )
    add_config_parts(
        commands.add_parser("config", help="show the config in use, or use your draft")
    )
    _add_models_parts(commands.add_parser("models", help="list the models, and more"))
    return parser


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


def _day(text: str) -> str:
    try:
        if _DAY.fullmatch(text):
            return date.fromisoformat(text).isoformat()
    except ValueError:
        pass
    raise argparse.ArgumentTypeError(f"not a day as YYYY-MM-DD: {text!r}")


def _chat(
    config: Config,
    session_id: str | None,
    private: bool,
    secrets: SecretStore,
    key_in_shell: bool,
) -> int:
    key: Secret | None = None
    if needs_key(config):
        found = _key(secrets)
        if found is None:
            return 1
        key = found
    _notices(config, key_in_shell)
    redaction = guarded(key)
    clock = SystemClock()
    models = build_models(config, key, clock)
    parts = chat_parts(
        config,
        models,
        builtin_tooling(config, clock, system_web()),
        builtin_tooling(config, clock, closed_web()),
        trace_sink(config, clock),
        trace_cursor(config),
        sys.stdin.fileno(),
        sys.stdout,
        sys.stderr,
        code_revision(REPO_ROOT),
        redaction,
    )
    return chat(config, session_id, parts, private)


def _without_draft(
    args: argparse.Namespace, secrets: SecretStore | None, key_in_shell: bool
) -> int:
    # The commands that do not run on your draft. `models` names its own
    # settings file. A chat runs the active config, and `config` reads your
    # draft itself, so a draft that does not load stops neither: they read
    # only where things are from the settings file.
    if args.command == "models":
        return _models(args)
    if args.command == "config":
        parts = config_parts(args.config, read_place(args.config))
        return asyncio.run(config_command(args, parts))
    if args.command == "loop":
        return _loop(args, KeychainSecrets() if secrets is None else secrets)
    active = _active(args.config)
    if isinstance(active, Failure):
        return _failed(active)
    return _keyed(args, active, secrets, key_in_shell)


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


def loop_parts(settings: Path, bench: BenchParts) -> LoopParts:
    """Build the `loop` commands on the ledgers, the store, the bench and terminal.

    `settings` is the settings file the command was given. Nothing is made
    in the store. The key is read from the bench's store of secrets only
    when a command builds a config's models, and only when one of them is
    on Anthropic's API, or when `loop try` runs the bench, which reads it
    as `bench run` does.
    """
    place = read_place(settings)
    clock = bench.clock

    def models(config: Config) -> ModelSet | Failure:
        key: Secret | None = None
        if needs_key(config):
            found = bench.secrets.get(KEY_NAME)
            if isinstance(found, Failure):
                return dataclasses.replace(found, message=key_refusal(found))
            key = found
        guarded(key)
        return build_models(config, key, clock)

    return LoopParts(
        rollout=rollout_ledger(place.store.dir),
        configs=config_store(place.store.dir),
        settings_file=settings,
        place=place,
        models=models,
        bench=bench,
        clock=clock,
        ids=SystemIds(),
        revision=code_revision(REPO_ROOT),
        ask=_terminal_question if sys.stdin.isatty() else None,
        out=sys.stdout,
        errors=sys.stderr,
    )


def config_store(store_dir: str) -> FileConfigStore:
    """Build the store of configs in the store's folder, each checked as it is put."""
    return FileConfigStore(configs_folder(store_dir), refused_config, SystemIds())


def rollout_ledger(store_dir: str) -> FileRolloutLedger:
    """Build the rollout ledger in the store's folder."""
    return FileRolloutLedger(Path(store_dir) / "loop" / "rollout.jsonl")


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
        revision=code_revision(REPO_ROOT),
        ask=_terminal_question if sys.stdin.isatty() else None,
        out=sys.stdout,
        errors=sys.stderr,
    )


def _keyed(
    args: argparse.Namespace,
    config: Config,
    secrets: SecretStore | None,
    key_in_shell: bool,
) -> int:
    store = KeychainSecrets() if secrets is None else secrets
    if args.command == "chat":
        return _chat(config, args.session, args.private, store, key_in_shell)
    if args.command == "memory":
        return _memory(args, config, store, key_in_shell)
    return _secrets(args.action, config, store, key_in_shell)


def _memory(
    args: argparse.Namespace,
    config: Config,
    secrets: SecretStore,
    key_in_shell: bool,
) -> int:
    # The key is read for the scan's wrapping, so a command never saves a
    # secret in use, as the service never does.
    key = _key(secrets)
    if key is None:
        return 1
    _notices(config, key_in_shell)
    if args.action == "probe":
        return _probe(args, config, key)
    # As a store command, a memory command never makes a store, so a
    # mistyped path cannot leave a new empty one behind.
    folder = Path(config.store.dir)
    if not folder.is_dir():
        print(f"There is no store at {folder}.", file=sys.stderr)
        return 1
    ask = _terminal_question if sys.stdin.isatty() else None
    parts = memory_parts(config, guarded(key), SystemClock(), ask)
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
        record=lambda line: append_change(memory, line),
        read_session=read_session,
        looks_secret=secret_rule(redaction),
        clock=clock,
        ask=ask,
        out=sys.stdout,
        errors=sys.stderr,
    )


def _probe(args: argparse.Namespace, config: Config, key: Secret) -> int:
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
        return asyncio.run(run_probes(probe_parts(key, SystemClock()), request))
    finally:
        shutil.rmtree(folder)


def probe_parts(key: Secret, clock: Clock) -> ProbeParts:
    """Build what a probe run is built from: new stores, the wall, the models.

    Each attempt's stores are a chat's, with the key scrubbed from every
    value, and its web access is closed: a fetch reaches nothing.
    """
    redaction = guarded(key)

    def open_store(folder: Path, config: Config) -> Stores | Failure:
        return sqlite_stores(folder, config, clock, redaction)

    return ProbeParts(
        clock=clock,
        ids=SystemIds(),
        code_revision=code_revision(REPO_ROOT),
        open_store=open_store,
        tooling=lambda config: builtin_tooling(config, clock, closed_web()),
        models=lambda config: build_models(config, key, clock),
        memory_at=FileMemoryStore,
        out=sys.stdout,
        errors=sys.stderr,
    )


def _terminal_question(question: str) -> str | None:
    try:
        return input(question)
    except EOFError:
        return None


def _secrets(
    action: str, config: Config, secrets: SecretStore, key_in_shell: bool
) -> int:
    if action == "check":
        code = check_key(secrets, SystemClock(), sys.stdout, sys.stderr)
        if code == 0:
            _notices(config, key_in_shell)
        return code
    key = _key(secrets)
    if key is None:
        return 1
    _notices(config, key_in_shell)
    redaction = guarded(key)
    return scan_store(redaction.has_hit, Path(config.store.dir), sys.stdout, sys.stderr)


def _key(secrets: SecretStore) -> Secret | None:
    found = secrets.get(KEY_NAME)
    if isinstance(found, Failure):
        print(key_refusal(found), file=sys.stderr)
        return None
    return found


def _notices(config: Config, key_in_shell: bool) -> None:
    if key_in_shell:
        print(KEY_IN_SHELL, file=sys.stderr)
    notice = env_notice(Path(config.checkout))
    if notice is not None:
        print(notice, file=sys.stderr)


def guarded(key: Secret | None) -> Redaction:
    """Build the scrub of the key, and scrub every log line and traceback with it.

    One handler goes on the root logger, so records that child loggers pass
    up are scrubbed too, and Python's last-resort handler, which has no
    formatter, is never used. Its formatter writes a line as that one did.
    """
    redaction = Redaction(() if key is None else (key,), reached)
    handler = logging.StreamHandler()
    handler.setFormatter(ScrubbingFormatter(logging.Formatter(), redaction, "log"))
    logging.getLogger().addHandler(handler)
    sys.excepthook = scrubbing_excepthook(redaction, "traceback")
    return redaction


def reached(store: str, name: str) -> None:
    """Say that a secret's value reached a store and was replaced: a bug to find."""
    _log.warning("A secret's value (%s) reached the %s and was replaced.", name, store)
    print(hit_line(store, name), file=sys.stderr)


def builtin_tooling(
    config: Config, clock: Clock, web: WebAccess
) -> Callable[[BlobStore], Tooling]:
    """Build the built-in tools behind the wall, once their folders are made.

    `web` is how `web_fetch` reaches the web, or the closed access that
    reaches nothing.
    """

    def build(blobs: BlobStore) -> Tooling:
        tools = config.tools
        executor = SeatbeltExecutor(
            tools.work_dir, tools.scratch_dir, config.store.dir, config.protected, clock
        )
        skills = config.own.loadable()
        built = BuiltinTools(tools, blobs, executor, clock, web, skills)
        return Tooling(built, executor)

    return build


def tool_entries(config: Config) -> tuple[ToolEntry, ...]:
    """List the built-in tools the settings and your own folder give.

    It is the list the tools give, without a wall or a store: the list
    does not depend on either.
    """
    return builtin_entries(config.tools, config.own.loadable())


def chat_parts(
    config: Config,
    models: ModelSet,
    tooling: Callable[[BlobStore], Tooling],
    private_tooling: Callable[[BlobStore], Tooling],
    sink: TraceSink,
    cursor: TraceCursor,
    reader: int,
    writer: TextIO,
    errors: TextIO,
    revision: str,
    redaction: Redaction,
) -> ChatParts:
    """Build a chat on the SQLite store and a terminal that reads `reader`.

    The chat sends the spans of its log to `sink`, and keeps how far it got
    in `cursor`. Every run saves `revision` as the code that made it. A
    private session's tools are built by `private_tooling`. The stores
    scrub the forms of `redaction` out of every value they save.
    """
    clock = SystemClock()
    ids = SystemIds()

    def open_stores(folder: Path) -> Stores | Failure:
        return sqlite_stores(folder, config, clock, redaction)

    def terminal(session_id: str) -> TerminalChannel:
        return TerminalChannel(session_id, clock, ids, reader, writer)

    return ChatParts(
        models.clients,
        models.health,
        tooling,
        private_tooling,
        clock,
        ids,
        open_stores,
        terminal,
        writer,
        errors,
        sink,
        cursor,
        revision,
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
        looks_secret=secret_rule(redaction),
        close=connection.close,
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
    for a name that cannot be found. The stores scrub the key out of every
    value, as a chat's do. The bench's ledger file and run sets folder are
    protected in it, so the settings are read here too, and a file that
    cannot be read raises ValueError, as the trial's own copy does.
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
        return ContainerExecutor(as_root, user[0], user[1], work, SystemIds())

    def tools(
        settings: ToolSettings,
        blobs: BlobStore,
        wall: Executor,
        skills: tuple[LoadableSkill, ...],
    ) -> ToolProvider:
        return BuiltinTools(settings, blobs, wall, clock, closed_web(), skills)

    def models(config: Config) -> ModelSet:
        return build_models(config, key, clock)

    return TrialParts(
        clock=clock,
        ids=SystemIds(),
        code_revision=revision,
        open_store=lambda folder, config: trial_store(folder, config, clock, redaction),
        executor=executor,
        tools=tools,
        models=models,
        protected=(str(folder / "ledger.jsonl"), str(folder / "run_sets")),
    )


def _models(args: argparse.Namespace) -> int:
    if args.action == "bakeoff":
        return _bakeoff(args)
    if args.action == "weights-hash":
        return _printed(weights_hash(args.path))
    if args.action == "field":
        config = load_config(args.settings or args.config)
        return _printed(entry_field(config.models, args.name, args.field))
    config = load_config(args.list_settings or args.config)
    # Listing calls no model, so the Anthropic clients need no key.
    models = build_models(config, None, SystemClock())

    async def listed() -> None:
        try:
            await list_models(config, models.health, sys.stdout)
        finally:
            await models.close()

    asyncio.run(listed())
    return 0


def _bakeoff(args: argparse.Namespace) -> int:
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        return _failed(settings)
    version = harbor_version(BENCH / "harbor" / "uv.lock")
    if isinstance(version, Failure):
        return _failed(version)
    return asyncio.run(bakeoff_command(measure_parts(settings, version), args))


def measure_parts(settings: BenchSettings, version: str) -> MeasureParts:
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
        bench=bench_parts(settings, version, KeychainSecrets()),
        models=lambda config: build_models(config, None, clock),
        chat_ids=lambda config: chat_config_ids(config, clock),
        rebuild=rebuild_of,
        open_log=open_log,
    )
    return MeasureParts(
        bakeoff=bakeoff,
        http=lambda: httpx.AsyncClient(trust_env=False, timeout=600.0),
        footprint=server_footprint,
        pressure=pressure_level,
        keep_awake=keep_awake,
    )


def chat_config_ids(config: Config, clock: Clock) -> frozenset[str]:
    """Give the config ids a chat on these settings saves, private and not.

    The tools are built as `chat` builds them, with blobs in memory, only
    to be listed and hashed.
    """
    found: set[str] = set()
    for web, private in ((system_web(), False), (closed_web(), True)):
        blobs = InMemoryBlobStore(config.store.max_blob_bytes)
        tooling = builtin_tooling(config, clock, web)(blobs)
        found.add(run_spec(config, tooling, "", private).config_id)
    return frozenset(found)


def rebuild_of(config: Config) -> Rebuild:
    """Give what a request takes from the settings beside its messages."""
    run = config.run
    return Rebuild(
        system_texts=front_texts(
            run.system, config.own.instructions, config.own.index()
        ),
        tools=tuple(
            entry.spec
            for entry in described(
                with_memory(tool_entries(config), config.memory),
                dict(config.own.tool_descriptions),
            )
        ),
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
        root=REPO_ROOT,
        settings=settings,
        harbor_version=version,
        portable_id=settings_portable_id,
        configs=config_store,
        environ=os.environ,
        secrets=secrets,
        user=(os.getuid(), os.getgid()),
        out=sys.stdout,
        errors=sys.stderr,
    )


def harbor_jobs(bench: Path) -> HarborJobs:
    """Build the job runner on the pinned Harbor, with its job folders in `bench`."""
    harbor = BENCH / "harbor"
    return HarborJobs(
        HarborPaths(
            start_script=harbor / "start.sh",
            bench=bench,
            tasks=BENCH / "tasks",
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
        raise ValueError(key_refusal(key))
    parts = trial_parts(key, _loaded_revision())
    return await run_trial(parts, request)


@functools.cache
def _loaded_revision() -> str:
    # Worked out at the first trial and kept: it names the code this process
    # loaded, which a later change to the checkout does not change.
    return code_revision(REPO_ROOT)


async def _store_command(
    args: argparse.Namespace, config: Config, connection: sqlite3.Connection
) -> int:
    clock = SystemClock()
    log = SqliteEventLog(connection, UPCASTERS, config.store.max_record_bytes)
    if args.command == "traces":
        sink, cursor = trace_sink(config, clock), trace_cursor(config)
        return await export_spans(log, sink, cursor, clock, sys.stdout, sys.stderr)
    if args.command == "report":
        return await _report(log, config, args.day or clock.now().date().isoformat())
    blobs = FileBlobStore(
        Path(config.store.dir) / "blobs", clock, config.store.max_blob_bytes
    )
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
            return 0
        case _:
            return await _delete(connection, blobs, args.session, args.export_to)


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
    connection: sqlite3.Connection,
    blobs: FileBlobStore,
    session_id: str,
    export_to: Path,
) -> int:
    report = await delete_session(
        connection, blobs, session_id, export_to, SystemClock()
    )
    if isinstance(report, Failure):
        return _failed(report)
    # The sweep is the one job that needs both the SQLite file and the blob
    # folder, so it is joined here and nowhere else.
    in_use = hashes_in_use(connection)
    if isinstance(in_use, Failure):
        return _failed(in_use)
    removed = blobs.remove_unused(in_use)
    if isinstance(removed, Failure):
        return _failed(removed)
    print(
        f"Deleted session {session_id} after exporting it to {report.export.folder}."
        f" Removed {removed} blobs that nothing else uses."
    )
    if not report.log_cleared:
        print("Another process was busy, so the next start clears the log file.")
    return 0


async def _report(log: SqliteEventLog, config: Config, day: str) -> int:
    # The report writes no item, so it needs no scan's wrapping. Reading the
    # store makes its folders if they are missing, and nothing else.
    memory = FileMemoryStore(Path(config.store.dir) / "memory")
    lines = await day_lines(log, memory, day)
    if isinstance(lines, Failure):
        return _failed(lines)
    for line in lines:
        print(line)
    return 0


def _failed(failure: Failure) -> int:
    print(failure.message, file=sys.stderr)
    return 1
