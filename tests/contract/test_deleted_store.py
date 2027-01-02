"""The promises of DeletedStore, against every store of deleted things.

A thing is deleted, brought back and emptied by the act store, with an act,
so each test does it through that store.
"""

import dataclasses
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.redacting import RedactingActStore, Redaction
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteConversations,
    SqliteDeletedStore,
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteFindingStore,
    SqliteInbox,
    SqliteJobLedger,
    SqliteJobStore,
    SqliteOutbox,
)
from lamplighter.ports import (
    Accepted,
    ActChange,
    ActStore,
    Begun,
    DeletedStore,
    DeletedThing,
    DeliveryReceipt,
    Failure,
    FolderRow,
    JobPut,
    NewEvent,
    NextStep,
    Outbound,
    Secret,
    SideLogEvents,
    Standing,
    ThingName,
    out_id_for,
)
from tests.deleted_kit import deleted_chat, deleted_folder, session_delete
from tests.fake_clock import FakeClock
from tests.memory_kit import YOU
from tests.schedule_kit import job
from tests.sqlite.helpers import AT, failure_of, note, opened, run
from tests.store_samples import DONE, action, inbound
from tests.test_job_runs import row_of as job_row
from tests.watch_kit import check_job, finding

LIMIT = 20_000
LATER = "2026-12-27T07:35:12.345Z"
GARDEN = ThingName("folder", "fold-1")
CHAT = ThingName("chat", "sess-a")
MADE_UP = Secret("vault", "made-up-secret-0000")
# The tables that say what was deleted, which a delete is there to change.
_OF_DELETES = frozenset({"deleted_things", "deleted_rows"})


@dataclass
class World:
    """The act store that deletes things, and the store that reads them."""

    acts: ActStore
    deleted: DeletedStore
    connection: sqlite3.Connection

    def save(self, change: ActChange) -> None:
        saved = run(self.acts.save(None, change))
        assert isinstance(saved, int), saved

    def refused(self, change: ActChange) -> Failure:
        return failure_of(run(self.acts.save(None, change)))

    def kept(self) -> tuple[DeletedThing, ...]:
        found = run(self.deleted.kept())
        assert not isinstance(found, Failure), found
        return found

    def rows(self) -> dict[str, list[tuple[object, ...]]]:
        """Every row of every other table, each table's in one order."""
        tables = self.connection.execute(
            "SELECT name FROM sqlite_schema"
            " WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        return {
            table: sorted(
                self.connection.execute(f"SELECT * FROM {table}").fetchall(), key=repr
            )
            for (table,) in tables
            if table not in _OF_DELETES
        }


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    yield World(
        SqliteActStore(connection, FakeClock(), LIMIT),
        SqliteDeletedStore(connection),
        connection,
    )
    connection.close()


def full_chat(world: World, session_id: str) -> None:
    """Save a chat with a row in each table that holds rows of one."""
    c, clock = world.connection, FakeClock()
    log = SqliteEventLog(c, {}, LIMIT)
    inbox, outbox = SqliteInbox(c, LIMIT), SqliteOutbox(c, clock, LIMIT)
    ledger = SqliteEffectLedger(c, clock, LIMIT)
    events = [note("Which color? \u2192 blue"), note("two")]
    assert run(log.append(session_id, events, 0)) == 2
    entry = run(inbox.accept(inbound(session_id)))
    assert isinstance(entry, Accepted)
    assert run(inbox.mark_routed(entry.inbox_id, session_id, 1)) is None
    begun = run(ledger.begin(action(session_id), None, None))
    assert isinstance(begun, Begun)
    assert not isinstance(run(ledger.finish(begun.effect.effect_id, DONE)), Failure)
    reply = Outbound(out_id_for(session_id, 2), session_id, "reply", "Blue.")
    assert run(outbox.enqueue(reply)) is None
    assert run(outbox.mark_sent(reply.out_id, DeliveryReceipt(at=AT))) is None
    chats = SqliteConversations(c)
    assert run(chats.set_current("terminal", session_id, session_id)) is None
    payload = {"session": session_id, "folder": "fold-1", "name": "Paint colors"}
    named = NewEvent("session_named", 1, payload, AT)
    world.save(ActChange(side_logs=(SideLogEvents(session_id, (named,)),)))


def test_a_chat_brought_back_has_every_row_it_had(world: World) -> None:
    for session_id in ("sess-a", "sess-b"):
        full_chat(world, session_id)
    before = world.rows()
    world.save(ActChange(delete=session_delete("sess-a")))
    after = world.rows()
    for table in ("events", "effects", "inbox", "outbox", "conversations", "links"):
        assert before[table] and len(after[table]) == len(before[table]) / 2, table
    world.save(ActChange(restore=(CHAT,)))
    assert world.rows() == before
    assert (run(world.deleted.get(CHAT)), world.kept()) == (None, ())


