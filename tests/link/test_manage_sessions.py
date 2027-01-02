"""You name, file and export a session, through the act runner.

The stores are the real SQLite ones on one file, as the service has them.
What a client then sees of the session is read back through the fold.
"""

import asyncio
import dataclasses
import os
import sqlite3
from collections.abc import Callable, Coroutine, Set
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal, cast

import pytest

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader, FileBlobStore
from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.adapters.in_memory.memory_store import InMemoryMemoryStore
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteDeletedStore,
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteFolderStore,
    SqliteInbox,
    SqliteJobLedger,
    SqliteJobStore,
    SqliteLinkStore,
    SqliteOutbox,
    export_folder_name,
)
from lamplighter.app.comment_delete import CommentDelete, CommentHelpers
from lamplighter.app.file_sweep import FileSweep
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link import ACTS, ActRunner, LinkContext, RunnerParts, SignalHub
from lamplighter.app.link.comments import CommentsLink
from lamplighter.app.link.folders import FolderParts
from lamplighter.app.link.manage_sessions import (
    ANSWER_FIRST,
    CHECK_LOOKING,
    SIGN_IN_FIRST,
    ManageSessionsParts,
)
from lamplighter.app.link.own_parts import OwnParts, WireSources
from lamplighter.app.link.quiet_lanes import GOING_ON, THIS_CHAT, QuietLanes
from lamplighter.app.link.session_now import session_now
from lamplighter.app.link.wire_deleted import kept_things
from lamplighter.app.link.wire_manage_sessions import wire_manage_sessions
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.app.main import bare_artifact_stores
from lamplighter.app.readers import ArtifactReader
from lamplighter.core import ArtifactParts, JobSessions, ReplyPlaces
from lamplighter.core.event_types import (
    CHAT_SENT_OUT,
    READ_VERSION,
    REPLY_READY,
    SESSION_DELETED,
    SESSION_NAMED,
    SESSION_STARTED,
    SIGN_IN_AWAITED,
    TOOL_INTENT,
    TOOL_RESULT,
)
from lamplighter.core.link import LEVELS, Challenges, FactUses
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    ArtifactForm,
    ArtifactType,
    DeletedThing,
    Event,
    Failure,
    Inbound,
    JobPut,
    NewEvent,
    Outbound,
    Sender,
    ThingName,
    ToolCallPart,
    service_session_id,
    side_log_id,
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
from tests.comment_kit import PlainForm
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.made_events import Log
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.link.test_quiet_lanes import Lane, lanes_of
from tests.memory_kit import YOU
from tests.sheet_kit import NO_EXCEL
from tests.sqlite.helpers import AT, finished_at_once, opened
from tests.store_samples import action
from tests.test_job_runs import row_of as job_row
from tests.things_kit import things_with
from tests.watch_kit import check_job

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
    # What was told to the helpers of comments: "let go" or "take up".
    helpers: list[tuple[str, str]]

    def with_parts(self, parts: ManageSessionsParts) -> None:
        """Run the acts from now on with these parts for whole sessions."""
        self._with_own(parts, self.context.own.get(QuietLanes))

    def with_lanes(self, lanes: QuietLanes) -> None:
        """Run the acts from now on beside these lanes."""
        self._with_own(self.context.own.get(ManageSessionsParts), lanes)

    def _with_own(self, parts: ManageSessionsParts, lanes: QuietLanes) -> None:
        folders = self.context.own.get(FolderParts)
        deleted = [self.context.own.get(kind) for kind in (KeptThings, MemoryParts)]
        own = OwnParts([folders, parts, lanes, *deleted])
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

    def helper(self, session_id: str, parent: str) -> None:
        """Have a call of `parent` start a helper, which has answered it."""
        brief: JsonObject = {"child": session_id, "kind": "explorer"}
        self.save(parent, TOOL_INTENT, {"call_id": "c-1", "sub_run": brief})
        payload: JsonObject = {
            "channel": "sub_run",
            "conversation": session_id,
            "mode": None,
            "parent": {"session_id": parent, "run_id": "run-1"},
        }
        self.save(session_id, SESSION_STARTED, payload)
        self.save(session_id, "note", {"text": "What the helper found."})
        self.save(parent, TOOL_RESULT, {"call_id": "c-1"})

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
        expect: int | None = None,
        request_id: str = "",
    ) -> object:
        """Delete a session as shown now, unless told another place."""
        if expect is None:
            expect = self.shown(session_id).newest_pos or 0
        params = SessionDeleteParams(
            session=session_id,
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
    return chats_bench(tmp_path)


def chats_bench(tmp_path: Path) -> Bench:
    """Give a bench whose stores are in `tmp_path`, and whose facts are in memory."""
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
    memory = InMemoryMemoryStore()
    artifacts = bare_artifact_stores(connection, clock, LIMIT)
    acts = SqliteActStore(connection, clock, LIMIT)
    told: list[tuple[str, str]] = []

    async def let_go(comment_id: str) -> None:
        told.append(("let go", comment_id))

    helpers = CommentHelpers(let_go, lambda each: told.append(("take up", each)))
    forms: dict[ArtifactType, ArtifactForm] = {"document": PlainForm()}
    comments = CommentsLink(
        ArtifactParts(
            artifacts.store,
            artifacts.library,
            artifacts.comments,
            forms,
            FakeWorkbookReader(),
            FakeWordReader(),
            NO_EXCEL,
        ),
        lambda: None,
    )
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
        own=OwnParts(
            [
                folders,
                exports,
                QuietLanes(lambda: None, tuple, clock),
                kept_things(
                    connection,
                    memory,
                    artifacts,
                    CommentDelete(helpers, log, acts),
                    sweeping,
                    tmp_path,
                ),
                comments,
                things_with({"artifact": ArtifactReader(artifacts.library)}),
                MemoryParts(memory, lambda _text: None, FactUses(log)),
            ]
        ),
    )
    parts = RunnerParts(
        acts=acts,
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
        told,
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


def _deleted(found: object) -> None:
    assert isinstance(found, dict), found


def _run_started(bench: Bench, session_id: str, kept_here: bool = False) -> None:
    payload: JsonObject = {
        "config_id": "config-1",
        "code_revision": "0a1b2c3",
        "trigger": "message",
        "attempt": 1,
        "check": {"name": "none"},
        "kept_here": kept_here,
    }
    bench.save(session_id, RUN_STARTED, payload, run_id="run-1")


def _service_events(bench: Bench) -> list[tuple[str, JsonObject]]:
    found = run(bench.log.read(service_session_id(), 0))
    assert not isinstance(found, Failure), found
    return [(event.type, event.payload) for event in found]


def test_a_delete_keeps_every_row_aside_and_says_so(bench: Bench) -> None:
    bench.started(CHAT)
    bench.save(CHAT, "note", {"text": "made up"})
    trips = bench.folder("Trips")
    bench.rename(CHAT, "Porto trip")
    bench.file(CHAT, trips)
    answer = bench.delete(CHAT)
    assert answer == {"events": 2, "at_pos": run(bench.log.head())}
    assert bench.rows_of(CHAT) == {}
    assert _service_events(bench)[1:] == [
        (SESSION_DELETED, {"session": CHAT, "events": 2, "spent": []})
    ]
    (kept,) = _kept(bench)
    at = utc_text(bench.clock.now())
    assert kept == DeletedThing(
        ThingName("chat", CHAT),
        "Porto trip",
        False,
        at,
        kept={"folder": trips},
    )


def test_a_delete_keeps_what_the_chat_had_spent(bench: Bench) -> None:
    bench.started(CHAT)
    _run_started(bench, CHAT, kept_here=False)
    asked: JsonObject = {"model": "m", "model_name": "local"}
    bench.save(CHAT, "model_request", asked, run_id="run-1")
    bench.save(CHAT, "model_response", {"cost_micro_dollars": 70}, run_id="run-1")
    bench.save(CHAT, RUN_END, {"outcome": "finished"}, run_id="run-1")
    bench.delete(CHAT)
    (_, (_, payload)) = _service_events(bench)
    rows = cast(list[dict[str, object]], payload["spent"])
    assert [(row["model"], row["micro_dollars"], row["runs"]) for row in rows] == [
        ("", 0, 1),
        ("local", 70, 0),
    ]


def test_a_helper_is_not_deleted_alone(bench: Bench) -> None:
    bench.started(CHAT)
    bench.helper("sess-help", CHAT)
    _refused(bench.delete("sess-help"), "bad_request")
    assert bench.rows_of("sess-help") == {"events": 2}


def test_a_chat_s_helpers_are_deleted_with_it(bench: Bench) -> None:
    bench.started(CHAT)
    bench.helper("sess-help", CHAT)
    bench.helper("sess-help-2", "sess-help")
    _deleted(bench.delete(CHAT))
    for session_id in (CHAT, "sess-help", "sess-help-2"):
        assert bench.rows_of(session_id) == {}
    # Each is named, so whatever shows or counts a session forgets it.
    assert _service_events(bench)[1:] == [
        (SESSION_DELETED, {"session": CHAT, "events": 3, "spent": []}),
        (SESSION_DELETED, {"session": "sess-help", "events": 4, "spent": []}),
        (SESSION_DELETED, {"session": "sess-help-2", "events": 2, "spent": []}),
    ]
    (kept,) = _kept(bench)
    assert kept.kept["helpers"] == ["sess-help", "sess-help-2"]


def test_a_helper_another_chat_started_is_not_deleted_with_a_copy(bench: Bench) -> None:
    # A run made again from a step has the calls before it, in a new session.
    bench.started(CHAT)
    bench.helper("sess-help", CHAT)
    bench.started("sess-again")
    copied: JsonObject = {"child": "sess-help", "kind": "explorer"}
    bench.save("sess-again", TOOL_INTENT, {"call_id": "c-1", "sub_run": copied})
    _deleted(bench.delete("sess-again"))
    assert bench.rows_of("sess-help") == {"events": 2}
    _deleted(bench.delete(CHAT))
    assert bench.rows_of("sess-help") == {}


def test_a_chat_whose_helper_has_an_action_not_settled_is_not_deleted(
    bench: Bench,
) -> None:
    bench.started(CHAT)
    bench.helper("sess-help", CHAT)
    ledger = SqliteEffectLedger(bench.connection, bench.clock, LIMIT)
    begun = run(ledger.begin(action("sess-help"), None, None))
    assert not isinstance(begun, Failure), begun
    _refused(bench.delete(CHAT), "not_settled")
    assert bench.rows_of(CHAT) == {"events": 3}


def test_a_helper_that_moved_on_after_it_was_read_stops_the_delete(
    bench: Bench,
) -> None:
    bench.started(CHAT)
    bench.helper("sess-help", CHAT)
    parts = bench.context.own.get(ManageSessionsParts)

    def then_changed(session_id: str, unshown: Set[str]) -> Failure | None:
        if session_id == "sess-help":
            bench.connection.execute(
                "INSERT INTO events (session_id, seq, event_id, type, v, payload, at)"
                " SELECT session_id, 3, 'e-late', type, v, payload, at FROM events"
                " WHERE session_id = 'sess-help' AND seq = 2"
            )
        return parts.delete_refused(session_id, unshown)

    bench.with_parts(dataclasses.replace(parts, delete_refused=then_changed))
    _refused(bench.delete(CHAT), "changed_since_shown")
    assert bench.rows_of(CHAT) == {"events": 3}


def _kept(bench: Bench) -> tuple[DeletedThing, ...]:
    found = run(SqliteDeletedStore(bench.connection).kept())
    assert not isinstance(found, Failure), found
    return found


def test_a_chat_that_ever_ran_here_is_deleted_as_one_kept_here(bench: Bench) -> None:
    bench.started(CHAT)
    _run_started(bench, CHAT, kept_here=True)
    bench.save(CHAT, RUN_END, {"outcome": "finished"}, run_id="run-1")
    # You let the chat go on with another model. No other chat may read it.
    yes: JsonObject = {"session": CHAT, "client": "made-up client"}
    bench.save(side_log_id(CHAT), CHAT_SENT_OUT, yes)
    assert not bench.shown(CHAT).kept_here
    _deleted(bench.delete(CHAT))
    assert [each.kept_here for each in _kept(bench)] == [True]


def test_the_request_of_a_delete_names_no_session(bench: Bench) -> None:
    # So no row of the deleted session is left, the act's own included,
    # and a repeat still finds its first answer.
    bench.started(CHAT)
    first = _exported(bench.delete(CHAT, request_id="req-once"))
    again = _exported(bench.delete(CHAT, expect=1, request_id="req-once"))
    assert {**again, "at_pos": 0} == {**first, "at_pos": 0}
    assert again["at_pos"] == run(bench.log.head())
    assert bench.rows_of(CHAT) == {}


def test_a_session_that_moved_on_since_you_saw_it_is_not_deleted(bench: Bench) -> None:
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
    _refused(bench.delete(CHAT, expect=seen), "changed_since_shown")
    assert "events" in bench.rows_of(CHAT)


def test_a_name_given_since_you_saw_it_does_not_count_as_a_change(bench: Bench) -> None:
    # The side log holds your own acts on the session, which are no news.
    bench.started(CHAT)
    seen = bench.shown(CHAT).newest_pos
    assert bench.rename(CHAT, "Porto trip") is not None
    _deleted(bench.delete(CHAT, expect=seen))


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
    bench: Bench, waits: Callable[[Log], list[Event]], words: str
) -> None:
    bench.started(CHAT)
    _run_started(bench, CHAT)
    for event in waits(Log()):
        bench.save(CHAT, event.type, event.payload, run_id="run-1")
    refused = bench.delete(CHAT)
    _refused(refused, "run_open")
    assert isinstance(refused, Refusal)
    assert refused.message.text == words


