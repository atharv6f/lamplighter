"""The reader: the owner link on a store the service left, to read only."""

import asyncio
import hashlib
import io
import json
import os
import shutil
import signal
import sqlite3
import threading
import time
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from pathlib import Path
from socket import AF_UNIX
from socket import socket as Socket
from typing import Any

import pytest

from lamplighter.adapters import SystemClock
from lamplighter.adapters.file_config_store import FileConfigStore
from lamplighter.adapters.file_ledger import FileLedger
from lamplighter.adapters.file_rollout_ledger import FileRolloutLedger
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import OwnerSocketServer
from lamplighter.adapters.sqlite import (
    SqliteArtifactLibrary,
    SqliteFolderStore,
    SqlitePutOffStore,
    SqliteSessionSearch,
)
from lamplighter.app import main as main_module
from lamplighter.app import reader as reader_module
from lamplighter.app.config import load_config
from lamplighter.app.config_record import draft_now
from lamplighter.app.link import (
    LinkContext,
    LinkService,
    WireSources,
    listed_capabilities,
)
from lamplighter.app.link.attention import PutOffParts
from lamplighter.app.link.dispatcher import READER_TEXT
from lamplighter.app.link.folders import FolderParts
from lamplighter.app.link.link_coding import LinkCoding
from lamplighter.app.link.manage_sessions import ManageSessionsParts
from lamplighter.app.link.quiet_lanes import QuietLanes
from lamplighter.app.link.record_trace import GONE
from lamplighter.app.link.reply_place import ReplyPlaceParts
from lamplighter.app.link.safe_mode_messages import SafeModeParts
from lamplighter.app.link.search import SearchParts
from lamplighter.app.link.settings import settings_mark
from lamplighter.app.link.undo_parts import UndoParts
from lamplighter.app.link.versions_shown import versions_shown
from lamplighter.app.link.wire_connectors import ConnectorSources, wire_connectors
from lamplighter.app.link.wire_improvement import (
    ImprovementParts,
    LoopBuilt,
    wire_improvement,
)
from lamplighter.app.link.wire_sites import SiteSecrets, wire_sites
from lamplighter.app.main import main, rollout_ledger
from lamplighter.app.owner import Owner, read_owner, write_owner
from lamplighter.app.reader import (
    SOCKET_FAILED,
    input_closed,
    serve_reader,
    service_holds,
)
from lamplighter.app.service_log import log_shown
from lamplighter.app.single_instance import lock_store
from lamplighter.core import NoCoding
from lamplighter.ports import CursorMark, Failure, owner_records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import LinkHelloReturns, WatchCaughtUpParams
from tests.owner_link.fake import FakeService
from tests.owner_link.greeted import HELLO
from tests.phoenix_stand_in import stand_in
from tests.service_table.scenarios import TIGHTENED
from tests.service_table.world import played, remove
from tests.test_trace_commands import settings

# Far longer than any start or stop takes, so only a hang reaches it.
WAIT_S = 20


# The reads the reader offers, each with params that fit it.
READS: dict[str, JsonObject] = {
    "status.get": {},
    "attention.list": {},
    "notice.list": {},
    "operation.list": {},
    "operation.get": {"operation": "op-made-up"},
}


# Every act of the contract.
ACTS = tuple(name for name, row in owner_records.CALLS.items() if row.kind == "act")


# The two files SQLite keeps beside a database in WAL mode: the log of
# writes, and the index of it that readers share. A reader makes them when
# no process has the store open, as the service does; the log stays empty.
SQLITE_SIDE_FILES = frozenset({"state.db-wal", "state.db-shm"})


type Scene = Callable[[Path, Path], Coroutine[Any, Any, None]]