def test_a_chat_s_helper_goes_and_comes_back_with_it(world: World) -> None:
    for session_id in ("sess-a", "sess-help", "sess-b"):
        full_chat(world, session_id)
    before = world.rows()
    world.save(ActChange(delete=session_delete("sess-a", helpers=("sess-help",))))
    left = repr(world.rows())
    assert "sess-b" in left and "sess-help" not in left
    # The list shows the chat alone, and its helper comes back only with it.
    assert [each.name for each in world.kept()] == [CHAT]
    helper = ThingName("chat", "sess-help")
    assert world.refused(ActChange(restore=(helper,))).kind == "conflict"
    world.save(ActChange(restore=(CHAT,)))
    assert world.rows() == before


def test_a_chat_s_helper_is_emptied_with_it(world: World) -> None:
    full_chat(world, "sess-a")
    full_chat(world, "sess-help")
    world.save(ActChange(delete=session_delete("sess-a", helpers=("sess-help",))))
    world.save(ActChange(empty=(CHAT,)))
    assert "sess-help" not in repr(world.rows())
    assert "blue" not in "".join(world.connection.iterdump())


@pytest.mark.parametrize("emptied", [False, True])
def test_nothing_is_saved_for_a_deleted_chat_s_helper(
    world: World, emptied: bool
) -> None:
    full_chat(world, "sess-a")
    full_chat(world, "sess-help")
    again, log = note("three"), SqliteEventLog(world.connection, {}, LIMIT)
    world.save(ActChange(delete=session_delete("sess-a", helpers=("sess-help",))))
    if emptied:
        world.save(ActChange(empty=(CHAT,)))
    late = failure_of(run(log.append("sess-help", (again,), 0)))
    assert late.detail == {"check": "deleted"}
    beside = ActChange(side_logs=(SideLogEvents("sess-help", (again,)),))
    assert world.refused(beside).detail == {"check": "deleted"}


def test_a_folder_brought_back_is_as_it_was(world: World) -> None:
    rows = (FolderRow("fold-1", "Garden", AT), FolderRow("fold-2", "Trips", LATER))
    world.save(ActChange(folders=rows))
    before = world.rows()
    gone = deleted_folder("fold-1", chats=("sess-a",))
    world.save(ActChange(set_aside=(gone,)))
    assert world.kept() == (gone,)
    assert run(world.deleted.get(GARDEN)) == gone
    world.save(ActChange(restore=(GARDEN,)))
    assert world.rows() == before


def test_what_is_kept_is_given_the_newest_first(world: World) -> None:
    older, newer = deleted_folder("fold-1"), deleted_folder("fold-2", at=LATER)
    world.save(ActChange(set_aside=(older,)))
    world.save(ActChange(set_aside=(newer,)))
    assert world.kept() == (newer, older)


def test_a_thing_never_deleted_is_not_there(world: World) -> None:
    assert run(world.deleted.get(GARDEN)) is None
    assert world.kept() == ()


def test_an_emptied_chat_leaves_only_that_it_was_there(world: World) -> None:
    full_chat(world, "sess-a")
    thing = deleted_chat("sess-a", kept_here=True)
    delete = dataclasses.replace(session_delete("sess-a"), thing=thing)
    world.save(ActChange(delete=delete))
    assert run(world.deleted.blobs_of(CHAT)) != frozenset()
    world.save(ActChange(empty=(CHAT,)))
    left = run(world.deleted.get(CHAT))
    assert isinstance(left, DeletedThing)
    assert left.emptied_at is not None
    assert left == DeletedThing(CHAT, None, True, AT, left.emptied_at)
    assert world.kept() == ()
    assert run(world.deleted.blobs_of(CHAT)) == frozenset()
    texts = "".join(world.connection.iterdump())
    assert "Paint colors" not in texts and "blue" not in texts


def test_where_a_job_stands_loses_the_words_of_an_emptied_chat(world: World) -> None:
    jobs = SqliteJobStore(world.connection)
    own = Standing("Blue it is", "Two are open.", (), AT, "sess-a", False, False)
    step = (NextStep("Buy paint"),)
    kept = Standing("Paid", "Blue it is.", step, AT, "sess-b", False, False, "sess-a")
    other = Standing("Quiet", "", (), AT, "sess-b", False, False)
    for name, stands in (("own", own), ("kept", kept), ("other", other)):
        assert run(jobs.put(JobPut(job(name), None, YOU), AT)) is None
        assert run(jobs.stand(name, stands)) is None
    full_chat(world, "sess-a")
    world.save(ActChange(delete=session_delete("sess-a")))
    world.save(ActChange(empty=(CHAT,)))
    found = run(jobs.all())
    assert not isinstance(found, Failure)
    left = {one.job.id: one.standing for one in found}
    assert left == {
        "own": None,
        "kept": dataclasses.replace(kept, line=""),
        "other": other,
    }


def with_a_check(world: World) -> None:
    """Give the chat a check that found something, and another chat one too."""
    jobs, findings = (
        SqliteJobStore(world.connection),
        SqliteFindingStore(world.connection),
    )
    mine = dataclasses.replace(check_job(), from_chat="sess-a")
    other = dataclasses.replace(check_job(), id="other", from_chat="sess-b")
    plain = dataclasses.replace(job("plain"), from_chat="sess-a")
    for each in (mine, other, plain):
        assert run(jobs.put(JobPut(each, None, YOU), AT)) is None
    found = (finding(), finding("two", job_id="other"))
    assert run(findings.save(found)) is None