def test_a_turn_going_on_too_long_deletes_nothing(bench: Bench) -> None:
    bench.started(CHAT)
    chat, code = Lane(), Lane()
    lanes = lanes_of(chat=chat, code=code)
    bench.with_lanes(QuietLanes(lambda: lanes, lambda: (CHAT,), bench.clock))
    seen = bench.shown(CHAT).newest_pos or 0
    params = SessionDeleteParams(session=CHAT, expect=seen, request_id="del-1")

    def deleted_beside_turns() -> object:
        # Another chat and a job work the whole time.
        async def scene() -> object:
            async with chat.turn, code.turn:
                return await bench.runner.run("session.delete", params, CLIENT)

        return asyncio.run(scene())

    lanes.sessions.claim(CHAT)
    refused = deleted_beside_turns()
    _refused(refused, "work_going_on")
    assert isinstance(refused, Refusal)
    assert "this chat" in refused.message.text
    assert bench.rows_of(CHAT)["events"] > 0
    # Once its own turn is over, the same request deletes the session.
    lanes.sessions.release(CHAT)
    _deleted(deleted_beside_turns())
    assert bench.rows_of(CHAT) == {}


def test_a_session_whose_message_still_waits_is_not_deleted(bench: Bench) -> None:
    bench.started(CHAT)
    bench.waiting(CHAT)
    _refused(bench.delete(CHAT), "not_settled")


