"""The reader of a whole store gives the checker every row, a deleted session's too."""

from pathlib import Path

from lamplighter.adapters.sqlite import SqliteEffectLedger, SqliteEventLog
from lamplighter.core import UPCASTERS, deleted_event, service_session_started
from lamplighter.ports import Failure, service_session_id
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, opened, run
from tests.store_reading import read_saved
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
    told = (service_session_started(AT), deleted_event(GONE, 3, "/exports/a", AT))
    assert not isinstance(run(log.append(service_session_id(), told, 0)), Failure)
    connection.close()

    saved = read_saved(tmp_path)

    assert GONE not in saved.events
    assert [effect.action.session_id for effect in saved.effects] == [GONE]
