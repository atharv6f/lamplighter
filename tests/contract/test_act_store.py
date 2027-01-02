"""The promises of ActStore, against every act store.

The act store is one transaction across the store's own tables, so it is
built on SQLite, alone and inside its scrubbing store. Each test reads what
was written through the tables' own ports.
"""

import dataclasses
import sqlite3
from collections.abc import Coroutine, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.redacting import RedactingActStore, Redaction
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteChangeStore,
    SqliteConversations,
    SqliteDeletedStore,
    SqliteEventLog,
    SqliteInbox,
    SqliteJobLedger,
    SqliteJobStore,
    SqliteLinkStore,
    SqliteOutbox,
)
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    ActChange,
    ActStore,
    ByRun,
    ByYou,
    ChangedCall,
    CurrentSession,
    DeletedThing,
    DeliveryReceipt,
    Event,
    Failure,
    FolderRow,
    InboxEntry,
    JobNotRunning,
    JobPut,
    JobRemoval,
    JobSkip,
    LogUnchanged,
    NewEvent,
    NoEventWithId,
    NoMessageWaiting,
    OperationStart,
    Outbound,
    OutboxRow,
    OutboxRowOpen,
    PutOffRow,
    RunOpen,
    SavedAct,
    SavedProof,
    Secret,
    SentMark,
    ServiceEvents,
    SessionDelete,
    SideLogEvents,
    ThingChange,
    ThingName,
    event_id_for,
    job_hash,
    job_json,
    out_id_for,
    service_session_id,
    side_log_id,
)
from tests.contract.test_job_ledger import row as ledger_row
from tests.deleted_kit import deleted_chat, session_delete
from tests.fake_clock import FakeClock
from tests.memory_kit import YOU
from tests.saved_jobs_kit import jobs_on
from tests.schedule_kit import job
from tests.sqlite.helpers import AT, failure_of, opened, run
from tests.store_samples import inbound

LIMIT = 2_000
SESSION = "sess-a"
SECRET = Secret("anthropic", "made-up-act-store-secret-0d9e4c1b7a35f826")
HASH_A = "a" * 64
HASH_B = "b" * 64


@dataclass
class World:
    """An act store on a fresh file, and the tables' own ports to read it."""

    acts: ActStore
    connection: sqlite3.Connection
    path: Path
    log: SqliteEventLog
    inbox: SqliteInbox
    outbox: SqliteOutbox
    conversations: SqliteConversations
    clock: FakeClock


