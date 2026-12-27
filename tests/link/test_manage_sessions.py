"""You name, file and export a session, through the act runner.

The stores are the real SQLite ones on one file, as the service has them.
What a client then sees of the session is read back through the fold.
"""

import asyncio
import dataclasses
import json
import os
import shutil
import sqlite3
from collections.abc import Callable, Coroutine, Set
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal, cast

import pytest

from lamplighter.adapters import FileBlobStore
from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteEventLog,
    SqliteFolderStore,
    SqliteInbox,
    SqliteLinkStore,
    SqliteOutbox,
    export_folder_name,
)
from lamplighter.app.file_sweep import FileSweep
from lamplighter.app.link import ACTS, ActRunner, LinkContext, RunnerParts, SignalHub
from lamplighter.app.link.folders import FolderParts
from lamplighter.app.link.manage_sessions import (
    ANSWER_FIRST,
    SIGN_IN_FIRST,
    Exported,
    ManageSessionsParts,
)
from lamplighter.app.link.own_parts import OwnParts, WireSources
from lamplighter.app.link.quiet_lanes import GOING_ON, THIS_CHAT, QuietLanes
from lamplighter.app.link.session_now import session_now
from lamplighter.app.link.wire_manage_sessions import wire_manage_sessions
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.core import JobSessions, ReplyPlaces, Worker
from lamplighter.core.deleted_session import deleted_notice
from lamplighter.core.event_types import (
    READ_VERSION,
    REPLY_READY,
    SESSION_DELETED,
    SESSION_NAMED,
    SESSION_STARTED,
    SIGN_IN_AWAITED,
)
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import (
    AUDIT_FOLDER,
    RUN_STARTED,
    Event,
    Failure,
    Inbound,
    NewEvent,
    Outbound,
    Sender,
    ToolCallPart,
    service_session_id,
    side_log_id,
    to_plain,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    FolderCreateParams,
    Place,
    SessionDeleteParams,
    SessionExportParams,
    SessionFileParams,
    SessionRenameParams,
    Status,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.made_events import Log
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.link.test_quiet_lanes import Lane
from tests.sqlite.helpers import opened

LIMIT = 200_000
CHAT = "sess-chat"
CLIENT = "Made-up Mac app"


async def _no_status() -> Status | Failure:
    raise AssertionError("naming a session reads no status")


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


@dataclass
class Bench:
    """The log, the inbox, and the runner with the link's own acts."""

    clock: FakeClock
    log: SqliteEventLog
    inbox: SqliteInbox
    runner: ActRunner
    context: LinkContext
    blobs: FileBlobStore
    sweeping: FileSweep
    swept: list[Set[str]]
    asked: list[int]
    connection: sqlite3.Connection
    runner_parts: RunnerParts

    def with_parts(self, parts: ManageSessionsParts) -> None:
        """Run the acts from now on with these parts for whole sessions."""
        self._with_own(parts, self.context.own.get(QuietLanes))

    def with_lanes(self, lanes: QuietLanes) -> None:
        """Run the acts from now on beside these lanes."""
        self._with_own(self.context.own.get(ManageSessionsParts), lanes)

    def _with_own(self, parts: ManageSessionsParts, lanes: QuietLanes) -> None:
        folders = self.context.own.get(FolderParts)
        own = OwnParts([folders, parts, lanes])
        self.context = dataclasses.replace(self.context, own=own)
        self.runner = ActRunner(self.context, self.runner_parts, ACTS, LEVELS)

    def started(self, session_id: str) -> None:
        """Begin a made-up chat on the Mac."""
        payload: JsonObject = {
            "channel": "mac",
            "conversation": session_id,
            "mode": "auto",
        }
        self.save(session_id, SESSION_STARTED, payload)

    def save(self, stream: str, kind: str, payload: JsonObject, **more: Any) -> None:
        """Save one made-up event at the end of a stream."""
        held = run(self.log.read(stream, 0))
        assert not isinstance(held, Failure), held
        at = utc_text(self.clock.now())
        event = NewEvent(kind, READ_VERSION.get(kind, 1), payload, at, **more)
        assert not isinstance(run(self.log.append(stream, [event], len(held))), Failure)

    def waiting(self, session_id: str) -> None:
        """Put a first message in the inbox, which no run has taken yet."""
        assert not isinstance(run(self.inbox.accept(self.message(session_id))), Failure)

    def message(self, session_id: str) -> Inbound:
        """Give a made-up message of yours to the session, from the Mac."""
        now = utc_text(self.clock.now())
        return Inbound(
            channel="mac",
            native_id="n-1",
            conversation=session_id,
            sender=Sender(id="owner", verified=True),
            kind="message",
            text="Plan the trip.",
            sent_at=now,
            received_at=now,
        )

    def named(self, session_id: str) -> list[JsonObject]:
        """Give the payload of each `session_named` in the session's side log."""
        found = run(self.log.read(side_log_id(session_id), 0))
        assert not isinstance(found, Failure), found
        return [event.payload for event in found if event.type == SESSION_NAMED]

    def shown(self, session_id: str) -> records.Session:
        """Give the session as a client is shown it now."""
        head = run(self.log.head())
        assert not isinstance(head, Failure)
        found = run(session_now(self.context, session_id, head))
        assert found is not None and not isinstance(found, Failure), found
        return found.session

    def act(self, call: str, params: object) -> object:
        """Run one act as the Mac app."""
        return run(self.runner.run(call, params, CLIENT))

    def request(self) -> str:
        """Give a new request id."""
        self.asked[0] += 1
        return f"req-{self.asked[0]}"

    def rename(self, session_id: str, name: str | None) -> object:
        """Name a session, or take its name away, under a new request id."""
        params = SessionRenameParams(
            session=session_id, name=name, request_id=self.request()
        )
        return self.act("session.rename", params)

    def file(self, session_id: str, folder: str | None) -> object:
        """File a session, or take it out, under a new request id."""
        params = SessionFileParams(
            session=session_id, folder=folder, request_id=self.request()
        )
        return self.act("session.file", params)

    def export(self, session_id: str, to: Path, request_id: str = "") -> object:
        """Export a session into a folder, under a new request id unless given one."""
        params = SessionExportParams(
            session=session_id, to=str(to), request_id=request_id or self.request()
        )
        return self.act("session.export", params)

    def delete(
        self,
        session_id: str,
        to: Path,
        expect: int | None = None,
        request_id: str = "",
    ) -> object:
        """Delete a session as shown now, unless told another place."""
        if expect is None:
            expect = self.shown(session_id).newest_pos or 0
        params = SessionDeleteParams(
            session=session_id,
            export_to=str(to),
            expect=expect,
            request_id=request_id or self.request(),
        )
        return self.act("session.delete", params)

    def rows_of(self, session_id: str) -> dict[str, int]:
        """Count the rows that still name a session, by table."""
        counts = {
            table: self.connection.execute(
                f"SELECT count(*) FROM {table} WHERE session_id IN (?, ?)",
                (session_id, side_log_id(session_id)),
            ).fetchone()[0]
            for table in ("events", "outbox", "act_requests", "operations")
        }
        return {table: count for table, count in counts.items() if count}

    def folder(self, name: str) -> str:
        """Make a folder and give its id."""
        params = FolderCreateParams(name=name, request_id=self.request())
        made = cast(JsonObject, self.act("folder.create", params))
        folder = made["folder"]
        assert isinstance(folder, dict) and isinstance(folder["id"], str)
        return folder["id"]


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    connection: sqlite3.Connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    inbox = SqliteInbox(connection, LIMIT)
    hub = SignalHub()
    folders = FolderParts(
        SqliteFolderStore(connection), SqliteLinkStore(connection), CountingIds("f")
    )
    blobs = FileBlobStore(tmp_path / "blobs", clock, LIMIT)
    # The service's own wire, given only what it reads of the service.
    running = SimpleNamespace(
        opened=SimpleNamespace(stores=SimpleNamespace(blobs=blobs))
    )
    stores = SimpleNamespace(connection=connection)
    swept: list[Set[str]] = []

    async def sweep(deleted: Set[str]) -> bool | Failure:
        swept.append(deleted)
        return True

    sweeping = FileSweep(sweep, clock)
    sources = SimpleNamespace(
        clock=clock,
        stores=stores,
        service=running,
        folder=tmp_path,
        built=OwnParts([sweeping]),
    )
    exports = wire_manage_sessions(cast(WireSources, sources))
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=inbox,
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        outbox=SqliteOutbox(connection, clock, LIMIT),
        places=ReplyPlaces(log, JobSessions(InMemoryJobLedger())),
        clock=clock,
        settings=settings_parts(),
        operations=no_long_work(hub),
        # With no lanes, as in a test with no worker, a delete runs at once.
        own=OwnParts([folders, exports, QuietLanes(lambda: None, tuple, clock)]),
    )
    parts = RunnerParts(
        acts=SqliteActStore(connection, clock, LIMIT),
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    runner = ActRunner(context, parts, ACTS, LEVELS)
    return Bench(
        clock,
        log,
        inbox,
        runner,
        context,
        blobs,
        sweeping,
        swept,
        [0],
        connection,
        parts,
    )


def _at_pos(found: object, bench: Bench) -> None:
    assert isinstance(found, dict), found
    assert found["at_pos"] == run(bench.log.head())


def _refused(found: object, reason: str) -> None:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found


# Naming.


def test_a_name_is_saved_alone_and_shown(bench: Bench) -> None:
    bench.started(CHAT)
    _at_pos(bench.rename(CHAT, "  Trip plans "), bench)
    assert bench.named(CHAT) == [{"session": CHAT, "name": "Trip plans"}]
    assert bench.shown(CHAT).name == "Trip plans"


def test_a_name_taken_away_is_a_null_name(bench: Bench) -> None:
    bench.started(CHAT)
    bench.rename(CHAT, "Trip plans")
    bench.rename(CHAT, None)
    assert bench.named(CHAT)[-1] == {"session": CHAT, "name": None}
    assert bench.shown(CHAT).name is None


def test_the_same_name_saves_nothing(bench: Bench) -> None:
    bench.started(CHAT)
    bench.rename(CHAT, "Trip plans")
    _at_pos(bench.rename(CHAT, "Trip plans"), bench)
    bench.rename(CHAT, None)
    bench.rename(CHAT, None)
    assert len(bench.named(CHAT)) == 2


@pytest.mark.parametrize("name", ["", "  ", "Two\nlines", "n" * 201])
def test_a_name_that_is_no_name_is_refused(bench: Bench, name: str) -> None:
    bench.started(CHAT)
    _refused(bench.rename(CHAT, name), "bad_request")
    assert bench.named(CHAT) == []


def test_a_session_whose_message_waits_is_named_before_it_begins(
    bench: Bench,
) -> None:
    bench.waiting(CHAT)
    bench.rename(CHAT, "Trip plans")
    assert bench.shown(CHAT).name == "Trip plans"
    bench.started(CHAT)
    assert bench.shown(CHAT).name == "Trip plans"


def test_a_session_that_is_not_there_is_not_named(bench: Bench) -> None:
    _refused(bench.rename("sess-gone", "Trip plans"), "no_such")
    assert bench.named("sess-gone") == []


# Filing.


def test_a_session_is_filed_and_shown_in_its_folder(bench: Bench) -> None:
    bench.started(CHAT)
    trips = bench.folder("Trips")
    _at_pos(bench.file(CHAT, trips), bench)
    assert bench.named(CHAT) == [{"session": CHAT, "folder": trips}]
    assert bench.shown(CHAT).folder == trips


def test_a_session_taken_out_of_its_folder_keeps_its_name(bench: Bench) -> None:
    bench.started(CHAT)
    trips = bench.folder("Trips")
    bench.rename(CHAT, "Trip plans")
    bench.file(CHAT, trips)
    bench.file(CHAT, None)
    shown = bench.shown(CHAT)
    assert (shown.name, shown.folder) == ("Trip plans", None)


def test_a_name_leaves_the_folder_as_it_was(bench: Bench) -> None:
    bench.started(CHAT)
    trips = bench.folder("Trips")
    bench.file(CHAT, trips)
    bench.rename(CHAT, "Trip plans")
    assert bench.shown(CHAT).folder == trips


def test_the_same_folder_saves_nothing(bench: Bench) -> None:
    bench.started(CHAT)
    trips = bench.folder("Trips")
    bench.file(CHAT, trips)
    bench.file(CHAT, trips)
    bench.file(CHAT, None)
    bench.file(CHAT, None)
    assert len(bench.named(CHAT)) == 2


def test_a_folder_that_is_not_there_is_refused(bench: Bench) -> None:
    bench.started(CHAT)
    _refused(bench.file(CHAT, "f-gone"), "no_such")
    assert bench.named(CHAT) == []


def test_a_session_that_is_not_there_is_not_filed(bench: Bench) -> None:
    trips = bench.folder("Trips")
    _refused(bench.file("sess-gone", trips), "no_such")


def test_a_repeated_filing_gives_its_first_answer(bench: Bench) -> None:
    bench.started(CHAT)
    trips = bench.folder("Trips")
    params = SessionFileParams(session=CHAT, folder=trips, request_id="req-same")
    bench.act("session.file", params)
    bench.file(CHAT, None)
    # The repeat answers at the log's head now, and files nothing again.
    _at_pos(bench.act("session.file", params), bench)
    assert bench.shown(CHAT).folder is None
    assert len(bench.named(CHAT)) == 2


# Exporting.


def _exported(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, found)


def _files_in(folder: Path) -> dict[str, int]:
    return {
        str(path.relative_to(folder)): path.stat().st_size
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def test_an_export_is_written_in_its_own_folder_and_measured(
    bench: Bench, tmp_path: Path
) -> None:
    bench.started(CHAT)
    bench.save(CHAT, "note", {"text": "made up"})
    to = tmp_path / "exports"
    to.mkdir()
    answer = _exported(bench.export(CHAT, to, request_id="req-export-1"))
    folder = to / export_folder_name(CHAT, "req-export-1")
    assert answer["path"] == str(folder)
    assert answer["events"] == 2
    assert answer["at_pos"] == run(bench.log.head())
    files = _files_in(folder)
    assert "manifest.json" in files
    assert answer["bytes"] == sum(files.values())


def test_a_repeated_export_finds_its_first_folder_whole(
    bench: Bench, tmp_path: Path
) -> None:
    bench.started(CHAT)
    first = _exported(bench.export(CHAT, tmp_path, request_id="req-same"))
    written = _files_in(Path(str(first["path"])))
    again = _exported(bench.export(CHAT, tmp_path, request_id="req-same"))
    assert {**again, "at_pos": 0} == {**first, "at_pos": 0}
    assert _files_in(Path(str(first["path"]))) == written


def test_an_export_cut_off_part_way_is_written_again(
    bench: Bench, tmp_path: Path
) -> None:
    # A kill left the folder without its list of contents.
    bench.started(CHAT)
    cut = tmp_path / export_folder_name(CHAT, "req-cut0")
    cut.mkdir()
    (cut / "events.jsonl").write_text("half a line")
    answer = _exported(bench.export(CHAT, tmp_path, request_id="req-cut0"))
    assert answer["path"] == str(cut)
    assert (cut / "manifest.json").is_file()
    assert (cut / "events.jsonl").read_text() != "half a line"


def test_an_export_makes_its_folder_where_the_folder_above_is_there(
    bench: Bench, tmp_path: Path
) -> None:
    # The app offers a folder in the owner's home before any export made it.
    bench.started(CHAT)
    to = tmp_path / "Made-up exports"
    answer = _exported(bench.export(CHAT, to, request_id="req-new-1"))
    assert answer["path"] == str(to / export_folder_name(CHAT, "req-new-1"))
    assert to.is_dir()


def test_a_delete_makes_its_export_folder_where_the_folder_above_is_there(
    bench: Bench, tmp_path: Path
) -> None:
    bench.started(CHAT)
    to = tmp_path / "Made-up exports"
    answer = _exported(bench.delete(CHAT, to, request_id="req-new-2"))
    assert answer["path"] == str(to / export_folder_name(CHAT, "req-new-2"))


# Root may write in any folder, so a folder it may not write in cannot be
# made for it; the build machines and the Mac run the tests as a user.
_READ_ONLY = pytest.param(
    "read only",
    marks=pytest.mark.skipif(os.geteuid() == 0, reason="root writes anywhere"),
)


@pytest.mark.parametrize("where", ["relative", "missing", "a file", _READ_ONLY])
def test_a_folder_the_service_cannot_write_in_is_refused(
    bench: Bench, tmp_path: Path, where: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A relative path names a folder that is there, but the service's own
    # working folder is not one you chose.
    monkeypatch.chdir(tmp_path)
    (tmp_path / "exports").mkdir()
    bench.started(CHAT)
    to = {
        "relative": Path("exports"),
        "missing": tmp_path / "missing" / "deeper",
        "a file": tmp_path / "a-file",
        "read only": tmp_path / "read-only",
    }[where]
    if where == "a file":
        to.write_text("not a folder")
    if where == "read only":
        to.mkdir(mode=0o500)
    _refused(bench.export(CHAT, to), "bad_request")
    assert list(tmp_path.glob("**/sess-cha-*")) == []
    if where == "read only":
        os.chmod(to, 0o700)


def test_a_session_whose_message_waits_has_nothing_to_export(
    bench: Bench, tmp_path: Path
) -> None:
    bench.waiting(CHAT)
    _refused(bench.export(CHAT, tmp_path), "bad_request")
    assert list(tmp_path.glob("sess-cha-*")) == []


def test_a_session_that_is_not_there_is_not_exported(
    bench: Bench, tmp_path: Path
) -> None:
    _refused(bench.export("sess-gone", tmp_path), "no_such")


# Deleting.


def _run_started(bench: Bench, session_id: str) -> None:
    payload: JsonObject = {
        "config_id": "config-1",
        "code_revision": "0a1b2c3",
        "trigger": "message",
        "attempt": 1,
        "check": {"name": "none"},
        "private": False,
    }
    bench.save(session_id, RUN_STARTED, payload, run_id="run-1")


def _service_events(bench: Bench) -> list[tuple[str, JsonObject]]:
    found = run(bench.log.read(service_session_id(), 0))
    assert not isinstance(found, Failure), found
    return [(event.type, event.payload) for event in found]


def test_a_chat_that_holds_the_hash_of_a_saved_file_is_deleted_with_its_copy(
    bench: Bench, tmp_path: Path
) -> None:
    # A chat begun with no memory holds the hash of no bytes, and another
    # chat's command may have saved an empty file.
    empty = run(bench.blobs.put(b"", "application/octet-stream"))
    assert not isinstance(empty, Failure), empty
    bench.started(CHAT)
    bench.save(CHAT, "memory_snapshot", {"text": "", "hash": empty.sha256})
    answer = _exported(bench.delete(CHAT, tmp_path, request_id="req-delete-1"))
    copied = Path(str(answer["path"])) / "blobs" / empty.sha256
    assert copied.read_bytes() == b""
    events = run(bench.log.read(CHAT, 0))
    assert events == ()


def test_a_delete_exports_then_removes_every_row_and_says_so(
    bench: Bench, tmp_path: Path
) -> None:
    bench.started(CHAT)
    bench.save(CHAT, "note", {"text": "made up"})
    assert bench.rename(CHAT, "Porto trip") is not None
    answer = _exported(bench.delete(CHAT, tmp_path, request_id="req-delete-1"))
    folder = tmp_path / export_folder_name(CHAT, "req-delete-1")
    assert answer["path"] == str(folder)
    assert answer["events"] == 2
    assert answer["at_pos"] == run(bench.log.head())
    files = _files_in(folder)
    rows = {name: size for name, size in files.items() if "/" not in name}
    rows.pop("manifest.json")
    assert answer["bytes"] == sum(rows.values())
    assert bench.rows_of(CHAT) == {}
    [(kind, payload)] = _service_events(bench)[1:]
    assert kind == SESSION_DELETED
    assert payload == {
        "session": CHAT,
        "events": 2,
        "exported_to": str(folder),
        "out_id": deleted_notice(CHAT, str(folder)).out_id,
    }
    notice = run(bench.context.outbox.row(str(payload["out_id"])))
    assert not isinstance(notice, Failure) and notice is not None
    assert (notice.place, notice.session_id) == ("mac", service_session_id())


def test_the_request_of_a_delete_names_no_session(bench: Bench, tmp_path: Path) -> None:
    # So no row of the deleted session is left, the act's own included,
    # and a repeat still finds its first answer.
    bench.started(CHAT)
    first = _exported(bench.delete(CHAT, tmp_path, request_id="req-once"))
    again = _exported(bench.delete(CHAT, tmp_path, expect=1, request_id="req-once"))
    assert {**again, "at_pos": 0} == {**first, "at_pos": 0}
    assert again["at_pos"] == run(bench.log.head())
    assert bench.rows_of(CHAT) == {}


def test_a_delete_removes_the_session_s_audit_packets(
    bench: Bench, tmp_path: Path
) -> None:
    packets = tmp_path / AUDIT_FOLDER / CHAT
    packets.mkdir(parents=True)
    (packets / "run-1.txt").write_text("made-up packet")
    bench.started(CHAT)
    to = tmp_path / "exports"
    to.mkdir()
    _exported(bench.delete(CHAT, to))
    assert not packets.exists()


def test_a_repeat_clears_what_a_kill_after_the_save_left(
    bench: Bench, tmp_path: Path
) -> None:
    bench.started(CHAT)
    _exported(bench.delete(CHAT, tmp_path, request_id="req-kill"))
    # A packet the first call's clearing never reached.
    packets = tmp_path / AUDIT_FOLDER / CHAT
    packets.mkdir(parents=True)
    _exported(bench.delete(CHAT, tmp_path, expect=1, request_id="req-kill"))
    assert not packets.exists()


def test_a_delete_has_its_files_swept_and_a_repeat_does_again(
    bench: Bench, tmp_path: Path
) -> None:
    put = run(bench.blobs.put(b"a made-up image", "image/png"))
    assert not isinstance(put, Failure), put
    bench.started(CHAT)
    bench.save(CHAT, "note", {"file": to_plain(put)})
    _exported(bench.delete(CHAT, tmp_path, request_id="req-files"))
    run(bench.sweeping(0.0))
    # A kill before the sweep loses what it was told, so the repeat tells it.
    _exported(bench.delete(CHAT, tmp_path, expect=1, request_id="req-files"))
    run(bench.sweeping(0.0))
    assert bench.swept == [{put.sha256}, {put.sha256}]
    # A repeat after you moved the export has nothing to tell.
    shutil.rmtree(tmp_path / export_folder_name(CHAT, "req-files"))
    _exported(bench.delete(CHAT, tmp_path, expect=1, request_id="req-files"))
    run(bench.sweeping(0.0))
    assert len(bench.swept) == 2


def test_a_session_that_moved_on_since_you_saw_it_is_not_deleted(
    bench: Bench, tmp_path: Path
) -> None:
    bench.started(CHAT)
    seen = bench.shown(CHAT).newest_pos
    reply: JsonObject = {
        "text": "Came in after.",
        "kind": "reply",
        "held": False,
        "footer": None,
        "differs": False,
    }
    bench.save(CHAT, REPLY_READY, reply)
    _refused(bench.delete(CHAT, tmp_path, expect=seen), "changed_since_shown")
    assert list(tmp_path.glob("sess-cha-*")) == []
    assert "events" in bench.rows_of(CHAT)


def test_a_name_given_since_you_saw_it_does_not_count_as_a_change(
    bench: Bench, tmp_path: Path
) -> None:
    # The side log holds your own acts on the session, which are no news.
    bench.started(CHAT)
    seen = bench.shown(CHAT).newest_pos
    assert bench.rename(CHAT, "Porto trip") is not None
    _exported(bench.delete(CHAT, tmp_path, expect=seen))


def _waits_for_a_sign_in(log: Log) -> list[Event]:
    return [log.in_run(SIGN_IN_AWAITED, {"servers": ["mail"]})]


def _waits_for_an_answer(log: Log) -> list[Event]:
    call = ToolCallPart(id="call-1", name="write_file", arguments={"path": "a.txt"})
    # The reply is the session's third event, after its start and its run's.
    return [log.replied(call), log.question(reply_seq=3)]


def _works(log: Log) -> list[Event]:
    return []


@pytest.mark.parametrize(
    ("waits", "words"),
    [
        (_works, GOING_ON.format(chats=THIS_CHAT)),
        (_waits_for_a_sign_in, SIGN_IN_FIRST),
        (_waits_for_an_answer, ANSWER_FIRST),
    ],
)
def test_a_session_with_an_open_run_is_not_deleted_and_says_why(
    bench: Bench, tmp_path: Path, waits: Callable[[Log], list[Event]], words: str
) -> None:
    bench.started(CHAT)
    _run_started(bench, CHAT)
    for event in waits(Log()):
        bench.save(CHAT, event.type, event.payload, run_id="run-1")
    refused = bench.delete(CHAT, tmp_path)
    _refused(refused, "run_open")
    assert isinstance(refused, Refusal)
    assert refused.message.text == words
    assert list(tmp_path.glob("sess-cha-*")) == []


def test_a_turn_going_on_too_long_deletes_nothing(bench: Bench, tmp_path: Path) -> None:
    bench.started(CHAT)
    chat, code = Lane(), Lane()
    lanes = WorkerLanes({"chat": cast(Worker, chat), "code": cast(Worker, code)})
    bench.with_lanes(QuietLanes(lambda: lanes, lambda: (CHAT,), bench.clock))
    seen = bench.shown(CHAT).newest_pos or 0
    params = SessionDeleteParams(
        session=CHAT, export_to=str(tmp_path), expect=seen, request_id="del-1"
    )

    async def scene() -> object:
        async with chat.turn:
            return await bench.runner.run("session.delete", params, CLIENT)

    refused = asyncio.run(scene())
    _refused(refused, "work_going_on")
    assert isinstance(refused, Refusal)
    assert "this chat" in refused.message.text
    assert list(tmp_path.glob("sess-cha-*")) == []
    assert bench.rows_of(CHAT)["events"] > 0
    # With the lanes quiet, the same request deletes the session.
    _exported(bench.act("session.delete", params))
    assert bench.rows_of(CHAT) == {}


def test_a_session_whose_message_still_waits_is_not_deleted(
    bench: Bench, tmp_path: Path
) -> None:
    bench.started(CHAT)
    bench.waiting(CHAT)
    _refused(bench.delete(CHAT, tmp_path), "not_settled")
    assert list(tmp_path.glob("sess-cha-*")) == []


def test_a_message_that_comes_in_after_the_export_stops_the_delete(
    bench: Bench, tmp_path: Path
) -> None:
    # The phone's intake does not wait for the act's lock.
    bench.started(CHAT)
    parts = bench.context.own.get(ManageSessionsParts)

    async def then_a_message(
        session_id: str, folder: Path
    ) -> Exported | Refusal | Failure:
        exported = await parts.export(session_id, folder)
        assert not isinstance(await bench.inbox.accept(bench.message(CHAT)), Failure)
        return exported

    bench.with_parts(dataclasses.replace(parts, export=then_a_message))
    _refused(bench.delete(CHAT, tmp_path), "changed_since_shown")
    assert "events" in bench.rows_of(CHAT)
    assert _service_events(bench) == []


def test_a_session_that_is_not_there_is_not_deleted(
    bench: Bench, tmp_path: Path
) -> None:
    _refused(bench.delete("sess-gone", tmp_path, expect=1), "no_such")


def test_a_delete_into_a_folder_the_service_cannot_write_in_is_refused(
    bench: Bench, tmp_path: Path
) -> None:
    bench.started(CHAT)
    _refused(bench.delete(CHAT, tmp_path / "missing" / "deeper"), "bad_request")
    assert "events" in bench.rows_of(CHAT)


def test_the_service_s_own_session_is_not_deleted(bench: Bench, tmp_path: Path) -> None:
    # It holds the notices, the one that a session was deleted among them.
    bench.started(CHAT)
    _exported(bench.delete(CHAT, tmp_path))
    _refused(bench.delete(service_session_id(), tmp_path), "bad_request")
    assert len(_service_events(bench)) == 2


def _message_waits(
    bench: Bench, place: Place | None = None, kind: Literal["reply", "notice"] = "reply"
) -> str:
    # A message of the chat that nothing has sent or shown yet.
    out = Outbound(
        out_id="a" * 64, session_id=CHAT, kind=kind, text="Soon.", place=place
    )
    assert not isinstance(run(bench.context.outbox.enqueue(out)), Failure)
    return out.out_id


def test_a_session_with_a_message_not_yet_sent_to_the_phone_is_not_deleted(
    bench: Bench, tmp_path: Path
) -> None:
    bench.started(CHAT)
    _message_waits(bench, "phone")
    _refused(bench.delete(CHAT, tmp_path), "not_settled")
    assert list(tmp_path.glob("sess-cha-*")) == []


def test_a_session_is_deleted_with_a_reply_the_mac_has_not_shown(
    bench: Bench, tmp_path: Path
) -> None:
    # You need not open a chat to delete it. The export keeps the reply.
    bench.started(CHAT)
    _message_waits(bench)
    answer = _exported(bench.delete(CHAT, tmp_path))
    assert bench.rows_of(CHAT) == {}
    kept = (Path(str(answer["path"])) / "outbox.jsonl").read_text()
    assert json.loads(kept)["outbound"]["text"] == "Soon."


def test_a_notice_the_sender_is_about_to_mark_sent_holds_its_session(
    bench: Bench, tmp_path: Path
) -> None:
    # The sender may hold the row already, and a row gone when it marks it
    # ends the service.
    bench.started(CHAT)
    _message_waits(bench, kind="notice")
    _refused(bench.delete(CHAT, tmp_path), "not_settled")
    assert bench.rows_of(CHAT)["outbox"] == 1


def test_a_reply_that_may_be_on_its_way_to_the_phone_holds_a_session_now_on_the_mac(
    bench: Bench, tmp_path: Path
) -> None:
    bench.started(CHAT)
    out_id = _message_waits(bench)
    assert run(bench.context.outbox.start_send(out_id)) is None
    _refused(bench.delete(CHAT, tmp_path), "not_settled")
    assert bench.rows_of(CHAT)["outbox"] == 1


def test_a_reply_saved_after_the_export_stops_the_delete(
    bench: Bench, tmp_path: Path
) -> None:
    # The lane writes the session's own stream without the act's lock.
    bench.started(CHAT)
    parts = bench.context.own.get(ManageSessionsParts)

    async def then_a_reply(
        session_id: str, folder: Path
    ) -> Exported | Refusal | Failure:
        exported = await parts.export(session_id, folder)
        payload: JsonObject = {"text": "Late.", "kind": "reply", "held": False}
        event = NewEvent(
            REPLY_READY, READ_VERSION[REPLY_READY], payload, "2026-11-26T07:40:00.000Z"
        )
        assert not isinstance(await bench.log.append(CHAT, [event], 1), Failure)
        return exported

    bench.with_parts(dataclasses.replace(parts, export=then_a_reply))
    _refused(bench.delete(CHAT, tmp_path), "changed_since_shown")
    assert bench.rows_of(CHAT) == {"events": 2}
    assert _service_events(bench) == []
