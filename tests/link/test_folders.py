"""You make, rename, list and remove folders of chats, through the act runner.

The stores are the real SQLite ones on one file, as the service has them,
so a folder's removal and each of its sessions taken out of it are saved
in one transaction with the request.
"""

import asyncio
import sqlite3
from collections.abc import Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryInbox, InMemoryJobLedger
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteChangeStore,
    SqliteEventLog,
    SqliteFolderStore,
    SqliteLinkStore,
    SqliteOutbox,
)
from lamplighter.app.link import ACTS, ActRunner, LinkContext, RunnerParts, SignalHub
from lamplighter.app.link.folders import FolderParts, folder_list
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.core import JobSessions, ReplyPlaces
from lamplighter.core.event_types import READ_VERSION, SESSION_NAMED
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import (
    ByYou,
    Failure,
    NewEvent,
    ThingName,
    side_log_id,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    FolderCreateParams,
    FolderListParams,
    FolderListReturns,
    FolderRemoveParams,
    FolderRenameParams,
    Status,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.sqlite.helpers import opened

LIMIT = 200_000
CLIENT = "Made-up Mac app"


async def _no_status() -> Status | Failure:
    raise AssertionError("a folder reads no status")


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


@dataclass
class Bench:
    """The log, the runner with the link's own acts, and a count of requests."""

    clock: FakeClock
    log: SqliteEventLog
    runner: ActRunner
    context: LinkContext
    asked: list[int]
    changes: SqliteChangeStore

    def file(self, session_id: str, folder: str | None) -> None:
        """Save a made-up `session_named` that files a session, or takes it out."""
        run(self._filed(session_id, folder))

    async def _filed(self, session_id: str, folder: str | None) -> None:
        stream = side_log_id(session_id)
        held = await self.log.read(stream, 0)
        assert not isinstance(held, Failure), held
        payload: JsonObject = {"session": session_id, "folder": folder}
        at = utc_text(self.clock.now())
        event = NewEvent(SESSION_NAMED, READ_VERSION[SESSION_NAMED], payload, at)
        appended = await self.log.append(stream, [event], len(held))
        assert not isinstance(appended, Failure), appended

    def folders_of(self, session_id: str) -> list[object]:
        """Give the folder each `session_named` in a session's side log names."""
        found = run(self.log.read(side_log_id(session_id), 0))
        assert not isinstance(found, Failure), found
        return [e.payload.get("folder") for e in found if e.type == SESSION_NAMED]

    def later(self) -> None:
        """Move the clock on a second."""
        run(self.clock.sleep(1))

    def act(self, call: str, params: object) -> object:
        """Run one act as the Mac app."""
        return run(self.runner.run(call, params, CLIENT))

    def request(self) -> str:
        """Give a new request id."""
        self.asked[0] += 1
        return f"req-{self.asked[0]}"

    def create(self, name: str) -> object:
        """Make a folder under a new request id."""
        params = FolderCreateParams(name=name, request_id=self.request())
        return self.act("folder.create", params)

    def made(self, name: str) -> str:
        """Make a folder and give its id."""
        folder = _answer(self.create(name))["folder"]
        assert isinstance(folder, dict), folder
        made_id = folder["id"]
        assert isinstance(made_id, str)
        return made_id

    def rename(self, folder: str, name: str) -> object:
        """Rename a folder under a new request id."""
        params = FolderRenameParams(folder=folder, name=name, request_id=self.request())
        return self.act("folder.rename", params)

    def remove(self, folder: str) -> object:
        """Remove a folder under a new request id."""
        params = FolderRemoveParams(folder=folder, request_id=self.request())
        return self.act("folder.remove", params)

    def listed(self) -> FolderListReturns:
        """Read the folders as a client does."""
        found = run(folder_list(self.context, FolderListParams()))
        assert isinstance(found, FolderListReturns), found
        return found

    def shown(self) -> list[tuple[str, int]]:
        """Give each folder's name and count, in the order listed."""
        return [(f.name, f.sessions) for f in self.listed().folders]


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    connection: sqlite3.Connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    hub = SignalHub()
    folders = FolderParts(
        SqliteFolderStore(connection), SqliteLinkStore(connection), CountingIds("f")
    )
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        outbox=SqliteOutbox(connection, clock, LIMIT),
        places=ReplyPlaces(log, JobSessions(InMemoryJobLedger())),
        clock=clock,
        settings=settings_parts(),
        operations=no_long_work(hub),
        own=OwnParts([folders]),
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
    return Bench(clock, log, runner, context, [0], SqliteChangeStore(connection))


def _answer(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, found)


def _refused(found: object, reason: str) -> None:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found


# Making and listing.


def test_a_new_folder_is_empty_and_listed(bench: Bench) -> None:
    answer = _answer(bench.create("  Trips  "))
    assert answer["folder"] == {"id": "f-0001", "name": "Trips", "sessions": 0}
    assert answer["at_pos"] == run(bench.log.head())
    assert bench.shown() == [("Trips", 0)]


def test_folders_are_listed_oldest_first_with_their_counts(bench: Bench) -> None:
    work = bench.made("Work")
    bench.later()
    trips = bench.made("Trips")
    bench.file("sess-a", work)
    bench.file("sess-b", work)
    bench.file("sess-c", trips)
    assert bench.shown() == [("Work", 2), ("Trips", 1)]


def test_a_session_taken_out_of_its_folder_is_not_counted(bench: Bench) -> None:
    work = bench.made("Work")
    bench.file("sess-a", work)
    bench.file("sess-a", None)
    assert bench.shown() == [("Work", 0)]


def test_the_list_is_read_at_the_log_s_head(bench: Bench) -> None:
    bench.made("Work")
    assert bench.listed().at_pos == run(bench.log.head())


@pytest.mark.parametrize("name", ["", "   ", "Two\nlines", "Tab\there", "x" * 201])
def test_a_name_that_is_no_name_is_refused(bench: Bench, name: str) -> None:
    _refused(bench.create(name), "bad_request")
    assert bench.shown() == []


def test_a_name_of_the_longest_length_is_kept(bench: Bench) -> None:
    bench.made("x" * 200)
    assert bench.shown() == [("x" * 200, 0)]


def test_a_repeated_create_gives_the_first_folder_and_makes_no_second(
    bench: Bench,
) -> None:
    params = FolderCreateParams(name="Trips", request_id="req-same")
    first = bench.act("folder.create", params)
    again = bench.act("folder.create", params)
    assert again == first
    assert bench.shown() == [("Trips", 0)]


# Renaming.


def test_a_renamed_folder_keeps_its_place_and_its_sessions(bench: Bench) -> None:
    trips = bench.made("Trips")
    bench.later()
    bench.made("Work")
    bench.file("sess-a", trips)
    assert _answer(bench.rename(trips, "Holidays"))["at_pos"] == run(bench.log.head())
    assert bench.shown() == [("Holidays", 1), ("Work", 0)]
    assert [f.id for f in bench.listed().folders][0] == trips


def _filings(bench: Bench, session: str) -> list[object]:
    """Give each folder the session was filed in, in the order it was saved."""
    events = run(bench.log.read(side_log_id(session), 0))
    assert isinstance(events, tuple)
    return [event.payload["folder"] for event in events]


def test_a_renamed_folder_files_each_of_its_sessions_in_it_once_more(
    bench: Bench,
) -> None:
    # Its traces are filed under the folder's name, and are sent again for this.
    trips, work = bench.made("Trips"), bench.made("Work")
    bench.file("sess-a", trips)
    bench.file("sess-b", work)
    _answer(bench.rename(trips, "Holidays"))
    assert _filings(bench, "sess-a") == [trips, trips]
    assert _filings(bench, "sess-b") == [work]


def test_a_rename_to_the_name_it_has_changes_nothing(bench: Bench) -> None:
    trips = bench.made("Trips")
    _answer(bench.rename(trips, "Trips"))
    changes = run(bench.changes.of(ThingName("folder", trips)))
    assert isinstance(changes, tuple) and [c.what for c in changes] == ["made"]


def test_a_rename_to_no_name_is_refused(bench: Bench) -> None:
    trips = bench.made("Trips")
    _refused(bench.rename(trips, " "), "bad_request")
    assert bench.shown() == [("Trips", 0)]


def test_a_rename_of_no_folder_is_refused(bench: Bench) -> None:
    _refused(bench.rename("f-gone", "Holidays"), "no_such")
    assert bench.shown() == []


# Removing.


def test_a_removed_folder_takes_its_sessions_out_and_keeps_them(
    bench: Bench,
) -> None:
    trips = bench.made("Trips")
    work = bench.made("Work")
    bench.file("sess-a", trips)
    bench.file("sess-b", trips)
    bench.file("sess-c", work)
    answer = _answer(bench.remove(trips))
    assert answer["at_pos"] == run(bench.log.head())
    assert bench.shown() == [("Work", 1)]
    assert bench.folders_of("sess-a") == [trips, None]
    assert bench.folders_of("sess-b") == [trips, None]
    assert bench.folders_of("sess-c") == [work]


def test_a_session_once_in_a_removed_folder_gets_no_second_take_out(
    bench: Bench,
) -> None:
    trips = bench.made("Trips")
    work = bench.made("Work")
    bench.file("sess-a", trips)
    bench.file("sess-a", work)
    bench.remove(trips)
    assert bench.folders_of("sess-a") == [trips, work]
    assert bench.shown() == [("Work", 1)]


def test_each_change_of_a_folder_says_what_it_was_and_who_made_it(
    bench: Bench,
) -> None:
    trips = bench.made("Trips")
    bench.rename(trips, "Holidays")
    changes = run(bench.changes.of(ThingName("folder", trips)))
    assert isinstance(changes, tuple)
    assert [(c.what, c.before, c.after) for c in changes] == [
        ("made", None, {"name": "Trips"}),
        ("changed", {"name": "Trips"}, {"name": "Holidays"}),
    ]
    assert {c.by for c in changes} == {ByYou(CLIENT)}


def test_a_removed_folder_keeps_who_removed_it_and_its_names(bench: Bench) -> None:
    trips = bench.made("Trips")
    bench.rename(trips, "Holidays")
    bench.remove(trips)
    changes = run(bench.changes.of(ThingName("folder", trips)))
    assert isinstance(changes, tuple)
    assert [(c.what, c.before, c.after, c.by) for c in changes] == [
        ("made", None, {"name": "Trips"}, ByYou(CLIENT)),
        ("changed", {"name": "Trips"}, {"name": "Holidays"}, ByYou(CLIENT)),
        ("deleted", {"name": "Holidays"}, None, ByYou(CLIENT)),
    ]


def test_a_remove_of_no_folder_is_refused(bench: Bench) -> None:
    _refused(bench.remove("f-gone"), "no_such")


def test_a_repeated_remove_gives_its_first_answer(bench: Bench) -> None:
    trips = bench.made("Trips")
    bench.file("sess-a", trips)
    params = FolderRemoveParams(folder=trips, request_id="req-same")
    first = bench.act("folder.remove", params)
    again = bench.act("folder.remove", params)
    assert again == first
    assert bench.folders_of("sess-a") == [trips, None]


# The mark.


def test_the_mark_moves_with_a_name_and_with_a_count(bench: Bench) -> None:
    empty = bench.listed().rev
    trips = bench.made("Trips")
    made = bench.listed().rev
    bench.file("sess-a", trips)
    filed = bench.listed().rev
    bench.rename(trips, "Holidays")
    renamed = bench.listed().rev
    assert len({empty, made, filed, renamed}) == 4
    assert bench.listed().rev == renamed