@pytest.fixture(params=["sqlite", "redacting"])
def world(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[World]:
    path = tmp_path / "state.db"
    connection = opened(path)
    clock = FakeClock()
    acts: ActStore = SqliteActStore(connection, clock, LIMIT)
    if request.param == "redacting":
        acts = RedactingActStore(acts, Redaction((SECRET,), lambda _s, _n: None))
    yield World(
        acts=acts,
        connection=connection,
        path=path,
        log=SqliteEventLog(connection, {}, LIMIT),
        inbox=SqliteInbox(connection, LIMIT),
        outbox=SqliteOutbox(connection, clock, LIMIT),
        conversations=SqliteConversations(connection),
        clock=clock,
    )
    connection.close()


def act(request_id: str = "req-1", args_hash: str = HASH_A, **fields: Any) -> SavedAct:
    made = SavedAct(
        request_id=request_id,
        call="session.rename",
        args_hash=args_hash,
        result={"at_pos": 0},
        saved_at=AT,
        session_id=SESSION,
    )
    return dataclasses.replace(made, **fields)


def named(name: str) -> NewEvent:
    return NewEvent(
        type="session_named", v=1, payload={"session": SESSION, "name": name}, at=AT
    )


def side(*names: str) -> ActChange:
    return ActChange(side_logs=(SideLogEvents(SESSION, tuple(map(named, names))),))


def saved(world: World, act_: SavedAct | None, change: ActChange) -> int:
    pos = run(world.acts.save(act_, change))
    assert isinstance(pos, int), pos
    return pos


def events(world: World, stream: str) -> tuple[Event, ...]:
    found = run(world.log.read(stream, 0))
    assert not isinstance(found, Failure), found
    return found


def side_names(world: World) -> list[object]:
    return [e.payload["name"] for e in events(world, side_log_id(SESSION))]


def pending(world: World) -> tuple[InboxEntry, ...]:
    found = run(world.inbox.pending())
    assert not isinstance(found, Failure), found
    return found


def notice(seq: int, text: str = "A job finished.") -> Outbound:
    return Outbound(
        out_id=out_id_for(service_session_id(), seq),
        session_id=service_session_id(),
        kind="notice",
        text=text,
        place="mac",
    )


def started() -> NewEvent:
    return NewEvent(type="session_started", v=2, payload={"channel": "service"}, at=AT)


def told(text: str) -> NewEvent:
    return NewEvent(type="notice_saved", v=1, payload={"text": text}, at=AT)


# --- saving a change with its act


def test_a_side_log_s_events_get_seqs_in_order_and_the_act_is_found(
    world: World,
) -> None:
    proof = SavedProof(kind="presence", by="touch_id")
    pos = saved(world, act(proof=proof), side("Plans", "Trips"))
    found = events(world, side_log_id(SESSION))
    assert [e.seq for e in found] == [1, 2]
    assert pos == found[-1].pos == run(world.log.head())
    assert run(world.acts.find("req-1")) == act(proof=proof)


def test_a_second_save_appends_after_the_side_log_s_newest_seq(world: World) -> None:
    saved(world, act("req-1"), side("Plans"))
    saved(world, act("req-2", HASH_B), side("Trips"))
    assert [e.seq for e in events(world, side_log_id(SESSION))] == [1, 2]
    assert side_names(world) == ["Plans", "Trips"]


def test_the_service_session_starts_with_its_first_save_only(world: World) -> None:
    first = ServiceEvents(started=started(), events=(told("one"),))
    second = ServiceEvents(started=started(), events=(told("two"),))
    saved(world, None, ActChange(service=first))
    saved(world, None, ActChange(service=second))
    found = events(world, service_session_id())
    assert [(e.seq, e.type) for e in found] == [
        (1, "session_started"),
        (2, "notice_saved"),
        (3, "notice_saved"),
    ]


def test_a_save_reads_the_service_seq_after_another_connection_wrote_it(
    world: World,
) -> None:
    # Another process, such as a delete at the Mac, started the stream after
    # this store's connection was opened.
    other = opened(world.path)
    other_log = SqliteEventLog(other, {}, LIMIT)
    assert run(other_log.append(service_session_id(), [started(), told("one")], 0)) == 2
    other.close()
    service = ServiceEvents(started=started(), events=(told("two"),))
    saved(world, None, ActChange(service=service))
    found = events(world, service_session_id())
    assert [e.type for e in found] == [
        "session_started",
        "notice_saved",
        "notice_saved",
    ]
    assert [e.seq for e in found] == [1, 2, 3]


def test_a_save_with_no_act_writes_the_change_alone(world: World) -> None:
    pos = saved(world, None, side("Plans"))
    assert side_names(world) == ["Plans"]
    assert pos == run(world.log.head())
    assert world.connection.execute("SELECT count(*) FROM act_requests").fetchone() == (
        0,
    )


def test_inbox_rows_are_accepted_and_taken_back(world: World) -> None:
    saved(world, act("req-1"), ActChange(accept=(inbound("1"), inbound("2"))))
    first, second = pending(world)
    assert not first.taken_back and first.inbound == inbound("1")
    saved(world, act("req-2", HASH_B), ActChange(take_back=(second.inbox_id,)))
    assert [e.taken_back for e in pending(world)] == [False, True]


def test_a_row_that_no_longer_waits_is_not_taken_back(world: World) -> None:
    saved(world, act("req-1"), ActChange(accept=(inbound("1"),)))
    (entry,) = pending(world)
    take = ActChange(take_back=(entry.inbox_id,), side_logs=side("Gone").side_logs)
    saved(world, act("req-2", HASH_B), take)
    again = failure_of(run(world.acts.save(act("req-3", HASH_B), take)))
    assert (again.kind, again.detail) == ("conflict", {"check": "inbox_row_waiting"})
    assert run(world.inbox.mark_routed(entry.inbox_id, "sess-b", 1)) is None
    routed = failure_of(run(world.acts.save(act("req-4", HASH_B), take)))
    assert routed.detail == {"check": "inbox_row_waiting"}
    assert side_names(world) == ["Gone"]


def test_an_inbox_id_never_given_out_is_refused(world: World) -> None:
    refused = failure_of(run(world.acts.save(act(), ActChange(take_back=(41,)))))
    assert refused.kind == "invalid_input"


def test_outbox_rows_are_enqueued_and_marked_sent(world: World) -> None:
    saved(world, None, ActChange(enqueue=(notice(1), notice(2))))
    receipt = DeliveryReceipt(at=AT, channel="mac")
    saved(world, act(), ActChange(mark_sent=SentMark(notice(1).out_id, receipt)))
    first = run(world.outbox.row(notice(1).out_id))
    second = run(world.outbox.row(notice(2).out_id))
    assert isinstance(first, OutboxRow) and isinstance(second, OutboxRow)
    assert (first.state, second.state) == ("sent", "pending")


@pytest.mark.parametrize("ended", ["sent", "given_up"])
def test_a_row_to_mark_sent_that_has_ended_is_left_as_it_is(
    world: World, ended: str
) -> None:
    saved(world, None, ActChange(enqueue=(notice(1),)))
    out_id = notice(1).out_id
    run(world.outbox.start_send(out_id))
    if ended == "sent":
        run(world.outbox.mark_sent(out_id, DeliveryReceipt(at=AT, channel="telegram")))
    else:
        run(world.outbox.give_up(out_id, "Refused."))
    before = run(world.outbox.row(out_id))
    later = DeliveryReceipt(at="2026-11-26T08:00:00.000Z", channel="mac")
    change = dataclasses.replace(side("Notes"), mark_sent=SentMark(out_id, later))
    saved(world, act(), change)
    assert run(world.outbox.row(out_id)) == before
    assert run(world.acts.find("req-1")) is not None
    assert side_names(world) == ["Notes"]


def test_a_row_to_mark_sent_that_was_never_enqueued_is_invalid_input(
    world: World,
) -> None:
    mark = SentMark(notice(1).out_id, DeliveryReceipt(at=AT, channel="mac"))
    refused = failure_of(run(world.acts.save(act(), ActChange(mark_sent=mark))))
    assert refused.kind == "invalid_input"
    assert run(world.acts.find("req-1")) is None


def test_a_conversation_s_current_session_is_set_then_cleared(world: World) -> None:
    to = CurrentSession("telegram", "chat-1", SESSION)
    saved(world, act("req-1"), ActChange(current=to))
    assert run(world.conversations.current("telegram", "chat-1")) == SESSION
    cleared = dataclasses.replace(to, session_id=None)
    saved(world, act("req-2", HASH_B), ActChange(current=cleared))
    assert run(world.conversations.current("telegram", "chat-1")) is None


def test_skips_are_saved_once_and_read_back_by_the_ledger(world: World) -> None:
    ledger = SqliteJobLedger(world.connection)
    skip = JobSkip(job_id="water", due_at="2026-12-12T07:00:00.000Z")
    saved(world, act("req-1"), ActChange(skips=(skip,)))
    saved(world, act("req-2", HASH_B), ActChange(skips=(skip,)))
    assert run(ledger.skips()) == (skip,)


def test_a_run_started_by_hand_is_a_running_row_of_the_ledger(world: World) -> None:
    ledger = SqliteJobLedger(world.connection)
    by_hand = dataclasses.replace(ledger_row(), mode="by_hand")
    saved(world, act(), ActChange(ledger_row=by_hand))
    assert run(ledger.unsettled()) == (by_hand,)
    again = run(world.acts.save(act("req-2", HASH_B), ActChange(ledger_row=by_hand)))
    assert failure_of(again).kind == "conflict"


def test_a_run_by_hand_kept_on_this_mac_is_read_back_so(world: World) -> None:
    ledger = SqliteJobLedger(world.connection)
    kept = dataclasses.replace(ledger_row(), mode="by_hand", on_this_mac=True)
    saved(world, act(), ActChange(ledger_row=kept))
    assert run(ledger.unsettled()) == (kept,)


# --- repeats


def test_a_repeat_with_the_same_hash_writes_nothing_again(world: World) -> None:
    first = saved(world, act(), side("Plans"))
    again = saved(world, act(), side("Trips"))
    assert again == first
    assert side_names(world) == ["Plans"]


def test_a_request_id_reused_for_another_act_is_refused(world: World) -> None:
    saved(world, act(), side("Plans"))
    refused = failure_of(run(world.acts.save(act(args_hash=HASH_B), side("Trips"))))
    assert (refused.kind, refused.detail) == ("conflict", {"check": "same_request"})
    assert side_names(world) == ["Plans"]
    assert run(world.acts.find("req-1")) == act()


def test_a_note_is_found_and_its_repeat_writes_nothing(world: World) -> None:
    first = run(world.acts.note(act(call="job.pause")))
    assert first == run(world.acts.note(act(call="job.pause")))
    assert run(world.acts.find("req-1")) == act(call="job.pause")
    refused = failure_of(run(world.acts.note(act(args_hash=HASH_B))))
    assert refused.detail == {"check": "same_request"}


def test_an_act_never_saved_is_not_found(world: World) -> None:
    assert run(world.acts.find("req-9")) is None


def test_acts_saved_before_a_time_are_dropped(world: World) -> None:
    run(world.acts.note(act("old", saved_at="2026-12-09T05:00:00.000Z")))
    run(world.acts.note(act("new", saved_at="2026-12-11T05:00:00.000Z")))
    assert run(world.acts.drop_before("2026-12-10T05:00:00.000Z")) == 1
    assert run(world.acts.find("old")) is None
    assert run(world.acts.find("new")) is not None


# --- things that must hold, and all or nothing


def test_each_hold_that_no_longer_holds_stops_the_whole_save(world: World) -> None:
    saved(world, None, ActChange(enqueue=(notice(1),)))
    run(world.outbox.start_send(notice(1).out_id))
    run(world.outbox.mark_sent(notice(1).out_id, DeliveryReceipt(at=AT)))
    run(world.log.append(SESSION, [NewEvent("note", 1, {"text": "hi"}, AT)], 0))
    run(world.inbox.accept(dataclasses.replace(inbound("5"), conversation=SESSION)))
    world.connection.execute(
        "INSERT INTO occurrences (key, job_id, due_at, state, deliver_to, job_hash,"
        " job_json, claimed_at, v) VALUES ('water@1', 'water', ?,"
        " 'running', 'phone', ?, '{}', ?, 1)",
        (AT, HASH_A, AT),
    )
    broken = {
        "no_event_with_id": NoEventWithId(SESSION, event_id_for(SESSION, 1)),
        "no_message_waiting": NoMessageWaiting(SESSION),
        "outbox_row_open": OutboxRowOpen(notice(1).out_id),
        "job_not_running": JobNotRunning("water"),
        "log_unchanged": LogUnchanged(SESSION, 0),
    }
    for name, hold in broken.items():
        change = dataclasses.replace(side("Plans"), holds=(hold,))
        refused = failure_of(run(world.acts.save(act(name), change)))
        assert (refused.kind, refused.detail) == ("conflict", {"check": name})
    assert side_names(world) == []
    assert run(world.acts.find("no_event_with_id")) is None


def test_holds_that_hold_let_the_save_through(world: World) -> None:
    saved(world, None, ActChange(enqueue=(notice(1),)))
    holds = (
        NoEventWithId(SESSION, event_id_for(SESSION, 1)),
        NoMessageWaiting(SESSION),
        OutboxRowOpen(notice(1).out_id),
        JobNotRunning("water"),
        LogUnchanged(SESSION, 0),
        LogUnchanged("sess-none-yet", 0),
    )
    saved(world, act(), dataclasses.replace(side("Plans"), holds=holds))
    assert side_names(world) == ["Plans"]


def run_mark(kind: str, run_id: str) -> NewEvent:
    return NewEvent(kind, 1, {}, AT, run_id=run_id)


def held_open(world: World, run_id: str) -> Failure | int:
    change = dataclasses.replace(side("Plans"), holds=(RunOpen(SESSION, run_id),))
    return run(world.acts.save(act(f"req-{len(side_names(world))}"), change))


def test_a_run_holds_open_only_while_it_is_its_session_s_newest_and_not_ended(
    world: World,
) -> None:
    # No run yet: nothing is open.
    assert failure_of(held_open(world, "r1")).detail == {"check": "run_open"}
    run(world.log.append(SESSION, [run_mark(RUN_STARTED, "r1")], 0))
    assert not isinstance(held_open(world, "r1"), Failure)
    # Another run is not the open one.
    assert failure_of(held_open(world, "r2")).detail == {"check": "run_open"}
    run(world.log.append(SESSION, [run_mark(RUN_END, "r1")], 1))
    assert failure_of(held_open(world, "r1")).detail == {"check": "run_open"}
    run(world.log.append(SESSION, [run_mark(RUN_STARTED, "r2")], 2))
    assert not isinstance(held_open(world, "r2"), Failure)
    assert side_names(world) == ["Plans", "Plans"]


def test_a_part_that_fails_late_leaves_nothing_of_the_change(world: World) -> None:
    saved(world, None, ActChange(enqueue=(notice(1, "First words."),)))
    clash = ActChange(
        side_logs=side("Plans").side_logs,
        accept=(inbound("7"),),
        enqueue=(notice(1, "Other words."),),
    )
    refused = failure_of(run(world.acts.save(act(), clash)))
    assert refused.kind == "conflict"
    assert side_names(world) == []
    assert pending(world) == ()
    assert run(world.acts.find("req-1")) is None


# --- deleting a session


def _session_to_delete(world: World) -> SessionDelete:
    run(world.log.append(SESSION, [NewEvent("note", 1, {"text": "hi"}, AT)], 0))
    saved(world, act("named"), side("Plans"))
    return session_delete(SESSION)


def test_a_delete_removes_the_session_and_saves_the_record(world: World) -> None:
    delete = _session_to_delete(world)
    service = ServiceEvents(started=started(), events=(told("deleted"),))
    change = ActChange(delete=delete, service=service, enqueue=(notice(2),))
    saved(world, act("delete", call="session.delete"), change)
    assert events(world, SESSION) == ()
    assert events(world, side_log_id(SESSION)) == ()
    assert [e.type for e in events(world, service_session_id())] == [
        "session_started",
        "notice_saved",
    ]
    # The session's earlier act went with it; the delete's own is kept.
    assert run(world.acts.find("named")) is None
    assert run(world.acts.find("delete")) is not None


def test_a_deleted_session_takes_no_event_until_it_is_back(world: World) -> None:
    saved(world, act("delete"), ActChange(delete=_session_to_delete(world)))
    late = [NewEvent("note", 1, {"text": "late"}, AT)]
    for refused in (
        run(world.log.append(SESSION, late, 0)),
        run(world.acts.save(act("late", HASH_B), side("Trips"))),
    ):
        assert failure_of(refused).detail == {"check": "deleted"}
    back = ActChange(restore=(ThingName("chat", SESSION),))
    saved(world, act("back"), back)
    assert run(world.log.append(SESSION, late, 1)) == 2
    assert side_names(world) == ["Plans"]


def test_only_a_pending_message_the_delete_names_goes_with_its_session(
    world: World,
) -> None:
    waiting = dataclasses.replace(notice(3), session_id=SESSION)
    assert run(world.outbox.enqueue(waiting)) is None
    delete = _session_to_delete(world)
    refused = failure_of(run(world.acts.save(act("one"), ActChange(delete=delete))))
    assert refused.detail == {"check": "unsent"}
    named_too = dataclasses.replace(delete, unshown=frozenset({waiting.out_id}))
    saved(world, act("two"), ActChange(delete=named_too))
    assert run(world.outbox.due()) == ()


def test_a_message_being_sent_holds_its_session_though_the_delete_names_it(
    world: World,
) -> None:
    waiting = dataclasses.replace(notice(3), session_id=SESSION)
    assert run(world.outbox.enqueue(waiting)) is None
    assert run(world.outbox.start_send(waiting.out_id)) is None
    delete = dataclasses.replace(
        _session_to_delete(world), unshown=frozenset({waiting.out_id})
    )
    refused = failure_of(run(world.acts.save(act("one"), ActChange(delete=delete))))
    assert refused.detail == {"check": "unsent"}


def test_a_chat_whose_helper_has_a_run_open_is_not_deleted(world: World) -> None:
    delete = dataclasses.replace(_session_to_delete(world), helpers=("sess-help",))
    begun = [NewEvent("run_started", 1, {}, AT, run_id="run-1")]
    assert run(world.log.append("sess-help", begun, 0)) == 1
    refused = failure_of(run(world.acts.save(act("delete"), ActChange(delete=delete))))
    assert refused.detail == {"check": "open_run"}
    assert run(world.log.read(SESSION, 0)) != ()


def test_a_session_with_a_run_open_is_not_deleted(world: World) -> None:
    delete = _session_to_delete(world)
    run(world.log.append(SESSION, [NewEvent(RUN_STARTED, 1, {}, AT, run_id="r1")], 1))
    refused = failure_of(run(world.acts.save(act("delete"), ActChange(delete=delete))))
    assert refused.detail == {"check": "open_run"}


# --- values that break a rule


BROKEN_ACTS = {
    "an args hash that is no hash": act(args_hash="abc"),
    "an empty request id": act(request_id=""),
    "a time not in the saved form": act(saved_at="today"),
    "a session id that breaks the rule": act(session_id="has space"),
    "a presence proof with a key": act(
        proof=SavedProof(kind="presence", by="touch_id", key="k")
    ),
    "a request id that is not UTF-8": act(request_id="\ud800"),
    "signed text that is not UTF-8": act(
        proof=SavedProof(kind="signature", key="k", signature="s", signed_text="\ud800")
    ),
}


@pytest.mark.parametrize("broken", BROKEN_ACTS.values(), ids=BROKEN_ACTS.keys())
def test_an_act_that_breaks_a_rule_is_refused(world: World, broken: SavedAct) -> None:
    assert (
        failure_of(run(world.acts.save(broken, side("Plans")))).kind == "invalid_input"
    )
    assert failure_of(run(world.acts.note(broken))).kind == "invalid_input"
    assert side_names(world) == []


BROKEN_CHANGES = {
    "a side log of a bad session id": ActChange(
        side_logs=(SideLogEvents("has space", (named("x"),)),)
    ),
    "an inbox id of zero": ActChange(take_back=(0,)),
    "a mark on a bad out id": ActChange(
        mark_sent=SentMark("not-a-hash", DeliveryReceipt(at=AT))
    ),
    "a hold on a bad job id": ActChange(holds=(JobNotRunning("Not A Job"),)),
    "a hold on a bad event id": ActChange(holds=(NoEventWithId(SESSION, "x"),)),
    "a hold on a bad session id": ActChange(holds=(NoMessageWaiting("has space"),)),
    "a hold on a log before its start": ActChange(holds=(LogUnchanged(SESSION, -1),)),
    "a hold on a log of a bad session": ActChange(
        holds=(LogUnchanged("has space", 0),)
    ),
    "a hold on a bad out id": ActChange(holds=(OutboxRowOpen("x"),)),
    "a hold on a run of a bad id": ActChange(holds=(RunOpen(SESSION, "has space"),)),
    "service events with none but the start": ActChange(
        service=ServiceEvents(started=started(), events=())
    ),
    "a chat to delete with no saved time": ActChange(
        delete=SessionDelete(deleted_chat(SESSION, at="today"))
    ),
    "a chat to delete with a helper whose id breaks the rule": ActChange(
        delete=session_delete(SESSION, helpers=("has space",))
    ),
    "a chat to delete whose title is not UTF-8": ActChange(
        delete=SessionDelete(deleted_chat(SESSION, title="\ud800"))
    ),
    "a chat set aside with no check of it": ActChange(
        set_aside=(deleted_chat(SESSION),)
    ),
    "a message that breaks the inbox's rules": ActChange(
        accept=(dataclasses.replace(inbound(), native_id=""),)
    ),
    "an outbox row that breaks the outbox's rules": ActChange(
        enqueue=(dataclasses.replace(notice(1), out_id="x"),)
    ),
    "a ledger row not started by hand": ActChange(ledger_row=ledger_row()),
    "a ledger row by hand that is not UTF-8": ActChange(
        ledger_row=dataclasses.replace(ledger_row(), mode="by_hand", job_json="\ud800")
    ),
    "a folder name that is not UTF-8": ActChange(
        folders=(FolderRow("fold-a", "\ud800", AT),)
    ),
    "a folder with no name": ActChange(folders=(FolderRow("fold-a", "", AT),)),
    "a folder whose time is not saved form": ActChange(
        folders=(FolderRow("fold-a", "Plans", "today"),)
    ),
    "a thing brought back with no id": ActChange(bring_back=("",)),
    "a thing put off with no id": ActChange(put_off=(PutOffRow("", AT, AT),)),
    "a thing put off since no saved time": ActChange(
        put_off=(PutOffRow("question:q1", "today", AT),)
    ),
    "a thing put off until no saved time": ActChange(
        put_off=(PutOffRow("question:q1", AT, "tomorrow"),)
    ),
    "a thing put off that is not UTF-8": ActChange(
        put_off=(PutOffRow("\ud800", AT, AT),)
    ),
    "work to cancel with a bad id": ActChange(cancel_asked=("has space",)),
    "a skip of a bad job id": ActChange(skips=(JobSkip("Not A Job", AT),)),
    "a skip whose time is not saved form": ActChange(skips=(JobSkip("water", "x"),)),
    "work with a bad id": ActChange(
        operations=(OperationStart("has space", "memory.test", AT, {}),)
    ),
    "work with no call": ActChange(operations=(OperationStart("op-1", "", AT, {}),)),
    "work whose start is not saved form": ActChange(
        operations=(OperationStart("op-1", "memory.test", "now", {}),)
    ),
    "work about a bad session id": ActChange(
        operations=(OperationStart("op-1", "memory.test", AT, {}, "has space"),)
    ),
    "a conversation that breaks its rule": ActChange(
        current=CurrentSession("telegram", "", SESSION)
    ),
}


@pytest.mark.parametrize("broken", BROKEN_CHANGES.values(), ids=BROKEN_CHANGES.keys())
def test_a_change_that_breaks_a_rule_writes_nothing(
    world: World, broken: ActChange
) -> None:
    refused = failure_of(run(world.acts.save(act(), broken)))
    assert refused.kind == "invalid_input"
    assert run(world.acts.find("req-1")) is None


def test_a_result_over_the_size_limit_is_too_large(world: World) -> None:
    big = act(result={"text": "x" * LIMIT})
    assert failure_of(run(world.acts.note(big))).kind == "too_large"


def test_a_proof_over_the_size_limit_is_too_large(world: World) -> None:
    proof = SavedProof(
        kind="signature", key="k", signature="s", signed_text="x" * LIMIT
    )
    assert failure_of(run(world.acts.note(act(proof=proof)))).kind == "too_large"
    assert run(world.acts.find("req-1")) is None


def test_a_time_not_in_the_saved_form_drops_nothing(world: World) -> None:
    run(world.acts.note(act()))
    assert failure_of(run(world.acts.drop_before("today"))).kind == "invalid_input"
    assert run(world.acts.find("req-1")) is not None


def test_work_s_arguments_over_the_size_limit_are_too_large(world: World) -> None:
    big = OperationStart("op-1", "memory.test", AT, {"text": "x" * LIMIT})
    refused = failure_of(run(world.acts.save(act(), ActChange(operations=(big,)))))
    assert refused.kind == "too_large"


def test_an_event_over_the_size_limit_is_too_large(world: World) -> None:
    refused = failure_of(run(world.acts.save(act(), side("x" * LIMIT))))
    assert refused.kind == "too_large"
    assert run(world.acts.find("req-1")) is None


def test_a_planted_secret_is_not_in_the_file(tmp_path: Path) -> None:
    # A made-up secret in a session's name, a message and a result: the
    # scrubbing store takes each out before the file is written.
    connection = opened(tmp_path / "state.db")
    reached: list[str] = []
    redaction = Redaction((SECRET,), lambda store, _name: reached.append(store))
    acts = RedactingActStore(SqliteActStore(connection, FakeClock(), LIMIT), redaction)
    secret = SECRET.reveal()
    message = dataclasses.replace(inbound(), text=f"my key is {secret}")
    service = ServiceEvents(started=started(), events=(told(f"key {secret}"),))
    change = ActChange(
        side_logs=side(f"key {secret}").side_logs, accept=(message,), service=service
    )
    assert isinstance(run(acts.save(act(result={"said": secret}), change)), int)
    connection.close()
    stored = b"".join(path.read_bytes() for path in tmp_path.iterdir())
    assert secret.encode() not in stored
    assert reached == ["act store"] * 4


def test_a_yes_whose_changes_hold_a_secret_saves_nothing(world: World) -> None:
    acts = RedactingActStore(world.acts, Redaction((SECRET,), lambda _s, _n: None))
    yes = dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        changes=(ChangedCall(0, {"body": f"the key is {SECRET.reveal()}"}),),
    )  # fmt: skip
    refused = failure_of(run(acts.save(act(), ActChange(accept=(yes,)))))
    assert refused.kind == "invalid_input"
    assert run(world.inbox.pending()) == ()


