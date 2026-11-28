"""The SQLite run ledger's own promises: its rows survive a reopen, and a tick
that fails part way leaves nothing."""

import asyncio
import sqlite3
from pathlib import Path

from lamplighter.adapters.sqlite import SqliteJobLedger
from lamplighter.ports import Failure
from tests.contract.test_job_ledger import AT, row, skipped
from tests.sqlite.helpers import opened


def test_rows_and_horizons_are_there_after_the_file_is_opened_again(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.db"
    first = opened(path)
    claimed = row()
    assert (
        asyncio.run(SqliteJobLedger(first).record_tick([claimed], {"a": AT}, ()))
        is None
    )
    first.close()
    again = SqliteJobLedger(opened(path))
    assert asyncio.run(again.unsettled()) == (claimed,)
    assert asyncio.run(again.horizons()) == {"a": AT}


def test_a_tick_cut_off_inside_its_transaction_leaves_nothing(tmp_path: Path) -> None:
    # The drive fails after the first row is written, as a kill would leave
    # it: the transaction never commits.
    connection = opened(tmp_path / "state.db")
    ledger = SqliteJobLedger(connection)
    calls = 0

    def cut_off() -> int:
        nonlocal calls
        calls += 1
        # Once only, so the rollback that follows is not cut off too.
        return 1 if calls == 40 else 0

    connection.set_progress_handler(cut_off, 1)
    rows = [skipped(f"a@2026-11-{day:02d}T06:00:00Z") for day in range(1, 29)]
    try:
        found = asyncio.run(ledger.record_tick(rows, {"a": AT}, ()))
    except sqlite3.OperationalError:
        found = None
    connection.set_progress_handler(None, 1)
    assert found is None or isinstance(found, Failure)
    assert calls >= 40
    assert asyncio.run(ledger.rows("", 100)) == ()
    assert asyncio.run(ledger.horizons()) == {}
    assert not connection.in_transaction


def test_a_tick_that_fails_at_its_horizons_leaves_its_rows_unwritten_too(
    tmp_path: Path,
) -> None:
    connection = opened(tmp_path / "state.db")
    ledger = SqliteJobLedger(connection)
    connection.execute(
        "CREATE TEMP TRIGGER no_horizon BEFORE INSERT ON main.horizons"
        " BEGIN SELECT RAISE(ABORT, 'the drive failed'); END"
    )
    try:
        found = asyncio.run(ledger.record_tick([row()], {"a": AT}, ()))
    except sqlite3.IntegrityError:
        found = None
    assert found is None or isinstance(found, Failure)
    connection.execute("DROP TRIGGER no_horizon")
    assert asyncio.run(ledger.rows("", 100)) == ()
