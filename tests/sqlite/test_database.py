import asyncio
import os
import sqlite3
import stat
import threading
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.sqlite import (
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteFolderStore,
    SqliteJobLedger,
    SqliteOutbox,
    database,
    open_database,
)
from lamplighter.adapters.sqlite.database import APPLICATION_ID, LAYOUT, LAYOUT_VERSION
from lamplighter.ports import (
    Begun,
    DeliveryReceipt,
    Effect,
    Failure,
    OccurrenceRow,
    Outbound,
    OutboxRow,
    job_session_id,
    out_id_for,
    saved_json,
)
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, failure_of, opened
from tests.store_samples import DONE, action


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_a_new_store_is_made_with_its_layout_and_settings(tmp_path: Path) -> None:
    connection = opened(tmp_path / "store" / "state.db")
    tables = {
        name
        for (name,) in connection.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table'"
        )
    }
    assert {"events", "effects", "inbox", "outbox", "occurrences", "horizons"} <= tables
    assert connection.execute("PRAGMA application_id").fetchone() == (APPLICATION_ID,)
    assert connection.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    assert connection.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert connection.execute("PRAGMA synchronous").fetchone() == (2,)
    assert connection.execute("PRAGMA fullfsync").fetchone() == (1,)
    assert connection.execute("PRAGMA secure_delete").fetchone() == (1,)
    assert connection.autocommit is True


def test_the_store_and_its_side_files_can_be_read_only_by_their_owner(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "store"
    connection = opened(folder / "state.db")
    connection.execute("BEGIN IMMEDIATE")
    connection.execute(
        "INSERT INTO inbox (channel, native_id, inbound) VALUES ('a', 'b', '{}')"
    )
    connection.execute("COMMIT")
    assert mode(folder) == 0o700
    for name in ("state.db", "state.db-wal", "state.db-shm"):
        assert mode(folder / name) == 0o600, name


def test_a_second_open_finds_the_store_and_sets_the_connection_settings_again(
    tmp_path: Path,
) -> None:
    opened(tmp_path / "state.db").close()
    again = opened(tmp_path / "state.db")
    assert again.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert again.execute("PRAGMA fullfsync").fetchone() == (1,)
    assert again.execute("PRAGMA synchronous").fetchone() == (2,)
    assert again.execute("PRAGMA secure_delete").fetchone() == (1,)


def test_a_store_written_by_newer_code_is_refused(tmp_path: Path) -> None:
    connection = opened(tmp_path / "state.db")
    connection.execute(f"PRAGMA user_version = {LAYOUT_VERSION + 1}")
    connection.close()
    failure = failure_of(open_database(tmp_path / "state.db", 0.2))
    assert failure.kind == "needs_user"
    assert "newer" in failure.message


def test_an_sqlite_older_than_the_floor_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 51, 2))
    failure = failure_of(open_database(tmp_path / "state.db", 0.2))
    assert failure.kind == "needs_user"
    assert not (tmp_path / "state.db").exists()