# --- a job, set up, changed or removed by an act


def jobs_of(world: World) -> list[tuple[str, str]]:
    return [(each.id, each.name) for each in jobs_on(world.connection)]


def refused_check(world: World, change: ActChange) -> object:
    failure = failure_of(run(world.acts.save(act("req-9", HASH_B), change)))
    assert (failure.kind, failure.effect) == ("conflict", "none")
    assert run(world.acts.find("req-9")) is None
    return failure.detail["check"]


def test_an_act_sets_up_changes_and_removes_a_job(world: World) -> None:
    first = job()
    saved(world, act("req-1"), ActChange(put_job=JobPut(first, None, YOU)))
    after = dataclasses.replace(first, name="My notes")
    put = JobPut(after, job_hash(job_json(first)), YOU)
    saved(world, act("req-2", HASH_B), ActChange(put_job=put))
    assert jobs_of(world) == [("morning-notes", "My notes")]
    saved(world, act("req-3"), ActChange(remove_job=JobRemoval("morning-notes", YOU)))
    assert jobs_of(world) == []


def found[T](awaited: Coroutine[Any, Any, T | Failure]) -> T:
    got = run(awaited)
    assert not isinstance(got, Failure), got
    return got


def test_a_removed_job_is_kept_with_its_links_and_what_changed_until_it_is_emptied(
    world: World,
) -> None:
    first = dataclasses.replace(
        job(), skill="tidy", from_chat="sess-a", channel="terminal", kept_here=True
    )
    name = ThingName("job", first.id)
    chat = ByRun("sess-a", "run-1")
    saved(world, act("req-1"), ActChange(put_job=JobPut(first, None, chat)))
    links = SqliteLinkStore(world.connection)
    skill = ThingName("skill", "tidy")
    assert len(found(links.linked_to(skill))) == 1
    gone = ActChange(remove_job=JobRemoval(first.id, YOU))
    saved(world, act("req-2", HASH_B), gone)
    assert found(links.linked_to(skill)) == ()
    assert found(links.linked_to(ThingName("chat", "sess-a"))) == ()
    kept = found(SqliteDeletedStore(world.connection).get(name))
    assert kept == DeletedThing(name, first.name, True, AT)
    changes = found(SqliteChangeStore(world.connection).of(name))
    assert [(each.what, each.by) for each in changes] == [
        ("made", chat),
        ("deleted", YOU),
    ]
    assert changes[0].after is not None
    # It never ran, and its id is used all the same.
    again = ActChange(put_job=JobPut(first, None, YOU))
    assert refused_check(world, again) == "job_id_unused"
    emptied = ThingChange(name, "emptied", AT, YOU, None, None)
    saved(world, act("req-3"), ActChange(empty=(name,), changes=(emptied,)))
    changes = found(SqliteChangeStore(world.connection).of(name))
    assert all(each.before is None and each.after is None for each in changes)
    assert refused_check(world, again) == "job_id_unused"


