"""The store opened to read only, beside the process that writes it."""

import sqlite3
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteEventLog, open_read_only
from lamplighter.adapters.sqlite.database import APPLICATION_ID, LAYOUT_VERSION
from lamplighter.ports import Failure, NewEvent
from tests.sqlite.helpers import AT, failure_of, opened, run


def _event(text: str) -> NewEvent:
    return NewEvent(type="note", v=1, payload={"text": text}, at=AT)


def test_it_reads_what_the_writer_has_saved_while_the_writer_is_open(
    tmp_path: Path,
) -> None:
    state = tmp_path / "state.db"
    writer = opened(state)
    log = SqliteEventLog(writer, {}, 100_000)
    assert run(log.append("sess-a", [_event("one")], 0)) == 1
    reader = open_read_only(state, 0.2)
    assert not isinstance(reader, Failure), reader
    try:
        assert run(log.append("sess-a", [_event("two")], 1)) == 2
        events = run(SqliteEventLog(reader, {}, 100_000).read("sess-a", 0))
        assert not isinstance(events, Failure)
        assert [event.payload["text"] for event in events] == ["one", "two"]
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            reader.execute("DELETE FROM events")
    finally:
        reader.close()
        writer.close()


def test_a_missing_file_is_refused_and_not_made(tmp_path: Path) -> None:
    state = tmp_path / "state.db"
    failure = failure_of(open_read_only(state, 0.2))
    assert failure.message == f"There is no store at {state}."
    assert not state.exists()


def test_an_empty_file_is_refused_and_left_empty(tmp_path: Path) -> None:
    state = tmp_path / "state.db"
    state.write_bytes(b"")
    failure = failure_of(open_read_only(state, 0.2))
    assert failure.message == "The store is empty: nothing has run in it yet."
    assert state.read_bytes() == b""


def test_a_file_of_another_program_is_refused(tmp_path: Path) -> None:
    state = tmp_path / "state.db"
    other = sqlite3.connect(state)
    other.execute("CREATE TABLE made_up (x)")
    other.commit()
    other.close()
    assert failure_of(open_read_only(state, 0.2)).kind == "fatal"


@pytest.mark.parametrize(
    ("version", "words"),
    [
        (LAYOUT_VERSION - 1, "older than this code's"),
        (LAYOUT_VERSION + 1, "written by newer code"),
    ],
)
def test_a_store_at_another_layout_is_refused_and_left_as_it_was(
    tmp_path: Path, version: int, words: str
) -> None:
    state = tmp_path / "state.db"
    opened(state).close()
    claim = sqlite3.connect(state)
    claim.execute(f"PRAGMA user_version = {version}")
    claim.close()
    failure = failure_of(open_read_only(state, 0.2))
    assert failure.kind == "needs_user"
    assert words in failure.message
    check = sqlite3.connect(state)
    assert check.execute("PRAGMA user_version").fetchone() == (version,)
    assert check.execute("PRAGMA application_id").fetchone() == (APPLICATION_ID,)
    check.close()