def test_a_file_that_is_not_sqlite_is_refused_and_left_untouched(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    path.write_bytes(b"a made-up note that is not a database\n" * 200)
    before = path.read_bytes()
    failure = failure_of(open_database(path, 0.2))
    assert failure.kind == "fatal"
    assert path.read_bytes() == before


def test_another_programs_database_is_refused_and_left_untouched(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    other = sqlite3.connect(path)
    other.execute("CREATE TABLE recipes (name TEXT)")
    other.commit()
    other.close()
    before = path.read_bytes()
    failure = failure_of(open_database(path, 0.2))
    assert failure.kind == "fatal"
    assert "not a Lamplighter store" in failure.message
    assert path.read_bytes() == before
    assert not (tmp_path / "state.db-wal").exists()


def test_two_opens_of_one_new_file_at_once_both_succeed_and_make_one_layout(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    start = threading.Barrier(2)
    results: list[object] = []

    def open_it() -> None:
        start.wait()
        # An error raised in a thread would otherwise only be a warning.
        try:
            connection = open_database(path, 5)
        except BaseException as error:
            results.append(error)
            return
        results.append(connection)
        if isinstance(connection, sqlite3.Connection):
            connection.close()

    threads = [threading.Thread(target=open_it) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(results) == 2
    assert all(isinstance(result, sqlite3.Connection) for result in results), results
    check = opened(path)
    (events_tables,) = check.execute(
        "SELECT count(*) FROM sqlite_schema WHERE name = 'events'"
    ).fetchone()
    assert events_tables == 1


def test_a_store_in_a_folder_that_cannot_be_made_is_fatal(tmp_path: Path) -> None:
    blocker = tmp_path / "a-file"
    blocker.write_text("not a folder")
    failure = failure_of(open_database(blocker / "state.db", 0.2))
    assert failure.kind == "fatal"


def test_an_open_clears_the_write_ahead_log(tmp_path: Path) -> None:
    path = tmp_path / "state.db"
    first = opened(path)
    first.execute("BEGIN IMMEDIATE")
    first.execute(
        "INSERT INTO inbox (channel, native_id, inbound) VALUES ('a', 'b', '{}')"
    )
    first.execute("COMMIT")
    assert os.path.getsize(tmp_path / "state.db-wal") > 0
    # A second connection's open folds the log back into the file and empties it.
    opened(path)
    assert os.path.getsize(tmp_path / "state.db-wal") == 0


def test_opening_a_store_while_another_process_writes_takes_no_write_lock(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    holder = opened(path)
    holder.execute("BEGIN IMMEDIATE")
    try:
        second = open_database(path, 0.05)
        assert isinstance(second, sqlite3.Connection), second
        second.close()
    finally:
        holder.execute("ROLLBACK")


def test_a_setting_that_does_not_read_back_is_fatal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No real build refuses these values, so the test asks for a read back
    # that cannot happen.
    monkeypatch.setattr(database, "_SETTINGS", (("secure_delete", "ON", 2),))
    failure = failure_of(open_database(tmp_path / "state.db", 0.2))
    assert failure.kind == "fatal"
    assert "secure_delete" in failure.message


class _NoWal:
    """A connection whose switch to WAL answers with another mode."""

    def __init__(self, inner: sqlite3.Connection) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def execute(self, sql: str, parameters: Any = ()) -> sqlite3.Cursor:
        if sql == "PRAGMA journal_mode = WAL":
            return self._inner.execute("SELECT 'delete'")
        return self._inner.execute(sql, parameters)


def test_a_file_that_will_not_switch_to_wal_is_fatal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_connect = sqlite3.connect

    def connect(*args: Any, **kwargs: Any) -> Any:
        return _NoWal(real_connect(*args, **kwargs))

    monkeypatch.setattr(sqlite3, "connect", connect)
    failure = failure_of(open_database(tmp_path / "state.db", 0.2))
    assert failure.kind == "fatal"
    assert "journal_mode" in failure.message


def test_the_switch_to_wal_waits_while_another_open_holds_the_new_file(
    tmp_path: Path,
) -> None:
    # Two first opens at once: the other one holds a lock on the new file,
    # and SQLite answers "busy" to the switch at once, without the wait it
    # gives a write, so the switch must be tried again.
    path = tmp_path / "state.db"
    path.touch(mode=0o600)
    other = sqlite3.connect(path, autocommit=True, check_same_thread=False)
    other.execute("BEGIN IMMEDIATE")
    release = threading.Timer(0.2, lambda: other.execute("ROLLBACK"))
    release.start()
    try:
        connection = open_database(path, 5)
        assert isinstance(connection, sqlite3.Connection), connection
        connection.close()
    finally:
        release.join()
        other.close()


def version_1_store(path: Path) -> None:
    """Make a store as the code of layout version 1 made it: no outbox."""
    connection = sqlite3.connect(path)
    for statement in LAYOUT:
        connection.execute(statement)
    connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
    connection.execute("PRAGMA user_version = 1")
    connection.commit()
    connection.close()


def outbox_tables(connection: sqlite3.Connection) -> int:
    (count,) = connection.execute(
        "SELECT count(*) FROM sqlite_schema WHERE name IN ('outbox', 'outbox_due')"
    ).fetchone()
    return count


def test_a_version_1_store_gains_the_outbox_and_every_later_step(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    version_1_store(path)
    connection = opened(path)
    assert connection.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    assert outbox_tables(connection) == 2
    assert connection.execute("SELECT count(*) FROM outbox").fetchone() == (0,)
    connection.close()
    again = opened(path)
    assert again.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    assert outbox_tables(again) == 2


def test_two_opens_of_one_version_1_file_at_once_both_end_at_the_newest(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    version_1_store(path)
    start = threading.Barrier(2)
    results: list[object] = []

    def open_it() -> None:
        start.wait()
        try:
            connection = open_database(path, 5)
        except BaseException as error:
            results.append(error)
            return
        results.append(connection)
        if isinstance(connection, sqlite3.Connection):
            connection.close()

    threads = [threading.Thread(target=open_it) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert all(isinstance(result, sqlite3.Connection) for result in results), results
    check = opened(path)
    assert check.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    assert outbox_tables(check) == 2


def test_the_step_from_version_1_reads_the_version_again_under_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # This open read version 1, and then another process made the step
    # before this one took the write lock. Read again, the version is 2.
    path = tmp_path / "state.db"
    opened(path).close()
    real_identity = database._identity  # pyright: ignore[reportPrivateUsage]

    def as_seen_before(connection: sqlite3.Connection) -> tuple[int, int, int]:
        application_id, _, tables = real_identity(connection)
        return application_id, 1, tables

    monkeypatch.setattr(database, "_identity", as_seen_before)
    connection = opened(path)
    assert connection.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    assert outbox_tables(connection) == 2


def test_a_version_2_store_gains_the_run_ledger_and_keeps_its_rows(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    version_1_store(path)
    connection = sqlite3.connect(path)
    for statement in database.OUTBOX_LAYOUT:
        connection.execute(statement)
    connection.execute(
        "INSERT INTO inbox (channel, native_id, inbound) VALUES ('a', 'b', '{}')"
    )
    connection.execute("PRAGMA user_version = 2")
    connection.commit()
    connection.close()
    moved = opened(path)
    assert moved.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    assert moved.execute("SELECT count(*) FROM inbox").fetchone() == (1,)
    assert moved.execute("SELECT count(*) FROM occurrences").fetchone() == (0,)
    assert moved.execute("SELECT count(*) FROM horizons").fetchone() == (0,)


def test_a_version_3_store_gains_the_lookups_and_its_old_rows_still_read(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    version_1_store(path)
    connection = sqlite3.connect(path)
    for statement in (*database.OUTBOX_LAYOUT, *database.JOBS_LAYOUT):
        connection.execute(statement)
    old = Outbound(
        out_id=out_id_for("sess-a", 3), session_id="sess-a", kind="reply", text="Hi."
    )
    connection.execute(
        "INSERT INTO outbox (out_id, session_id, v, state, outbound, receipt,"
        " enqueued_at, sent_at) VALUES (?, 'sess-a', 1, 'sent', ?, ?, ?, ?)",
        (
            old.out_id,
            saved_json(old),
            '{"at":"2026-11-26T07:35:13.000Z"}',
            "2026-11-26T07:35:12.000Z",
            "2026-11-26T07:35:13.000Z",
        ),
    )
    connection.execute("PRAGMA user_version = 3")
    connection.commit()
    connection.close()
    moved = opened(path)
    assert moved.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    assert moved.execute("SELECT count(*) FROM sent_native_ids").fetchone() == (0,)
    outbox = SqliteOutbox(moved, FakeClock(), 10_000)
    assert asyncio.run(outbox.rows_of("sess-a")) == (
        OutboxRow(
            old.out_id,
            "sess-a",
            "sent",
            None,
            "2026-11-26T07:35:12.000Z",
            "2026-11-26T07:35:13.000Z",
        ),
    )
    receipt = DeliveryReceipt(at="2026-11-26T07:35:13.000Z")
    assert asyncio.run(outbox.mark_sent(old.out_id, receipt)) is None
    assert asyncio.run(outbox.session_of_approval("appr-1")) is None


def test_a_version_4_store_gains_the_undone_columns_and_its_rows_still_read(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    version_1_store(path)
    connection = sqlite3.connect(path)
    steps = (*database.OUTBOX_LAYOUT, *database.JOBS_LAYOUT, *database.LOOKUPS_LAYOUT)
    for statement in steps:
        connection.execute(statement)
    connection.execute(
        "INSERT INTO effects (effect_key, v, session_id, state, action, begun_at,"
        " finished_at, result) VALUES (?, 1, 'sess-a', 'done', ?, ?, ?, ?)",
        (
            action().effect_key,
            saved_json(action()),
            "2026-11-26T07:35:12.000Z",
            "2026-11-26T07:35:13.000Z",
            saved_json(DONE),
        ),
    )
    connection.execute("PRAGMA user_version = 4")
    connection.commit()
    connection.close()
    moved = opened(path)
    assert moved.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    ledger = SqliteEffectLedger(moved, FakeClock(), 10_000)
    (old,) = cast(tuple[Effect, ...], asyncio.run(ledger.effects_of("sess-a")))
    assert (old.state, old.undone_by, old.undone_at) == ("done", None, None)
    by = asyncio.run(ledger.begin(action(call_index=1), None, None))
    assert isinstance(by, Begun)
    assert asyncio.run(ledger.mark_undone(old.effect_id, by.effect.effect_id)) is None


def test_a_version_5_store_gains_the_check_hashes_and_its_rows_still_read(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    version_1_store(path)
    connection = sqlite3.connect(path)
    steps = (
        *database.OUTBOX_LAYOUT,
        *database.JOBS_LAYOUT,
        *database.LOOKUPS_LAYOUT,
        *database.UNDONE_LAYOUT,
    )
    for statement in steps:
        connection.execute(statement)
    connection.execute(
        "INSERT INTO occurrences (key, job_id, due_at, state, reason, mode,"
        " session_id, deliver_to, jobs_hash, job_hash, job_json, claimed_at,"
        " ended_at, v) VALUES (?, 'notes', ?, 'running', NULL, 'on_time', ?,"
        " 'telegram', ?, ?, '{}', ?, NULL, 1)",
        (
            "notes@2026-11-26T07:30:00Z",
            "2026-11-26T07:30:00.000Z",
            job_session_id("notes@2026-11-26T07:30:00Z"),
            "a" * 64,
            "b" * 64,
            "2026-11-26T07:30:01.000Z",
        ),
    )
    connection.execute("PRAGMA user_version = 5")
    connection.commit()
    connection.close()
    moved = opened(path)
    assert moved.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    (old,) = cast(
        tuple[OccurrenceRow, ...], asyncio.run(SqliteJobLedger(moved).unsettled())
    )
    assert (old.v, old.check_hash, old.wake_hash) == (1, None, None)


LINK_TABLES = {"act_requests", "operations", "folders", "job_skips"}


def table_names(connection: sqlite3.Connection) -> set[str]:
    return {
        name
        for (name,) in connection.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table'"
        )
    }


def columns_of(connection: sqlite3.Connection, table: str) -> dict[str, int]:
    """Give each column's name and its place in the primary key, 0 if none."""
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    return {row[1]: row[5] for row in rows}


def test_a_new_store_has_the_owner_link_s_tables(tmp_path: Path) -> None:
    connection = opened(tmp_path / "state.db")
    assert table_names(connection) >= LINK_TABLES
    assert "taken_back" in columns_of(connection, "inbox")
    # A delete of a session finds its acts and operations by these.
    assert columns_of(connection, "act_requests")["session_id"] == 0
    assert columns_of(connection, "operations")["session_id"] == 0
    indexes = {
        name
        for (name,) in connection.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'index'"
        )
    }
    assert {"act_requests_session", "operations_session"} <= indexes
    assert columns_of(connection, "act_requests")["request_id"] == 1
    skips = columns_of(connection, "job_skips")
    assert (skips["job_id"], skips["due_at"]) == (1, 2)


def test_a_version_6_store_gains_the_link_s_tables_and_its_inbox_rows_stay(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    version_1_store(path)
    connection = sqlite3.connect(path)
    steps = (
        *database.OUTBOX_LAYOUT,
        *database.JOBS_LAYOUT,
        *database.LOOKUPS_LAYOUT,
        *database.UNDONE_LAYOUT,
        *database.CHECKED_JOBS_LAYOUT,
    )
    for statement in steps:
        connection.execute(statement)
    connection.execute(
        "INSERT INTO inbox (channel, native_id, inbound) VALUES ('mac', 'm1', '{}')"
    )
    connection.execute("PRAGMA user_version = 6")
    connection.commit()
    connection.close()
    moved = opened(path)
    assert moved.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    assert table_names(moved) >= LINK_TABLES
    assert moved.execute("SELECT native_id, taken_back FROM inbox").fetchall() == [
        ("m1", 0)
    ]


def test_a_version_7_store_gains_the_run_lookup_and_it_finds_a_saved_run(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    version_1_store(path)
    connection = sqlite3.connect(path)
    steps = (
        *database.OUTBOX_LAYOUT,
        *database.JOBS_LAYOUT,
        *database.LOOKUPS_LAYOUT,
        *database.UNDONE_LAYOUT,
        *database.CHECKED_JOBS_LAYOUT,
        *database.LINK_LAYOUT,
    )
    for statement in steps:
        connection.execute(statement)
    connection.execute(
        "INSERT INTO events (session_id, seq, type, v, event_id, run_id, at, payload)"
        " VALUES ('sess-a', 1, 'run_started', 1, 'e1', 'run-1', ?, '{}')",
        ("2026-12-01T09:00:00.000Z",),
    )
    connection.execute("PRAGMA user_version = 7")
    connection.commit()
    connection.close()
    moved = opened(path)
    assert moved.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    log = SqliteEventLog(moved, {}, 100_000)
    assert asyncio.run(log.session_of_run("run-1")) == "sess-a"
    # The lookup reads the index, not every event of the store.
    plan = moved.execute(
        "EXPLAIN QUERY PLAN SELECT session_id FROM events"
        " WHERE type = 'run_started' AND run_id = ?",
        ("run-1",),
    ).fetchall()
    assert any("USING INDEX events_run" in row[-1] for row in plan), plan


def with_the_old_name(connection: sqlite3.Connection) -> None:
    """Call what is kept on this Mac `private` again, as every layout before 25 did."""
    for table in ("artifacts", "deleted_things"):
        connection.execute(f"ALTER TABLE {table} RENAME COLUMN kept_here TO private")


def test_a_version_17_store_gains_the_indexes_a_search_reads(tmp_path: Path) -> None:
    path = tmp_path / "state.db"
    connection = opened(path)
    for index in ("events_named", "events_privacy", "events_sent_out"):
        connection.execute(f"DROP INDEX {index}")
    for table in (
        "findings",
        "files_kept_here",
        "commands_kept_here",
        "artifact_sends",
        "artifact_look_ups",
    ):
        connection.execute(f"DROP TABLE {table}")
    connection.execute("ALTER TABLE artifact_comments DROP COLUMN written_in_chat")
    with_the_old_name(connection)
    connection.execute("PRAGMA user_version = 17")
    connection.commit()
    connection.close()
    moved = opened(path)
    assert moved.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    # A search reads these few events by their index, not every event saved.
    for index, asked in (
        (
            "events_named",
            "SELECT payload FROM events WHERE type = 'session_named' ORDER BY pos DESC",
        ),
        (
            "events_privacy",
            "SELECT payload, max(pos) FROM events"
            " WHERE type = 'privacy_changed' GROUP BY session_id",
        ),
        (
            "events_sent_out",
            "SELECT payload, max(pos) FROM events"
            " WHERE type = 'chat_sent_out' GROUP BY session_id",
        ),
    ):
        plan = moved.execute(f"EXPLAIN QUERY PLAN {asked}").fetchall()
        assert any(f"USING INDEX {index}" in row[-1] for row in plan), (index, plan)


def test_a_version_20_store_s_comments_were_written_in_the_chat(tmp_path: Path) -> None:
    path = tmp_path / "state.db"
    connection = opened(path)
    connection.execute("DROP TABLE findings")
    connection.execute("DROP TABLE artifact_look_ups")
    connection.execute("ALTER TABLE artifact_comments DROP COLUMN written_in_chat")
    # Every later step is taken again too.
    connection.execute("ALTER TABLE artifact_sends DROP COLUMN tab")
    connection.execute(
        "INSERT INTO artifact_comments (comment_id, artifact_id, at_version)"
        " VALUES ('c-000000000001', 'a-000000000001', 1)"
    )
    with_the_old_name(connection)
    connection.execute("PRAGMA user_version = 20")
    connection.commit()
    connection.close()
    saved = opened(path).execute("SELECT written_in_chat FROM artifact_comments")
    assert saved.fetchall() == [(1,)]


def test_a_version_22_store_gains_the_look_ups_of_sheets(tmp_path: Path) -> None:
    path = tmp_path / "state.db"
    connection = opened(path)
    connection.execute("DROP TABLE artifact_look_ups")
    connection.execute("DROP TABLE findings")
    with_the_old_name(connection)
    connection.execute("PRAGMA user_version = 22")
    connection.commit()
    connection.close()
    moved = opened(path)
    assert moved.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    assert moved.execute("SELECT * FROM artifact_look_ups").fetchall() == []


def test_a_version_23_store_gains_what_checks_found(tmp_path: Path) -> None:
    path = tmp_path / "state.db"
    connection = opened(path)
    connection.execute("DROP TABLE findings")
    with_the_old_name(connection)
    connection.execute("PRAGMA user_version = 23")
    connection.commit()
    connection.close()
    moved = opened(path)
    assert moved.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    assert moved.execute("SELECT * FROM findings").fetchall() == []


def test_a_version_8_store_s_ledger_rows_are_not_kept_on_this_mac(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    version_1_store(path)
    connection = sqlite3.connect(path)
    steps = (
        *database.OUTBOX_LAYOUT,
        *database.JOBS_LAYOUT,
        *database.LOOKUPS_LAYOUT,
        *database.UNDONE_LAYOUT,
        *database.CHECKED_JOBS_LAYOUT,
        *database.LINK_LAYOUT,
        *database.RUN_LOOKUP_LAYOUT,
    )
    for statement in steps:
        connection.execute(statement)
    connection.execute(
        "INSERT INTO occurrences (key, job_id, due_at, state, reason, mode,"
        " session_id, deliver_to, jobs_hash, job_hash, job_json, claimed_at,"
        " ended_at, v) VALUES ('notes@2026-12-01T09:00:00Z#by_hand', 'notes',"
        " '2026-12-01T09:00:00.000Z', 'running', NULL, 'by_hand', 'sess-j',"
        " 'phone', ?, ?, '{}', '2026-12-01T09:00:00.000Z', NULL, 2)",
        ("a" * 64, "b" * 64),
    )
    connection.execute("PRAGMA user_version = 8")
    connection.commit()
    connection.close()
    moved = opened(path)
    assert moved.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    rows = asyncio.run(SqliteJobLedger(moved).unsettled())
    assert not isinstance(rows, Failure), rows
    assert [row.on_this_mac for row in rows] == [False]


_STEPS_TO_10 = (
    database.OUTBOX_LAYOUT,
    database.JOBS_LAYOUT,
    database.LOOKUPS_LAYOUT,
    database.UNDONE_LAYOUT,
    database.CHECKED_JOBS_LAYOUT,
    database.LINK_LAYOUT,
    database.RUN_LOOKUP_LAYOUT,
    database.BY_HAND_PLACE_LAYOUT,
    database.PUT_OFF_LAYOUT,
)


def test_a_version_10_store_gains_the_links_of_the_folders_chats_are_in(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    version_1_store(path)
    old = sqlite3.connect(path)
    for step in _STEPS_TO_10:
        for statement in step:
            old.execute(statement)
    named = [
        ("side-a", {"session": "sess-a", "folder": "fold-1"}),
        ("side-a", {"session": "sess-a", "folder": "fold-2"}),
        ("side-a", {"session": "sess-a", "name": "Trips"}),
        ("side-b", {"session": "sess-b", "folder": "fold-1"}),
        ("side-b", {"session": "sess-b", "folder": None}),
        ("side-c", {"session": "sess-c", "folder": "fold-1"}),
        # A damaged row names no chat, and must not keep the store shut.
        ("side-d", {"folder": "fold-1"}),
    ]
    for place, (stream, payload) in enumerate(named, start=1):
        old.execute(
            "INSERT INTO events (session_id, seq, type, v, event_id, at, payload)"
            " VALUES (?, ?, 'session_named', 1, ?, ?, ?)",
            (stream, place, f"e-{place}", AT, saved_json(payload)),
        )
    old.execute("PRAGMA user_version = 10")
    old.commit()
    old.close()
    moved = opened(path)
    assert asyncio.run(SqliteFolderStore(moved).filed()) == {
        "sess-a": "fold-2",
        "sess-c": "fold-1",
    }


def test_a_version_13_store_gains_the_saved_jobs_and_keeps_its_ledger_rows(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    version_1_store(path)
    old = sqlite3.connect(path)
    for step in (
        *_STEPS_TO_10,
        database.LINKS_LAYOUT,
        database.CHANGES_LAYOUT,
        database.ARTIFACTS_LAYOUT,
    ):
        for statement in step:
            old.execute(statement)
    old.execute(
        "INSERT INTO occurrences (key, job_id, due_at, state, reason, mode,"
        " session_id, deliver_to, jobs_hash, job_hash, job_json, claimed_at,"
        " ended_at, v) VALUES ('notes@2026-12-01T09:00:00Z', 'notes',"
        " '2026-12-01T09:00:00.000Z', 'running', NULL, 'scheduled', 'sess-j',"
        " 'phone', ?, ?, '{}', '2026-12-01T09:00:00.000Z', NULL, 2)",
        ("a" * 64, "b" * 64),
    )
    old.execute("PRAGMA user_version = 13")
    old.commit()
    old.close()
    moved = opened(path)
    assert moved.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION,)
    rows = asyncio.run(SqliteJobLedger(moved).unsettled())
    assert not isinstance(rows, Failure), rows
    assert [(row.job_id, row.job_hash) for row in rows] == [("notes", "b" * 64)]
    assert moved.execute("SELECT count(*) FROM jobs").fetchone() == (0,)
    # It has no mark of any mail yet, and its runs were started by none.
    assert asyncio.run(SqliteJobLedger(moved).mail_marks()) == {}
    assert [row.mail for row in rows] == [()]
    # A new row gives no hash of a jobs file, so a column for it must be gone.
    columns = moved.execute("PRAGMA table_info(occurrences)").fetchall()
    assert "jobs_hash" not in [column[1] for column in columns]