def test_a_restored_job_is_the_same_job_with_its_links(world: World) -> None:
    first = dataclasses.replace(job(), skill="tidy", from_chat="sess-a", paused_at=AT)
    name = ThingName("job", first.id)
    saved(world, act("req-1"), ActChange(put_job=JobPut(first, None, YOU)))
    before = found(SqliteJobStore(world.connection).all())
    gone = ActChange(remove_job=JobRemoval(first.id, YOU))
    saved(world, act("req-2", HASH_B), gone)
    assert found(SqliteJobStore(world.connection).all()) == ()
    saved(world, act("req-3"), ActChange(restore=(name,)))
    assert found(SqliteJobStore(world.connection).all()) == before
    links = SqliteLinkStore(world.connection)
    assert len(found(links.linked_to(ThingName("skill", "tidy")))) == 1
    assert len(found(links.linked_to(ThingName("chat", "sess-a")))) == 1


def test_a_job_is_not_changed_or_removed_by_nobody(world: World) -> None:
    nobody = ByYou("")
    for change in (
        ActChange(put_job=JobPut(job(), None, nobody)),
        ActChange(remove_job=JobRemoval("morning-notes", nobody)),
    ):
        failure = failure_of(run(world.acts.save(act(), change)))
        assert failure.kind == "invalid_input"


