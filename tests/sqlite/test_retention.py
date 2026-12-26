"""Export, delete, the list of blob hashes in use, and the size report."""

import dataclasses
import errno
import hashlib
import json
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters import FileBlobStore
from lamplighter.adapters.sqlite import (
    DeleteReport,
    ExportReport,
    SizeReport,
    SqliteConversations,
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteInbox,
    SqliteJobLedger,
    SqliteOutbox,
    delete_session,
    export_folder_name,
    export_for_request,
    export_session,
    hashes_in_use,
    store_sizes,
)
from lamplighter.app.main import told_deleted
from lamplighter.core.event_types import MEMORY_SNAPSHOT
from lamplighter.core.memory_settings import MemorySettings
from lamplighter.core.memory_snapshot import snapshot_payload
from lamplighter.ports import (
    Begun,
    BlobHandle,
    DeliveryReceipt,
    Failure,
    Inbound,
    NewEvent,
    Outbound,
    StoredItems,
    deleted_notice_id,
    event_id_for,
    notice_out_id,
    out_id_for,
    service_session_id,
    side_log_id,
    to_plain,
)
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, failure_of, note, opened, run
from tests.store_samples import DONE, PHOTO, TIMED_OUT, action, inbound, with_photo
from tests.test_job_runs import row_of as job_row

LIMIT = 100_000