def test_a_session_whose_check_is_looking_is_not_deleted_and_says_why(
    bench: Bench,
) -> None:
    bench.started(CHAT)
    check = JobPut(dataclasses.replace(check_job(), from_chat=CHAT), None, YOU)
    assert run(SqliteJobStore(bench.connection).put(check, AT)) is None
    name = check.job.id
    look = dataclasses.replace(
        job_row(), key=f"{name}@1", job_id=name, session_id="sess-look"
    )
    ledger = SqliteJobLedger(bench.connection)
    assert run(ledger.record_tick((look,), {}, ())) is None
    refused = bench.delete(CHAT)
    _refused(refused, "not_settled")
    assert isinstance(refused, Refusal)
    assert refused.message.text == CHECK_LOOKING
    assert run(ledger.move(look.key, "ok", None, AT)) is None
    _deleted(bench.delete(CHAT))


def _while_deleting(bench: Bench, change: Coroutine[Any, Any, object]) -> None:
    # Saves the change after the delete was checked and before it is saved.
    # Neither the phone's intake nor a lane waits for the act's lock.
    parts = bench.context.own.get(ManageSessionsParts)

    def then_changed(session_id: str, unshown: Set[str]) -> Failure | None:
        refused = parts.delete_refused(session_id, unshown)
        assert not isinstance(finished_at_once(change), Failure)
        return refused

    bench.with_parts(dataclasses.replace(parts, delete_refused=then_changed))