def test_a_check_goes_and_comes_back_with_its_chat(world: World) -> None:
    full_chat(world, "sess-a")
    with_a_check(world)
    before = world.rows()
    world.save(ActChange(delete=session_delete("sess-a")))
    after = world.rows()
    # A job made in the chat stays, and so does the check of another chat.
    assert {row[0] for row in after["jobs"]} == {"other", "plain"}
    assert {row[0] for row in after["findings"]} == {"two"}
    assert "the-lease" not in repr(after["links"])
    world.save(ActChange(restore=(CHAT,)))
    assert world.rows() == before


def test_a_chat_is_not_deleted_while_its_check_looks_so_what_it_finds_is_kept(
    world: World,
) -> None:
    full_chat(world, "sess-a")
    with_a_check(world)
    ledger = SqliteJobLedger(world.connection)
    # The checks of both chats look, each in a session of its own.
    looks = [
        dataclasses.replace(
            job_row(), key=f"{name}@1", job_id=name, session_id=f"look-{name}"
        )
        for name in (check_job().id, "other")
    ]
    assert run(ledger.record_tick(looks, {}, ())) is None

    refused = world.refused(ActChange(delete=session_delete("sess-a")))
    assert (refused.kind, refused.detail) == ("conflict", {"check": "looks"})

    late = finding("late")
    assert run(SqliteFindingStore(world.connection).save((late,))) is None
    assert run(ledger.move(looks[0].key, "ok", None, AT)) is None
    # The other chat's check still looks, and holds nothing here.
    world.save(ActChange(delete=session_delete("sess-a")))
    world.save(ActChange(restore=(CHAT,)))
    assert "late" in {row[0] for row in world.rows()["findings"]}


def test_a_check_is_emptied_with_its_chat(world: World) -> None:
    full_chat(world, "sess-a")
    with_a_check(world)
    world.save(ActChange(delete=session_delete("sess-a")))
    world.save(ActChange(empty=(CHAT,)))
    of_it = [row for row in world.rows()["changes"] if "the-lease" in row]
    assert of_it and "Rosa" not in repr(of_it)
    assert {row[0] for row in world.rows()["jobs"]} == {"other", "plain"}


def test_a_thing_not_kept_is_neither_brought_back_nor_emptied(world: World) -> None:
    world.save(ActChange(set_aside=(deleted_folder("fold-2"),)))
    world.save(ActChange(empty=(ThingName("folder", "fold-2"),)))
    for name in (GARDEN, ThingName("folder", "fold-2")):
        for change in (ActChange(restore=(name,)), ActChange(empty=(name,))):
            refused = world.refused(change)
            assert (refused.kind, refused.detail) == (
                "conflict",
                {"check": "kept_aside"},
            )


def test_one_that_cannot_come_back_stops_the_whole_change(world: World) -> None:
    gone = deleted_folder("fold-1")
    world.save(ActChange(set_aside=(gone,)))
    world.refused(ActChange(restore=(GARDEN, ThingName("folder", "fold-9"))))
    assert world.kept() == (gone,)


def test_a_conversation_that_moved_on_stays_with_its_new_chat(world: World) -> None:
    full_chat(world, "sess-a")
    chats = SqliteConversations(world.connection)
    world.save(ActChange(delete=session_delete("sess-a")))
    assert run(chats.current("terminal", "sess-a")) is None
    assert run(chats.set_current("terminal", "sess-a", "sess-b")) is None
    world.save(ActChange(restore=(CHAT,)))
    assert run(chats.current("terminal", "sess-a")) == "sess-b"


def test_a_skill_deleted_again_keeps_the_newest(world: World) -> None:
    # Your folder holds skills, so one can be made again by hand there.
    name = ThingName("skill", "weekly-report")
    first = DeletedThing(name, name.id, False, AT, kept={"config": "a" * 64})
    second = dataclasses.replace(first, at=LATER, kept={"config": "b" * 64})
    world.save(ActChange(set_aside=(first,)))
    world.save(ActChange(set_aside=(second,)))
    assert world.kept() == (second,)
    assert run(world.deleted.get(name)) == second


def test_a_secret_in_use_is_scrubbed_from_a_title(world: World) -> None:
    redaction = Redaction((MADE_UP,), lambda _s, _n: None)
    scrubbing = RedactingActStore(world.acts, redaction)
    gone = deleted_folder("fold-1", title=f"Garden {MADE_UP.reveal()}")
    assert isinstance(run(scrubbing.save(None, ActChange(set_aside=(gone,)))), int)
    (kept,) = world.kept()
    assert kept.title is not None and kept.title.startswith("Garden ")
    assert MADE_UP.reveal() not in repr(kept)


def test_a_row_that_does_not_fit_is_told(world: World) -> None:
    world.save(ActChange(set_aside=(deleted_folder("fold-1"),)))
    world.connection.execute("UPDATE deleted_things SET kept = '[]'")
    assert failure_of(run(world.deleted.kept())).kind == "fatal"
    assert failure_of(run(world.deleted.get(GARDEN))).kind == "fatal"