class Store:
    """A store on a temporary folder, with every adapter on one connection."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.clock = FakeClock()
        self.connection = opened(folder / "state.db")
        self.log = SqliteEventLog(self.connection, {}, LIMIT)
        self.ledger = SqliteEffectLedger(self.connection, self.clock, LIMIT)
        self.inbox = SqliteInbox(self.connection, LIMIT)
        self.blobs = FileBlobStore(folder / "blobs", self.clock, LIMIT)
        self.outbox = SqliteOutbox(self.connection, self.clock, LIMIT)
        self.audit_dir = folder / "audit"

    def put(self, data: bytes) -> BlobHandle:
        handle = run(self.blobs.put(data, "text/plain"))
        assert isinstance(handle, BlobHandle), handle
        return handle

    def append(self, session_id: str, *events: NewEvent) -> None:
        infos = run(self.log.read(session_id, 0))
        assert not isinstance(infos, Failure)
        assert isinstance(run(self.log.append(session_id, events, len(infos))), int)

    def export(self, session_id: str, folder: Path) -> ExportReport | Failure:
        return run(
            export_session(self.connection, self.blobs, session_id, folder, self.clock)
        )

    def delete(self, session_id: str, folder: Path) -> DeleteReport | Failure:
        return run(
            delete_session(
                self.connection,
                self.blobs,
                session_id,
                folder,
                self.clock,
                self.audit_dir,
                lambda exported: told_deleted(session_id, exported, AT),
                LIMIT,
            )
        )


def holding(handle: BlobHandle) -> NewEvent:
    return NewEvent(type="note", v=1, payload={"file": to_plain(handle)}, at=AT)


def mark(kind: str) -> NewEvent:
    return NewEvent(type=kind, v=1, payload={}, at=AT, run_id="run-1")


@pytest.fixture
def store(tmp_path: Path) -> Store:
    made = Store(tmp_path / "store")
    shared = made.put(b"shared by two sessions")
    own = made.put(b"only in sess-a")
    made.append("sess-a", note("one"), holding(shared), holding(own))
    made.append("sess-b", holding(shared))
    accepted = run(made.inbox.accept(inbound("1")))
    run(made.inbox.accept(inbound("2")))
    assert not isinstance(accepted, Failure)
    run(made.inbox.mark_routed(accepted.inbox_id, "sess-a", 1))
    begun = run(made.ledger.begin(action("sess-a"), None, None))
    assert isinstance(begun, Begun)
    run(made.ledger.finish(begun.effect.effect_id, DONE))
    assert run(made.outbox.enqueue(to_you("sess-a", 3))) is None
    assert run(made.outbox.mark_sent(out_id_for("sess-a", 3), RECEIPT)) is None
    assert run(made.outbox.enqueue(to_you("sess-d", 1))) is None
    return made


RECEIPT = DeliveryReceipt(at=AT)


def to_you(session_id: str, seq: int) -> Outbound:
    return Outbound(
        out_id=out_id_for(session_id, seq),
        session_id=session_id,
        kind="reply",
        text="The kettle is on.",
    )


def lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_an_export_writes_the_rows_the_blobs_and_a_manifest(
    store: Store, tmp_path: Path
) -> None:
    report = store.export("sess-a", tmp_path / "out")
    assert isinstance(report, ExportReport), report
    out = tmp_path / "out"
    events = lines(out / "events.jsonl")
    assert [e["seq"] for e in events] == [1, 2, 3]
    assert events[0]["payload"] == {"text": "one"}
    assert events[0]["event_id"] == event_id_for("sess-a", 1)
    (effect,) = lines(out / "effects.jsonl")
    assert effect["state"] == "done"
    assert isinstance(effect["action"], dict)
    (routed,) = lines(out / "inbox.jsonl")
    assert routed["native_id"] == "1"
    assert routed["routed_session_id"] == "sess-a"
    shared = hashlib.sha256(b"shared by two sessions").hexdigest()
    own = hashlib.sha256(b"only in sess-a").hexdigest()
    assert sorted(p.name for p in (out / "blobs").iterdir()) == sorted([shared, own])
    assert (out / "blobs" / own).read_bytes() == b"only in sess-a"
    (sent,) = lines(out / "outbox.jsonl")
    assert sent["state"] == "sent"
    assert sent["outbound"] == to_plain(to_you("sess-a", 3))
    assert sent["receipt"] == {"at": AT, "channel": None, "native_ids": []}
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["format"] == 5
    assert manifest["session_id"] == "sess-a"
    assert manifest["exported_at"] == AT
    assert (manifest["last_seq"], manifest["events"]) == (3, 3)
    assert (manifest["effects"], manifest["inbox"], manifest["outbox"]) == (1, 1, 1)
    assert sorted(manifest["blobs"]) == sorted([shared, own])
    assert report.outbox == 1
    for name in ("events.jsonl", "effects.jsonl", "inbox.jsonl", "outbox.jsonl"):
        digest = hashlib.sha256((out / name).read_bytes()).hexdigest()
        assert manifest["sha256"][name] == digest
    assert report.last_seq == 3


def test_an_export_refuses_a_folder_that_exists(store: Store, tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    assert failure_of(store.export("sess-a", tmp_path / "out")).kind == "invalid_input"


def test_an_export_of_a_session_that_does_not_exist_writes_nothing(
    store: Store, tmp_path: Path
) -> None:
    assert failure_of(store.export("nobody", tmp_path / "out")).kind == "invalid_input"
    assert not (tmp_path / "out").exists()


def test_an_export_with_a_missing_blob_fails_and_writes_no_manifest(
    store: Store, tmp_path: Path
) -> None:
    own = hashlib.sha256(b"only in sess-a").hexdigest()
    (store.folder / "blobs" / own).unlink()
    assert failure_of(store.export("sess-a", tmp_path / "out")).kind == "fatal"
    assert not (tmp_path / "out" / "manifest.json").exists()


def test_a_blob_named_by_its_hash_alone_goes_into_the_copy_before_the_delete(
    store: Store, tmp_path: Path
) -> None:
    # The sweep keeps it while the row lives and may take it afterwards, so
    # the copy must hold it or the delete would lose it.
    kept = store.put(b"the file as it was")
    named = NewEvent(type="note", v=1, payload={"hash": kept.sha256}, at=AT)
    store.append("sess-c", named)
    report = store.delete("sess-c", tmp_path / "out")
    assert isinstance(report, DeleteReport), report
    assert report.export.blobs == (kept.sha256,)
    copied = tmp_path / "out" / "blobs" / kept.sha256
    assert copied.read_bytes() == b"the file as it was"
    assert events_in(store, "sess-c") == ()


def test_a_chat_begun_with_no_memory_is_deleted_beside_a_saved_empty_file(
    store: Store, tmp_path: Path
) -> None:
    # The snapshot's fingerprint is that of no bytes, which every empty file
    # is saved under, whichever chat saved it.
    empty = store.put(b"")
    settings = MemorySettings(True, 1_000, 10, 10)
    nothing = snapshot_payload(StoredItems((), ()), settings, False, 4)
    assert nothing["hash"] == empty.sha256
    began = NewEvent(type=MEMORY_SNAPSHOT, v=1, payload=nothing, at=AT)
    store.append("sess-c", began)
    report = store.delete("sess-c", tmp_path / "out")
    assert isinstance(report, DeleteReport), report
    assert events_in(store, "sess-c") == ()


def test_a_damaged_blob_named_by_its_hash_alone_does_not_stop_the_delete(
    store: Store, tmp_path: Path
) -> None:
    kept = store.put(b"the file as it was")
    (store.folder / "blobs" / kept.sha256).write_bytes(b"other bytes")
    named = NewEvent(type="note", v=1, payload={"hash": kept.sha256}, at=AT)
    store.append("sess-c", named)
    report = store.delete("sess-c", tmp_path / "out")
    assert isinstance(report, DeleteReport), report
    assert (report.export.blobs, report.export.blobs_gone) == ((), (kept.sha256,))
    assert not (tmp_path / "out" / "blobs" / kept.sha256).exists()


def test_a_hash_that_names_no_blob_does_not_stop_an_export(
    store: Store, tmp_path: Path
) -> None:
    named = NewEvent(type="note", v=1, payload={"cause": "c" * 64}, at=AT)
    store.append("sess-c", named)
    assert isinstance(store.export("sess-c", tmp_path / "out"), ExportReport)


def test_a_row_whose_json_does_not_read_is_fatal_and_stops_the_delete(
    store: Store, tmp_path: Path
) -> None:
    store.connection.execute(
        "UPDATE events SET payload = '{not json' WHERE session_id = 'sess-b'"
    )
    failure = failure_of(store.delete("sess-b", tmp_path / "out"))
    assert (failure.kind, failure.effect) == ("fatal", "none")
    assert not (tmp_path / "out").exists()


def test_a_full_drive_during_an_export_is_unavailable(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: object, **__: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr("lamplighter.adapters.sqlite.retention.write_flushed", full)
    failure = failure_of(store.export("sess-a", tmp_path / "out"))
    assert (failure.kind, failure.effect) == ("unavailable", "none")


def events_in(store: Store, session_id: str) -> tuple[object, ...]:
    events = run(store.log.read(session_id, 0))
    assert not isinstance(events, Failure), events
    return events


def count(connection: sqlite3.Connection, sql: str) -> int:
    (found,) = connection.execute(sql).fetchone()
    return found


def test_a_delete_removes_the_session_and_keeps_every_other(
    store: Store, tmp_path: Path
) -> None:
    report = store.delete("sess-a", tmp_path / "out")
    assert isinstance(report, DeleteReport), report
    assert report.log_cleared
    assert (tmp_path / "out" / "manifest.json").exists()
    c = store.connection
    assert count(c, "SELECT count(*) FROM events WHERE session_id = 'sess-a'") == 0
    assert count(c, "SELECT count(*) FROM events WHERE session_id = 'sess-b'") == 1
    assert count(c, "SELECT count(*) FROM effects") == 0
    assert count(c, "SELECT count(*) FROM inbox") == 1
    pending = run(store.inbox.pending())
    assert not isinstance(pending, Failure)
    assert [e.inbound.native_id for e in pending] == ["2"]


def test_after_a_delete_the_sweep_removes_only_the_blobs_nothing_uses(
    store: Store, tmp_path: Path
) -> None:
    young = store.put(b"put a minute ago")
    store.clock.wall += timedelta(hours=2)
    store.put(b"put a minute ago")
    report = store.delete("sess-a", tmp_path / "out")
    assert isinstance(report, DeleteReport), report
    in_use = hashes_in_use(store.connection)
    assert not isinstance(in_use, Failure)
    assert store.blobs.remove_unused(in_use) == 1
    left = {p.name for p in (store.folder / "blobs").iterdir()}
    assert hashlib.sha256(b"shared by two sessions").hexdigest() in left
    assert young.sha256 in left
    assert hashlib.sha256(b"only in sess-a").hexdigest() not in left


def test_a_delete_removes_the_session_s_audit_packets_and_keeps_every_other(
    store: Store, tmp_path: Path
) -> None:
    for session in ("sess-a", "sess-b"):
        (store.audit_dir / session).mkdir(parents=True)
        (store.audit_dir / session / "run-1.txt").write_text("Made-up packet.\n")
    report = store.delete("sess-a", tmp_path / "out")
    assert isinstance(report, DeleteReport), report
    assert report.packets_removed
    assert report.packets == store.audit_dir / "sess-a"
    assert sorted(path.name for path in store.audit_dir.iterdir()) == ["sess-b"]
    # A packet is never put in the export: the label's text goes with its session.
    assert not list((tmp_path / "out").rglob("run-1.txt"))


def test_a_delete_of_a_session_with_no_audit_packets_says_none_were_left(
    store: Store, tmp_path: Path
) -> None:
    report = store.delete("sess-a", tmp_path / "out")
    assert isinstance(report, DeleteReport), report
    assert report.packets_removed


def test_packets_that_cannot_be_removed_are_said_after_the_rows_are_gone(
    store: Store, tmp_path: Path
) -> None:
    # A file where the session's folder would be cannot be removed as one.
    store.audit_dir.mkdir()
    (store.audit_dir / "sess-a").write_text("Made-up file in the way.\n")
    report = store.delete("sess-a", tmp_path / "out")
    assert isinstance(report, DeleteReport), report
    assert not report.packets_removed
    c = store.connection
    assert count(c, "SELECT count(*) FROM events WHERE session_id = 'sess-a'") == 0


def test_a_refused_delete_leaves_the_audit_packets(
    store: Store, tmp_path: Path
) -> None:
    store.append("sess-b", mark("run_started"))
    (store.audit_dir / "sess-b").mkdir(parents=True)
    (store.audit_dir / "sess-b" / "run-0.txt").write_text("Made-up packet.\n")
    assert failure_of(store.delete("sess-b", tmp_path / "out")).kind == "conflict"
    assert (store.audit_dir / "sess-b" / "run-0.txt").exists()


def test_a_session_whose_run_has_not_ended_is_not_deleted(
    store: Store, tmp_path: Path
) -> None:
    store.append("sess-b", mark("run_started"))
    failure = failure_of(store.delete("sess-b", tmp_path / "out"))
    assert failure.kind == "conflict"
    assert not (tmp_path / "out").exists()
    store.append("sess-b", mark("run_end"))
    assert isinstance(store.delete("sess-b", tmp_path / "out"), DeleteReport)


def test_a_session_with_an_unsettled_effect_is_not_deleted(
    store: Store, tmp_path: Path
) -> None:
    begun = run(store.ledger.begin(action("sess-b"), None, None))
    assert isinstance(begun, Begun)
    run(store.ledger.finish(begun.effect.effect_id, TIMED_OUT))
    failure = failure_of(store.delete("sess-b", tmp_path / "out"))
    assert failure.kind == "conflict"
    assert count(store.connection, "SELECT count(*) FROM events") == 4


def test_a_job_s_session_whose_occurrence_is_not_settled_is_not_deleted(
    store: Store, tmp_path: Path
) -> None:
    ledger = SqliteJobLedger(store.connection)
    row = dataclasses.replace(job_row(), session_id="sess-b")
    assert run(ledger.record_tick((row,), {}, ())) is None
    refused = failure_of(store.delete("sess-b", tmp_path / "out"))
    assert refused.kind == "conflict"
    assert "job run not yet settled" in refused.message
    assert not (tmp_path / "out").exists()
    at = "2026-11-26T09:30:00.000Z"
    assert run(ledger.move(row.key, "ok", None, at)) is None
    assert isinstance(store.delete("sess-b", tmp_path / "out"), DeleteReport)


def test_an_event_saved_between_the_export_and_the_delete_stops_the_delete(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import lamplighter.adapters.sqlite.retention as retention

    real_export = retention.export_session

    async def export_then_write(
        connection: sqlite3.Connection,
        blobs: FileBlobStore,
        session_id: str,
        folder: Path,
        clock: FakeClock,
    ) -> ExportReport | Failure:
        report = await real_export(connection, blobs, session_id, folder, clock)
        # The service writes to the session while the delete is under way.
        assert await store.log.append("sess-a", [note("late")], 3) == 4
        return report

    monkeypatch.setattr(retention, "export_session", export_then_write)
    failure = failure_of(store.delete("sess-a", tmp_path / "out"))
    assert failure.kind == "conflict"
    assert (
        count(
            store.connection, "SELECT count(*) FROM events WHERE session_id = 'sess-a'"
        )
        == 4
    )


def test_a_delete_stopped_in_its_transaction_leaves_the_audit_packets(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The packets go only after the rows: an audit that wrote one while
    # the delete ran would otherwise see the session still there.
    import lamplighter.adapters.sqlite.retention as retention

    real_export = retention.export_session

    async def export_then_write(
        connection: sqlite3.Connection,
        blobs: FileBlobStore,
        session_id: str,
        folder: Path,
        clock: FakeClock,
    ) -> ExportReport | Failure:
        report = await real_export(connection, blobs, session_id, folder, clock)
        assert await store.log.append("sess-a", [note("late")], 3) == 4
        return report

    monkeypatch.setattr(retention, "export_session", export_then_write)
    (store.audit_dir / "sess-a").mkdir(parents=True)
    (store.audit_dir / "sess-a" / "run-1.txt").write_text("Made-up packet.\n")
    assert failure_of(store.delete("sess-a", tmp_path / "out")).kind == "conflict"
    assert (store.audit_dir / "sess-a" / "run-1.txt").exists()


def test_a_delete_leaves_no_copy_of_the_rows_in_the_file(
    store: Store, tmp_path: Path
) -> None:
    secret = "a made-up note that must not outlive its session"
    store.append("sess-a", note(secret))
    assert isinstance(store.delete("sess-a", tmp_path / "out"), DeleteReport)
    store.connection.close()
    for name in ("state.db", "state.db-wal"):
        path = store.folder / name
        if path.exists():
            assert secret.encode() not in path.read_bytes(), name


def test_the_hashes_in_use_include_every_hex_run_in_saved_json(store: Store) -> None:
    run(store.inbox.accept(with_photo("3")))
    in_use = hashes_in_use(store.connection)
    assert not isinstance(in_use, Failure)
    assert hashlib.sha256(b"only in sess-a").hexdigest() in in_use
    assert action("sess-a").effect_key in in_use
    assert PHOTO.handle.sha256 in in_use


def test_a_delete_while_another_process_reads_leaves_the_log_for_the_next_open(
    store: Store, tmp_path: Path
) -> None:
    reader = opened(store.folder / "state.db")
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM events").fetchone()
    report = store.delete("sess-b", tmp_path / "out")
    reader.execute("ROLLBACK")
    assert isinstance(report, DeleteReport), report
    assert not report.log_cleared


def test_the_size_report_counts_the_file_the_tables_and_the_sessions(
    store: Store,
) -> None:
    report = store_sizes(store.connection, store.folder / "state.db")
    assert isinstance(report, SizeReport), report
    assert report.file_bytes > 0
    assert report.pages > 0
    assert {t.table: t.rows for t in report.tables} == {
        "events": 4,
        "effects": 1,
        "inbox": 2,
        "outbox": 2,
    }
    assert [s.session_id for s in report.largest_sessions] == ["sess-a", "sess-b"]
    assert report.largest_sessions[0].events == 3


def test_a_delete_removes_the_sessions_outbox_rows_and_keeps_the_others(
    store: Store, tmp_path: Path
) -> None:
    assert isinstance(store.delete("sess-a", tmp_path / "out"), DeleteReport)
    rows = store.connection.execute(
        "SELECT session_id FROM outbox ORDER BY session_id"
    ).fetchall()
    # The other row is the notice that the session was deleted.
    assert sorted(rows) == sorted([("sess-d",), (service_session_id(),)])


def test_a_session_with_a_message_not_yet_sent_is_not_deleted(
    store: Store, tmp_path: Path
) -> None:
    store.append("sess-d", note("waiting"))
    refused = failure_of(store.delete("sess-d", tmp_path / "out"))
    assert refused.kind == "conflict"
    assert "not yet sent" in refused.message
    assert not (tmp_path / "out").exists()
    assert run(store.outbox.mark_sent(out_id_for("sess-d", 1), RECEIPT)) is None
    assert isinstance(store.delete("sess-d", tmp_path / "out"), DeleteReport)


def test_an_outbox_row_sent_between_the_export_and_the_delete_stops_the_delete(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run(store.outbox.enqueue(to_you("sess-a", 9))) is None
    assert run(store.outbox.mark_sent(out_id_for("sess-a", 9), RECEIPT)) is None
    import lamplighter.adapters.sqlite.retention as retention

    real_export = retention.export_session

    async def export_then_change(
        connection: sqlite3.Connection,
        blobs: FileBlobStore,
        session_id: str,
        folder: Path,
        clock: FakeClock,
    ) -> ExportReport | Failure:
        report = await real_export(connection, blobs, session_id, folder, clock)
        # A row of the session changes while the delete is under way.
        store.connection.execute(
            "UPDATE outbox SET sent_at = '2026-11-26T08:00:00.000Z' WHERE out_id = ?",
            (out_id_for("sess-a", 9),),
        )
        return report

    monkeypatch.setattr(retention, "export_session", export_then_change)
    refused = failure_of(store.delete("sess-a", tmp_path / "out"))
    assert refused.kind == "conflict"
    assert store.connection.execute("SELECT count(*) FROM outbox").fetchone() == (3,)


def test_a_delete_takes_the_native_ids_of_the_sessions_rows_with_it(
    store: Store, tmp_path: Path
) -> None:
    shown = DeliveryReceipt(at=AT, channel="telegram", native_ids=("m:1:7",))
    for session_id in ("sess-a", "sess-b"):
        assert run(store.outbox.enqueue(to_you(session_id, 8))) is None
        out_id = out_id_for(session_id, 8)
        assert run(store.outbox.start_send(out_id)) is None
        receipt = dataclasses.replace(shown, native_ids=(f"m:1:{session_id}",))
        assert run(store.outbox.mark_sent(out_id, receipt)) is None
    assert isinstance(store.delete("sess-a", tmp_path / "out"), DeleteReport)
    assert run(store.outbox.session_of("telegram", "m:1:sess-a")) is None
    assert run(store.outbox.session_of("telegram", "m:1:sess-b")) == "sess-b"


def test_a_session_whose_message_was_given_up_can_be_deleted(
    store: Store, tmp_path: Path
) -> None:
    store.append("sess-d", note("waiting"))
    out_id = out_id_for("sess-d", 1)
    assert run(store.outbox.start_send(out_id)) is None
    assert run(store.outbox.give_up(out_id, "The channel refused it.")) is None
    assert isinstance(store.delete("sess-d", tmp_path / "out"), DeleteReport)


def test_a_delete_leaves_no_conversation_on_the_deleted_session(
    store: Store, tmp_path: Path
) -> None:
    conversations = SqliteConversations(store.connection)
    assert run(conversations.set_current("telegram", "c:1", "sess-a")) is None
    assert run(conversations.set_current("telegram", "c:2", "sess-b")) is None
    assert isinstance(store.delete("sess-a", tmp_path / "out"), DeleteReport)
    assert run(conversations.current("telegram", "c:1")) is None
    assert run(conversations.current("telegram", "c:2")) == "sess-b"


def side_note(session_id: str, text: str) -> NewEvent:
    return NewEvent(
        type="session_named", v=1, payload={"session": session_id, "name": text}, at=AT
    )


def test_an_export_writes_the_side_log_and_counts_it(
    store: Store, tmp_path: Path
) -> None:
    store.append(side_log_id("sess-a"), side_note("sess-a", "Shopping"))
    report = store.export("sess-a", tmp_path / "out")
    assert isinstance(report, ExportReport), report
    (named,) = lines(tmp_path / "out" / "side_log.jsonl")
    assert named["payload"] == {"session": "sess-a", "name": "Shopping"}
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert (manifest["side_log"], report.side_log) == (1, 1)
    digest = hashlib.sha256((tmp_path / "out" / "side_log.jsonl").read_bytes())
    assert manifest["sha256"]["side_log.jsonl"] == digest.hexdigest()


def test_a_delete_removes_the_side_log_and_the_link_s_rows_of_the_session(
    store: Store, tmp_path: Path
) -> None:
    store.append(side_log_id("sess-a"), side_note("sess-a", "Shopping"))
    store.append(side_log_id("sess-b"), side_note("sess-b", "Garden"))
    for session_id in ("sess-a", "sess-b"):
        store.connection.execute(
            "INSERT INTO act_requests (request_id, call, args_hash, result,"
            " session_id, saved_at, v) VALUES (?, 'session.name', ?, '{}', ?, ?, 1)",
            (f"req-{session_id}", "a" * 64, session_id, AT),
        )
        store.connection.execute(
            "INSERT INTO operations (operation_id, started_by, state, started_at,"
            " params, session_id, v) VALUES (?, 'req', 'done', ?, '{}', ?, 1)",
            (f"op-{session_id}", AT, session_id),
        )
    assert isinstance(store.delete("sess-a", tmp_path / "out"), DeleteReport)
    for table in ("act_requests", "operations"):
        rows = store.connection.execute(f"SELECT session_id FROM {table}").fetchall()
        assert rows == [("sess-b",)], table
    logs = store.connection.execute(
        "SELECT DISTINCT session_id FROM events WHERE session_id IN (?, ?)",
        (side_log_id("sess-a"), side_log_id("sess-b")),
    ).fetchall()
    assert logs == [(side_log_id("sess-b"),)]


def service_events(store: Store) -> list[tuple[int, str, dict[str, object]]]:
    rows = store.connection.execute(
        "SELECT seq, type, payload FROM events WHERE session_id = ? ORDER BY seq",
        (service_session_id(),),
    ).fetchall()
    return [(seq, kind, json.loads(payload)) for seq, kind, payload in rows]


def test_a_delete_saves_that_the_session_went_with_its_notice_row(
    store: Store, tmp_path: Path
) -> None:
    report = store.delete("sess-a", tmp_path / "out")
    assert isinstance(report, DeleteReport), report
    out_id = notice_out_id(deleted_notice_id("sess-a", str(tmp_path / "out")))
    started = {"channel": "service", "conversation": service_session_id(), "mode": None}
    gone = {
        "session": "sess-a",
        "events": 3,
        "exported_to": str(tmp_path / "out"),
        "out_id": out_id,
    }
    assert service_events(store) == [
        (1, "session_started", started),
        (2, "session_deleted", gone),
    ]
    (row,) = store.connection.execute(
        "SELECT session_id, state, outbound FROM outbox WHERE out_id = ?", (out_id,)
    ).fetchall()
    assert row[:2] == (service_session_id(), "pending")
    notice = json.loads(row[2])
    assert (notice["kind"], notice["text"]) == (
        "notice",
        f"A session was deleted. Its export is in {tmp_path / 'out'}.",
    )


def test_a_second_delete_adds_to_the_service_s_session_without_starting_it_again(
    store: Store, tmp_path: Path
) -> None:
    assert isinstance(store.delete("sess-a", tmp_path / "a"), DeleteReport)
    assert isinstance(store.delete("sess-b", tmp_path / "b"), DeleteReport)
    kinds = [(seq, kind) for seq, kind, _ in service_events(store)]
    assert kinds == [
        (1, "session_started"),
        (2, "session_deleted"),
        (3, "session_deleted"),
    ]


def test_a_refused_delete_saves_nothing_in_the_service_s_session(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import lamplighter.adapters.sqlite.retention as retention

    real_export = retention.export_session

    async def export_then_write(
        connection: sqlite3.Connection,
        blobs: FileBlobStore,
        session_id: str,
        folder: Path,
        clock: FakeClock,
    ) -> ExportReport | Failure:
        report = await real_export(connection, blobs, session_id, folder, clock)
        assert await store.log.append("sess-a", [note("late")], 3) == 4
        return report

    monkeypatch.setattr(retention, "export_session", export_then_write)
    assert failure_of(store.delete("sess-a", tmp_path / "out")).kind == "conflict"
    assert service_events(store) == []
    assert count(store.connection, "SELECT count(*) FROM outbox") == 2


def test_a_notice_row_that_cannot_be_saved_leaves_the_session_whole(
    store: Store, tmp_path: Path
) -> None:
    # A row of another message under the notice's out id stops the delete
    # after its event is written, and the transaction takes the event back.
    taken = Outbound(
        out_id=notice_out_id(deleted_notice_id("sess-b", str(tmp_path / "out"))),
        session_id=service_session_id(),
        kind="notice",
        text="Another notice.",
    )
    assert run(store.outbox.enqueue(taken)) is None
    assert run(store.outbox.start_send(taken.out_id)) is None
    assert run(store.outbox.mark_sent(taken.out_id, RECEIPT)) is None
    assert failure_of(store.delete("sess-b", tmp_path / "out")).kind == "conflict"
    assert service_events(store) == []
    assert (
        count(
            store.connection, "SELECT count(*) FROM events WHERE session_id = 'sess-b'"
        )
        == 1
    )


def test_the_service_s_own_session_is_never_deleted(
    store: Store, tmp_path: Path
) -> None:
    assert isinstance(store.delete("sess-a", tmp_path / "a"), DeleteReport)
    refused = failure_of(store.delete(service_session_id(), tmp_path / "b"))
    assert refused.kind == "invalid_input"
    assert len(service_events(store)) == 2


def test_each_refusal_names_its_check(store: Store, tmp_path: Path) -> None:
    store.append("sess-r", mark("run_started"))
    begun = run(store.ledger.begin(action("sess-e"), None, None))
    assert isinstance(begun, Begun)
    store.append("sess-e", note("acted"))
    store.append("sess-d", note("waiting"))
    ledger = SqliteJobLedger(store.connection)
    row = dataclasses.replace(job_row(), session_id="sess-b")
    assert run(ledger.record_tick((row,), {}, ())) is None
    checks = {
        session_id: failure_of(store.delete(session_id, tmp_path / session_id)).detail
        for session_id in ("sess-r", "sess-e", "sess-d", "sess-b")
    }
    assert checks == {
        "sess-r": {"check": "open_run"},
        "sess-e": {"check": "effects"},
        "sess-d": {"check": "unsent"},
        "sess-b": {"check": "occurrences"},
    }


def for_session(native_id: str, session_id: str) -> Inbound:
    # A message of the terminal names its session as its conversation.
    made = inbound(native_id, "terminal")
    return dataclasses.replace(made, conversation=session_id)


def accept_for(store: Store, native_id: str, session_id: str) -> int:
    accepted = run(store.inbox.accept(for_session(native_id, session_id)))
    assert not isinstance(accepted, Failure), accepted
    return accepted.inbox_id


def test_a_message_waiting_for_the_session_stops_its_delete(
    store: Store, tmp_path: Path
) -> None:
    inbox_id = accept_for(store, "w1", "sess-b")
    refused = failure_of(store.delete("sess-b", tmp_path / "out"))
    assert (refused.kind, refused.detail) == ("conflict", {"check": "waiting_message"})
    assert not (tmp_path / "out").exists()
    assert run(store.inbox.mark_routed(inbox_id, "sess-b", 1)) is None
    assert isinstance(store.delete("sess-b", tmp_path / "out"), DeleteReport)


def test_a_message_waiting_in_a_chat_whose_session_it_is_stops_its_delete(
    store: Store, tmp_path: Path
) -> None:
    # Message "2" of the fixture waits in the phone's chat "chat-1".
    conversations = SqliteConversations(store.connection)
    assert run(conversations.set_current("telegram", "chat-1", "sess-b")) is None
    refused = failure_of(store.delete("sess-b", tmp_path / "out"))
    assert refused.detail == {"check": "waiting_message"}
    assert run(conversations.set_current("telegram", "chat-1", "sess-a")) is None
    assert isinstance(store.delete("sess-b", tmp_path / "out"), DeleteReport)


def take_back(store: Store, inbox_id: int) -> None:
    store.connection.execute(
        "UPDATE inbox SET taken_back = 1 WHERE inbox_id = ?", (inbox_id,)
    )


def test_a_message_taken_back_goes_with_its_session_into_the_export(
    store: Store, tmp_path: Path
) -> None:
    # It holds nothing open, but it holds the session's words, so it is
    # exported and deleted with the session.
    take_back(store, accept_for(store, "w1", "sess-b"))
    report = store.delete("sess-b", tmp_path / "out")
    assert isinstance(report, DeleteReport), report
    (row,) = lines(tmp_path / "out" / "inbox.jsonl")
    assert (row["native_id"], row["taken_back"]) == ("w1", 1)
    assert (
        count(store.connection, "SELECT count(*) FROM inbox WHERE native_id = 'w1'")
        == 0
    )


def test_a_message_taken_back_in_a_chat_goes_with_the_chat_s_session(
    store: Store, tmp_path: Path
) -> None:
    conversations = SqliteConversations(store.connection)
    assert run(conversations.set_current("telegram", "chat-1", "sess-b")) is None
    (waiting,) = store.connection.execute(
        "SELECT inbox_id FROM inbox WHERE native_id = '2'"
    ).fetchone()
    take_back(store, waiting)
    assert isinstance(store.delete("sess-b", tmp_path / "out"), DeleteReport)
    assert (
        count(store.connection, "SELECT count(*) FROM inbox WHERE native_id = '2'") == 0
    )


def test_a_message_in_another_channel_with_the_same_chat_does_not_stop_it(
    store: Store, tmp_path: Path
) -> None:
    # Message "2" waits in the phone's chat "chat-1". A chat of that name on
    # another channel is another chat.
    conversations = SqliteConversations(store.connection)
    assert run(conversations.set_current("terminal", "chat-1", "sess-b")) is None
    assert isinstance(store.delete("sess-b", tmp_path / "out"), DeleteReport)
    assert (
        count(store.connection, "SELECT count(*) FROM inbox WHERE native_id = '2'") == 1
    )


def test_a_session_id_used_again_after_a_delete_can_be_deleted_again(
    store: Store, tmp_path: Path
) -> None:
    assert isinstance(store.delete("sess-b", tmp_path / "first"), DeleteReport)
    store.append("sess-b", note("back again"))
    assert isinstance(store.delete("sess-b", tmp_path / "second"), DeleteReport)
    assert (
        count(
            store.connection,
            "SELECT count(*) FROM outbox WHERE session_id = '"
            + service_session_id()
            + "'",
        )
        == 2
    )


def test_a_message_that_arrives_after_the_export_stops_the_delete(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The phone's intake does not wait for the delete, so the transaction
    # checks the inbox again.
    import lamplighter.adapters.sqlite.retention as retention

    real_export = retention.export_session

    async def export_then_accept(
        connection: sqlite3.Connection,
        blobs: FileBlobStore,
        session_id: str,
        folder: Path,
        clock: FakeClock,
    ) -> ExportReport | Failure:
        report = await real_export(connection, blobs, session_id, folder, clock)
        accepted = await store.inbox.accept(for_session("w2", "sess-b"))
        assert not isinstance(accepted, Failure), accepted
        return report

    monkeypatch.setattr(retention, "export_session", export_then_accept)
    refused = failure_of(store.delete("sess-b", tmp_path / "out"))
    assert refused.detail == {"check": "waiting_message"}
    assert (
        count(
            store.connection, "SELECT count(*) FROM events WHERE session_id = 'sess-b'"
        )
        == 1
    )


def export_by_request(store: Store, folder: Path) -> ExportReport | Failure:
    return run(
        export_for_request(store.connection, store.blobs, "sess-a", folder, store.clock)
    )


def test_an_export_folder_is_named_from_the_session_and_the_request() -> None:
    named = export_folder_name("a" * 64, "0123456789abcdef")
    assert named == export_folder_name("a" * 64, "0123456789abcdef")
    assert named.startswith("aaaaaaaa-")
    assert len(named) == len("aaaaaaaa-") + 16


def test_two_requests_that_begin_alike_name_two_export_folders() -> None:
    assert export_folder_name("sess-a", "delete-chat-1") != export_folder_name(
        "sess-a", "delete-chat-2"
    )


def test_a_request_id_with_a_path_in_it_names_one_folder_in_place(
    tmp_path: Path,
) -> None:
    named = export_folder_name("sess-a", "../../..")
    assert (tmp_path / named).resolve().parent == tmp_path.resolve()


def test_an_export_asked_again_finds_the_first_whole_and_uses_it(
    store: Store, tmp_path: Path
) -> None:
    folder = tmp_path / export_folder_name("sess-a", "req-0001")
    first = export_by_request(store, folder)
    assert isinstance(first, ExportReport), first
    written = (folder / "manifest.json").stat().st_mtime_ns
    run(store.clock.sleep(60))
    again = export_by_request(store, folder)
    assert again == first
    assert (folder / "manifest.json").stat().st_mtime_ns == written


def test_an_export_cut_off_before_its_manifest_is_written_again(
    store: Store, tmp_path: Path
) -> None:
    folder = tmp_path / export_folder_name("sess-a", "req-0001")
    (folder / "blobs").mkdir(parents=True)
    (folder / "events.jsonl").write_text("half a line")
    report = export_by_request(store, folder)
    assert isinstance(report, ExportReport), report
    assert [e["seq"] for e in lines(folder / "events.jsonl")] == [1, 2, 3]
    assert json.loads((folder / "manifest.json").read_text())["events"] == 3


def test_an_export_folder_of_another_session_is_not_used(
    store: Store, tmp_path: Path
) -> None:
    folder = tmp_path / "shared"
    assert isinstance(store.export("sess-b", folder), ExportReport)
    refused = failure_of(export_by_request(store, folder))
    assert refused.kind == "invalid_input"