def test_a_secret_in_the_name_of_what_changed_a_job_is_scrubbed(world: World) -> None:
    redaction = Redaction((SECRET,), lambda _store, _name: None)
    acts = RedactingActStore(world.acts, redaction)
    app = ByYou(f"app {SECRET.reveal()}")
    for request, change in (
        ("req-1", ActChange(put_job=JobPut(job(), None, app))),
        ("req-2", ActChange(remove_job=JobRemoval(job().id, app))),
    ):
        assert not isinstance(run(acts.save(act(request), change)), Failure)
    changes = found(SqliteChangeStore(world.connection).of(ThingName("job", job().id)))
    assert [SECRET.reveal() in str(each.by) for each in changes] == [False, False]


def test_an_act_whose_job_is_refused_writes_nothing_at_all(world: World) -> None:
    saved(world, act("req-1"), ActChange(put_job=JobPut(job(), None, YOU)))
    named_too = side("Plans")
    again = dataclasses.replace(named_too, put_job=JobPut(job(), None, YOU))
    assert refused_check(world, again) == "job_id_unused"
    moved = dataclasses.replace(named_too, put_job=JobPut(job(), HASH_A, YOU))
    assert refused_check(world, moved) == "job_unchanged"
    assert events(world, side_log_id(SESSION)) == ()
    assert jobs_of(world) == [("morning-notes", "Morning notes")]


