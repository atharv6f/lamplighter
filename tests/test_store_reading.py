"""The reader of a whole store gives the checker every row, a deleted session's too."""

from pathlib import Path

from lamplighter.adapters.sqlite import (
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteJobLedger,
)
from lamplighter.core import UPCASTERS, SavedSession, sessions_deleted
from lamplighter.ports import Failure, NewEvent, service_session_id
from tests.contract.test_job_ledger import row
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, note, opened, run
from tests.store_reading import read_occurrence, read_questions, read_saved
from tests.store_samples import action

GONE = "sess-gone"


def test_an_effect_of_a_deleted_session_is_read_though_its_log_is_gone(
    tmp_path: Path,
) -> None:
    # A delete that removed the session's events but left its effect: the
    # checker must see the effect, since it can hold the session's words.
    connection = opened(tmp_path / "state.db")
    ledger = SqliteEffectLedger(connection, FakeClock(), 1 << 20)
    assert not isinstance(run(ledger.begin(action(GONE), None, None)), Failure)
    log = SqliteEventLog(connection, UPCASTERS, 1 << 20)
    gone = sessions_deleted([SavedSession(GONE, ())], AT)
    told = (gone.started, *gone.events)
    assert not isinstance(run(log.append(service_session_id(), told, 0)), Failure)
    connection.close()

    saved = read_saved(tmp_path)

    assert GONE not in saved.events
    assert [effect.action.session_id for effect in saved.effects] == [GONE]


def test_the_questions_are_read_as_the_whole_store_gives_them(tmp_path: Path) -> None:
    connection = opened(tmp_path / "state.db")
    log = SqliteEventLog(connection, UPCASTERS, 1 << 20)
    # The second was saved before a question said who sees its call, so it
    # is raised to today's form as the log raises it.
    asked = [
        NewEvent("approval_asked", v, {"approval_id": f"a-{v}"}, AT) for v in (3, 2)
    ]
    for session, question in zip(("sess-b", "sess-a"), asked, strict=True):
        assert not isinstance(run(log.append(session, (note(), question), 0)), Failure)
    connection.close()

    questions = read_questions(tmp_path)

    assert [q.payload["approval_id"] for q in questions] == ["a-3", "a-2"]
    events = read_saved(tmp_path).events
    assert questions == (events["sess-b"][1], events["sess-a"][1])


def test_an_occurrence_is_read_by_its_session(tmp_path: Path) -> None:
    connection = opened(tmp_path / "state.db")
    rows = [row(), row("evening-notes@2026-11-30T18:30:00Z")]
    ticked = run(SqliteJobLedger(connection).record_tick(rows, {}, ()))
    assert not isinstance(ticked, Failure)
    connection.close()
    assert read_occurrence(tmp_path, str(rows[1].session_id)) == rows[1]
    assert read_occurrence(tmp_path, "sess-none") is None