def test_a_message_that_comes_in_after_the_check_stops_the_delete(
    bench: Bench,
) -> None:
    bench.started(CHAT)
    _while_deleting(bench, bench.inbox.accept(bench.message(CHAT)))
    _refused(bench.delete(CHAT), "changed_since_shown")
    assert "events" in bench.rows_of(CHAT)
    assert _service_events(bench) == []


def test_a_session_that_is_not_there_is_not_deleted(bench: Bench) -> None:
    _refused(bench.delete("sess-gone", expect=1), "no_such")


def test_the_service_s_own_session_is_not_deleted(bench: Bench) -> None:
    # It holds the notices, the one that a session was deleted among them.
    bench.started(CHAT)
    _deleted(bench.delete(CHAT))
    _refused(bench.delete(service_session_id()), "bad_request")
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
    bench: Bench,
) -> None:
    bench.started(CHAT)
    _message_waits(bench, "phone")
    _refused(bench.delete(CHAT), "not_settled")


def test_a_session_is_deleted_with_a_reply_the_mac_has_not_shown(bench: Bench) -> None:
    # You need not open a chat to delete it. The reply comes back with it.
    bench.started(CHAT)
    _message_waits(bench)
    _deleted(bench.delete(CHAT))
    assert bench.rows_of(CHAT) == {}