def test_a_job_that_breaks_a_rule_is_not_saved_by_an_act(world: World) -> None:
    wrong = dataclasses.replace(job(), zone="Mars/Olympus")
    failure = failure_of(
        run(world.acts.save(act(), ActChange(put_job=JobPut(wrong, None, YOU))))
    )
    assert failure.kind == "invalid_input"
    assert jobs_of(world) == []


NOTES = "morning-notes@2026-11-30T06:30:00Z"


@pytest.mark.parametrize(
    ("state", "reason", "begun", "check"),
    [
        ("running", None, False, "job_run_ended"),
        ("waiting", "question", False, "job_run_ended"),
        ("waiting", "sign_in_needed:mail", True, "job_run_ended"),
        # It waits for a sign-in before its first step, so nothing goes on.
        ("waiting", "sign_in_needed:mail", False, None),
        ("ok", None, True, None),
    ],
)
def test_a_job_is_not_removed_while_a_run_of_it_goes_on(
    world: World, state: Any, reason: str | None, begun: bool, check: str | None
) -> None:
    saved(world, act("req-1"), ActChange(put_job=JobPut(job(), None, YOU)))
    running = ledger_row(NOTES)
    ledger = SqliteJobLedger(world.connection)
    assert run(ledger.record_tick((running,), {}, ())) is None
    if state != "running":
        assert run(ledger.move(NOTES, state, reason, AT)) is None
    if begun:
        assert running.session_id is not None
        first = run(world.log.append(running.session_id, (started(),), 0))
        assert not isinstance(first, Failure), first
    gone = ActChange(remove_job=JobRemoval("morning-notes", YOU))
    if check is not None:
        assert refused_check(world, gone) == check
        assert len(jobs_of(world)) == 1
        return
    saved(world, act("req-2", HASH_B), gone)
    assert jobs_of(world) == []
    # Its runs stay, so its id is never used again.
    again = ActChange(put_job=JobPut(job(), None, YOU))
    assert refused_check(world, again) == "job_id_unused"


def test_a_job_that_is_gone_is_removed_already(world: World) -> None:
    saved(world, act(), ActChange(remove_job=JobRemoval("gone", YOU)))
    assert run(world.acts.find("req-1")) == act()