@pytest.fixture(scope="module")
def left_store(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Give a store as a service leaves it once stopped, after a chat with a helper."""
    world = played(TIGHTENED)
    try:
        folder = tmp_path_factory.mktemp("left") / "store"
        shutil.copytree(world.store, folder)
    finally:
        remove(world)
    # The last connection to close takes SQLite's side files away. The log
    # of writes is empty here, so nothing saved goes with it.
    for name in SQLITE_SIDE_FILES:
        side = folder / name
        assert name == "state.db-shm" or side.stat().st_size == 0
        side.unlink()
    return folder


def _files(store: Path) -> dict[str, str]:
    return {
        str(path.relative_to(store)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(store.rglob("*"))
        if path.is_file()
    }


def _settings_with(tmp_path: Path, left_store: Path) -> str:
    shutil.copytree(left_store, tmp_path / "store")
    return settings(tmp_path)


def _read_while(
    settings_path: str,
    socket: Path,
    scene: Scene,
    monkeypatch: pytest.MonkeyPatch,
) -> int:
    """Run the reader command here while `scene` uses it from a thread; its exit code.

    The reader runs in this thread, since a stop signal is heard only by
    the main thread. The scene's thread closes the reader's input when it
    is done, as the app does when it quits.
    """
    store = Path(settings_path).parent / "store"
    read_end, write_end = os.pipe()
    monkeypatch.setattr("sys.stdin", os.fdopen(read_end))
    failed: list[BaseException] = []

    def use() -> None:
        try:
            _wait_for(socket)
            asyncio.run(scene(socket, store))
        except BaseException as error:
            failed.append(error)
        finally:
            os.close(write_end)

    user = threading.Thread(target=use)
    user.start()
    code = main(["--config", settings_path, "reader", "--socket", str(socket)])
    user.join(timeout=WAIT_S)
    if failed:
        raise failed[0]
    return code


def _wait_for(path: Path) -> None:
    """Return once the reader at `path` takes connections."""
    # The socket file is made a moment before the reader listens on it, and
    # a connection in between is refused. So only a connection that opens
    # says the reader is ready. It closes at once, as a client that leaves.
    deadline = time.monotonic() + WAIT_S
    while not _connects(path):
        assert time.monotonic() < deadline, f"nothing takes connections at {path}"
        time.sleep(0.01)


def _connects(path: Path) -> bool:
    with Socket(AF_UNIX) as probe:
        try:
            probe.connect(str(path))
        except (FileNotFoundError, ConnectionRefusedError):
            return False
    return True


async def _every_call(socket: Path, store: Path) -> None:
    link = OwnerSocketClient(socket)
    try:
        hello = await link.hello(HELLO)
        assert isinstance(hello, LinkHelloReturns), hello
        assert (hello.role, hello.capabilities) == ("reader", listed_capabilities())
        files = _files(store)
        for call, params in READS.items():
            answer = await link.read(call, params)
            if call == "operation.get":
                assert isinstance(answer, Refusal) and answer.reason == "no_such"
            else:
                assert not isinstance(answer, Refusal), (call, answer)
            assert _files(store) == files, call
        await _caught_up(link)
        assert _files(store) == files
        for call in ACTS:
            refused = await link.act(call, {"request_id": f"r-{call}"})
            assert isinstance(refused, Refusal), (call, refused)
            assert (refused.reason, refused.message.text) == (
                "read_only_reader",
                READER_TEXT,
            ), call
            assert _files(store) == files, call
        # On the wire a call is not said to be an act: one no contract
        # names is not offered, as the service answers it.
        unknown = await link.act("made_up.call", {"request_id": "r-made-up"})
        assert isinstance(unknown, Refusal) and unknown.reason == "not_offered"
        assert _files(store) == files
    finally:
        await link.close()


async def _caught_up(link: OwnerSocketClient) -> None:
    # Every saved change of the store, then the news that the stream caught up.
    watch = await link.watch(0)
    assert not isinstance(watch, Refusal), watch
    changes = 0
    while not isinstance(message := await watch.stream.next(), WatchCaughtUpParams):
        assert message is not None
        changes += 1
    assert changes > 0
    await watch.stream.close()


def test_every_read_answers_every_act_is_refused_and_no_saved_byte_changes(
    tmp_path: Path,
    short_tmp: Path,
    left_store: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = _settings_with(tmp_path, left_store)
    store, socket = tmp_path / "store", short_tmp / "reader.sock"
    before = _files(store)

    assert _read_while(path, socket, _every_call, monkeypatch) == 0
    out, errors = capsys.readouterr()
    assert (json.loads(out), errors) == ({"ok": True, "socket": str(socket)}, "")
    after = _files(store)
    # Every file the service left is as it was. SQLite adds its side files,
    # with nothing written in the log of writes.
    assert {name: after[name] for name in before} == before
    assert set(after) - set(before) == SQLITE_SIDE_FILES
    assert (store / "state.db-wal").stat().st_size == 0
    # The reader took its socket away as it ended.
    assert not socket.exists()


# The reads of saved versions and of the day's use, each with params that
# fit it. A refusal of what is not there is an answer; a fault is not.
VERSION_READS: dict[str, JsonObject] = {
    "config.list": {},
    "config.diff": {"from": "draft", "to": "draft"},
    "skill.list": {},
    "skill.get": {"name": "made-up-skill"},
    "rule.list": {},
    "rule.try": {
        "rule": {"id": "made-up-rule", "decision": "ask", "shipped": False},
    },
    "instructions.get": {},
    "model.list": {},
    "usage.get": {},
}


async def _version_reads(socket: Path, store: Path) -> None:
    link = OwnerSocketClient(socket)
    try:
        assert isinstance(await link.hello(HELLO), LinkHelloReturns)
        files = _files(store)
        for call, params in VERSION_READS.items():
            answer = await link.read(call, params)
            fault = isinstance(answer, Refusal) and answer.reason == "service_fault"
            assert not fault, (call, answer)
            assert _files(store) == files, call
        usage = await link.read("usage.get", {})
        assert not isinstance(usage, Refusal), usage
        # The reader starts no coding, so it gives no coding limits.
        assert usage.get("coding_limits") is None
    finally:
        await link.close()


def test_the_reads_of_saved_versions_and_the_day_s_use_answer_in_the_reader(
    tmp_path: Path,
    short_tmp: Path,
    left_store: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _settings_with(tmp_path, left_store)
    socket = short_tmp / "reader.sock"
    assert _read_while(path, socket, _version_reads, monkeypatch) == 0


async def _status(socket: Path, cap_runs: int | None, log: str) -> None:
    link = OwnerSocketClient(socket)
    try:
        hello = await link.hello(HELLO)
        assert isinstance(hello, LinkHelloReturns), hello
        found = await link.read("status.get", {})
        assert not isinstance(found, Refusal), found
        status = found["status"]
        assert isinstance(status, dict)
        assert (status["state"], status["working"], status["asking"]) == (
            "not_running",
            [],
            [],
        )
        # The day's cap is the settings', as the service gives it. The
        # store's run was on the made-up clock's day, not today.
        today = status["today"]
        assert isinstance(today, dict)
        assert (today.get("cap_runs"), today["runs"]) == (cap_runs, 0)
        # The service's log, which a fault's line sends you to.
        assert status["log"] == log
    finally:
        await link.close()


def test_the_status_says_the_service_is_not_running_and_what_the_day_used(
    tmp_path: Path,
    short_tmp: Path,
    left_store: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _settings_with(tmp_path, left_store)
    config = load_config(Path(path))
    log = log_shown(config.service.instance)

    async def status(socket: Path, store: Path) -> None:
        await _status(socket, config.service.daily_runs, log)

    assert _read_while(path, short_tmp / "reader.sock", status, monkeypatch) == 0


def test_the_status_says_all_work_is_kept_here_as_your_settings_say(
    tmp_path: Path,
    short_tmp: Path,
    left_store: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _settings_with(tmp_path, left_store)
    owner = Owner(keep_here=True, keep_here_since="2026-11-25T18:00:00.000Z")
    assert write_owner(tmp_path / "store", owner) is None
    kept: list[object] = []

    async def status(socket: Path, store: Path) -> None:
        link = OwnerSocketClient(socket)
        try:
            hello = await link.hello(HELLO)
            assert isinstance(hello, LinkHelloReturns), hello
            found = await link.read("status.get", {})
            assert not isinstance(found, Refusal), found
            status = found["status"]
            assert isinstance(status, dict)
            kept.append(status["keep_here"])
        finally:
            await link.close()

    assert _read_while(path, short_tmp / "reader.sock", status, monkeypatch) == 0
    assert kept == [True]


def test_the_reader_does_not_start_while_another_process_holds_the_store(
    tmp_path: Path,
    short_tmp: Path,
    left_store: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = _settings_with(tmp_path, left_store)
    held = lock_store(tmp_path / "store")
    assert held is not None
    try:
        code = main(["--config", path, "reader", "--socket", str(short_tmp / "r")])
    finally:
        os.close(held)
    line = json.loads(capsys.readouterr().out)
    assert (code, line["ok"], line["reason"]) == (1, False, "store_in_use")
    assert not (short_tmp / "r").exists()


def test_a_store_that_cannot_be_read_is_said_in_the_line(
    tmp_path: Path, short_tmp: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = settings(tmp_path)
    code = main(["--config", path, "reader", "--socket", str(short_tmp / "r")])
    line = json.loads(capsys.readouterr().out)
    assert (code, line["ok"], line["reason"]) == (1, False, "store_unreadable")
    assert str(tmp_path / "store" / "state.db") in line["message"]


def test_the_lock_is_held_only_while_a_process_holds_it(tmp_path: Path) -> None:
    store = tmp_path / "store"
    assert service_holds(store) is False
    held = lock_store(store)
    assert held is not None
    assert service_holds(store) is True
    os.close(held)
    assert service_holds(store) is False
    # Trying the lock let it go: the service can still take it.
    again = lock_store(store)
    assert again is not None
    os.close(again)


async def _served(
    path: Path, ended: asyncio.Future[None], out: io.StringIO
) -> tuple[int, bool]:
    link = FakeService().connect
    socket = OwnerSocketServer(path, SystemClock(), os.getuid(), link)
    code = await serve_reader(socket, path, out, ended)
    return code, path.exists()


def test_a_stop_signal_ends_the_reader_and_takes_its_socket_away(
    short_tmp: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = short_tmp / "reader.sock"

    async def scene() -> tuple[int, bool]:
        never: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        served = asyncio.ensure_future(_served(path, never, io.StringIO()))
        await asyncio.to_thread(_wait_for, path)
        os.kill(os.getpid(), signal.SIGTERM)
        return await asyncio.wait_for(served, WAIT_S)

    assert asyncio.run(scene()) == (0, False)


class _StoppedAsItOpens(OwnerSocketServer):
    """The reader's socket, which sends a stop as it opens, before the line says so."""

    async def open(self) -> Failure | None:
        opened = await super().open()
        os.kill(os.getpid(), signal.SIGTERM)
        return opened


def test_a_stop_signal_as_the_socket_opens_ends_the_reader_and_takes_its_socket_away(
    short_tmp: Path,
) -> None:
    # A client that sees the socket file may stop the reader at once. A
    # signal the reader does not hear is caught here, so that the test
    # fails rather than end the whole run.
    path = short_tmp / "reader.sock"
    previous = signal.signal(signal.SIGTERM, lambda _number, _frame: None)

    async def scene() -> tuple[int, bool]:
        never: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        link = FakeService().connect
        socket = _StoppedAsItOpens(path, SystemClock(), os.getuid(), link)
        served = serve_reader(socket, path, io.StringIO(), never)
        return await asyncio.wait_for(served, WAIT_S), path.exists()

    try:
        assert asyncio.run(scene()) == (0, False)
    finally:
        signal.signal(signal.SIGTERM, previous)


def test_a_socket_that_does_not_open_is_said_in_the_line(short_tmp: Path) -> None:
    path = short_tmp / ("r" * 120)
    out = io.StringIO()

    async def scene() -> tuple[int, bool]:
        never: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        return await _served(path, never, out)

    assert asyncio.run(scene()) == (1, False)
    line = json.loads(out.getvalue())
    assert (line["ok"], line["reason"]) == (False, SOCKET_FAILED)
    assert "longer than" in line["message"]


def test_the_input_is_closed_once_its_other_end_is_closed() -> None:
    read_end, write_end = os.pipe()

    async def scene() -> bool:
        closed = asyncio.ensure_future(input_closed(read_end))
        os.write(write_end, b"what the app writes is let go\n")
        await asyncio.sleep(0.05)
        before = closed.done()
        os.close(write_end)
        await asyncio.wait_for(closed, WAIT_S)
        return before

    try:
        assert asyncio.run(scene()) is False
    finally:
        os.close(read_end)


@dataclass(frozen=True)
class _MadeUpParts:
    """A capability's own parts, made up for the test."""

    folder: Path


def sources_rollout(tmp_path: Path) -> FileRolloutLedger:
    """Give the rollout ledger of the store the reader reads."""
    return rollout_ledger(str(tmp_path / "store"))


def test_the_reader_asks_the_viewer_for_the_trace_of_a_run(
    tmp_path: Path,
    short_tmp: Path,
    left_store: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    whys: list[object] = []

    async def trace(socket: Path, store: Path) -> None:
        link = OwnerSocketClient(socket)
        try:
            assert isinstance(await link.hello(HELLO), LinkHelloReturns)
            [first, *_] = _run_ids(store)
            found = await link.read("record.trace", {"run": first})
            assert not isinstance(found, Refusal), found
            why = found["why_not"]
            assert isinstance(why, dict)
            whys.append(why["text"])
        finally:
            await link.close()

    with stand_in() as phoenix:
        shutil.copytree(left_store, tmp_path / "store")
        path = settings(tmp_path, phoenix.url)
        # Every span was sent, to a viewer that was emptied since.
        cursor = main_module.trace_cursor(load_config(Path(path)))
        assert asyncio.run(cursor.move(CursorMark(0, 0), 1_000_000)) is True
        code = _read_while(path, short_tmp / "reader.sock", trace, monkeypatch)
        assert code == 0
        assert len(phoenix.questions()) == 1
    assert whys == [GONE]


def _run_ids(store: Path) -> list[str]:
    with sqlite3.connect(f"file:{store / 'state.db'}?mode=ro", uri=True) as connection:
        rows = connection.execute(
            "SELECT run_id FROM events WHERE type = 'run_started' ORDER BY pos"
        )
        return [run_id for (run_id,) in rows]


def test_the_reader_runs_every_wire_with_no_service_and_its_handlers_find_the_parts(
    tmp_path: Path,
    short_tmp: Path,
    left_store: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _settings_with(tmp_path, left_store)
    heard: list[WireSources] = []
    contexts: list[LinkContext] = []

    def made_up(sources: WireSources) -> _MadeUpParts:
        heard.append(sources)
        return _MadeUpParts(sources.folder)

    def needs_the_service(sources: WireSources) -> None:
        # A capability that cannot serve without the running service.
        assert sources.service is None

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    monkeypatch.setattr(main_module, "WIRES", (made_up, needs_the_service))
    monkeypatch.setattr(reader_module, "LinkService", linked)

    marks: list[str] = []

    async def hello_and_watch(socket: Path, store: Path) -> None:
        link = OwnerSocketClient(socket)
        try:
            assert isinstance(await link.hello(HELLO), LinkHelloReturns)
            watch = await link.watch(None)
            assert not isinstance(watch, Refusal), watch
            marks.append(watch.snapshot.revs["settings"])
            await watch.stream.close()
        finally:
            await link.close()

    socket = short_tmp / "reader.sock"
    assert _read_while(path, socket, hello_and_watch, monkeypatch) == 0
    # The settings' mark shows the draft and the version in use, as the
    # service's does.
    versions = asyncio.run(
        versions_shown(Path(path), sources_rollout(tmp_path), draft_now)
    )
    owner = read_owner(tmp_path / "store")
    assert not isinstance(versions, Failure), versions
    assert not isinstance(owner, Failure), owner
    assert marks == [settings_mark(owner, versions)]
    [sources] = heard
    assert sources.service is None
    assert sources.settings_file == Path(path)
    assert sources.folder == tmp_path / "store"
    assert sources.config == load_config(Path(path))
    assert isinstance(sources.configs, FileConfigStore)
    assert isinstance(sources.rollout, FileRolloutLedger)
    # The reader reads the loop where the service would, so the improvement
    # calls' reads are served there too.
    built = sources.built.get(LoopBuilt)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    read = built.read()
    assert not isinstance(read, Failure), read
    assert read.settings_file == Path(path)
    # The made-up home has no bench folder yet, and reading makes none.
    assert read.ledger is None
    assert not (tmp_path / "home").exists()
    assert wire_improvement(sources) == ImprovementParts(
        built.read, built.folder, built.ids, built.trying, sources.code_revision
    )
    # A move would write your folder where the settings put it.
    assert built.folder.own_dir == Path(sources.config.context.own_dir)
    # The sites are the settings', and their sign-ins are read from the
    # Keychain main built.
    keychain = sources.built.get(SiteSecrets).secrets
    browser = sources.config.browser
    sites = wire_sites(sources)
    assert sites is not None and sites.secrets is keychain
    assert sites.sites == (() if browser is None else tuple(browser.sites))
    # The connectors are read from your folder and the store, as the
    # service reads them.
    connectors = wire_connectors(sources)
    assert connectors is not None
    assert (connectors.own_dir, connectors.store_dir) == (
        sources.config.context.own_dir,
        sources.config.store.dir,
    )
    assert connectors.sources is sources.built.get(ConnectorSources)
    # The bench's book, where the comparisons of models are kept.
    assert isinstance(sources.bench_ledger, FileLedger)
    [context] = contexts
    assert context.own.get(_MadeUpParts) == _MadeUpParts(tmp_path / "store")


def test_the_reader_wires_the_folders_the_search_and_nothing_that_writes(
    tmp_path: Path,
    short_tmp: Path,
    left_store: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _settings_with(tmp_path, left_store)
    contexts: list[LinkContext] = []

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    monkeypatch.setattr(reader_module, "LinkService", linked)

    async def hello_only(socket: Path, store: Path) -> None:
        link = OwnerSocketClient(socket)
        try:
            assert isinstance(await link.hello(HELLO), LinkHelloReturns)
        finally:
            await link.close()

    assert _read_while(path, short_tmp / "reader.sock", hello_only, monkeypatch) == 0
    [context] = contexts
    assert isinstance(context.own.get(FolderParts).store, SqliteFolderStore)
    assert isinstance(context.own.get(PutOffParts).store, SqlitePutOffStore)
    # A search only reads, so the reader has its parts too.
    search = context.own.get(SearchParts)
    assert isinstance(search.sessions, SqliteSessionSearch)
    assert isinstance(search.artifacts, SqliteArtifactLibrary)
    # The reader moves, exports and takes back nothing, so it has no parts
    # for any of them.
    assert context.own.find(ReplyPlaceParts) is None
    assert context.own.find(ManageSessionsParts) is None
    assert context.own.find(SafeModeParts) is None
    # The reader shows the copies there are, knows no holder of one, and
    # starts no session, so it lists no repository to pick.
    coding = context.own.get(LinkCoding)
    assert coding.copies() is not None
    assert coding.holders() is None
    assert isinstance(coding.host(), NoCoding)


def test_the_reader_works_an_undo_out_on_its_own_parts_with_no_lane(
    tmp_path: Path,
    short_tmp: Path,
    left_store: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _settings_with(tmp_path, left_store)
    # Not in the settings file's folder, which a work folder may not be.
    work = short_tmp / "work"
    work.mkdir()
    text = Path(path).read_text()
    Path(path).write_text(text.replace('"~/lamplighter-work"', f'"{work}"'))
    contexts: list[LinkContext] = []

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    monkeypatch.setattr(reader_module, "LinkService", linked)

    async def hello_only(socket: Path, store: Path) -> None:
        link = OwnerSocketClient(socket)
        try:
            assert isinstance(await link.hello(HELLO), LinkHelloReturns)
        finally:
            await link.close()

    assert _read_while(path, short_tmp / "reader.sock", hello_only, monkeypatch) == 0
    [context] = contexts
    undo = context.own.get(UndoParts)
    # No service carries an undo out here, so a plan is the reader's own.
    assert undo.service() is None
    assert undo.own is not None and undo.planner() is undo.own
    assert context.own.get(QuietLanes).workers() is None