def test_a_notice_the_sender_is_about_to_mark_sent_holds_its_session(
    bench: Bench,
) -> None:
    # The sender may hold the row already, and a row gone when it marks it
    # ends the service.
    bench.started(CHAT)
    _message_waits(bench, kind="notice")
    _refused(bench.delete(CHAT), "not_settled")
    assert bench.rows_of(CHAT)["outbox"] == 1


def test_a_reply_that_may_be_on_its_way_to_the_phone_holds_a_session_now_on_the_mac(
    bench: Bench,
) -> None:
    bench.started(CHAT)
    out_id = _message_waits(bench)
    assert run(bench.context.outbox.start_send(out_id)) is None
    _refused(bench.delete(CHAT), "not_settled")
    assert bench.rows_of(CHAT)["outbox"] == 1


def test_a_reply_saved_after_the_check_stops_the_delete(bench: Bench) -> None:
    bench.started(CHAT)
    payload: JsonObject = {"text": "Late.", "kind": "reply", "held": False}
    at = "2026-11-26T07:40:00.000Z"
    event = NewEvent(REPLY_READY, READ_VERSION[REPLY_READY], payload, at)
    _while_deleting(bench, bench.log.append(CHAT, [event], 1))
    _refused(bench.delete(CHAT), "changed_since_shown")
    assert bench.rows_of(CHAT) == {"events": 2}
    assert _service_events(bench) == []
