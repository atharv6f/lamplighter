"""The `jobs list` command, alone and through the entry point."""

import asyncio
import dataclasses
import io
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.adapters.sqlite import SqliteJobLedger, SqliteJobStore
from lamplighter.app.jobs_commands import jobs_list
from lamplighter.app.main import main
from lamplighter.ports import Failure
from scripts.made_up_jobs import write_jobs
from tests.mail_start_kit import mail_job
from tests.sqlite.helpers import opened
from tests.test_job_runs import row_of
from tests.test_store_commands import settings_for

# A made-up Thursday, 21:45 in Chatham, after its 20:15 job.
NOW = datetime(2026, 11, 26, 8, 0, tzinfo=UTC)
JOBS = (
    'zone = "Pacific/Chatham"\n'
    '[[jobs]]\nid = "morning-notes"\ntimes = ["20:15"]\nbrief = "Read my notes."\n'
    '[[jobs]]\nid = "diary"\nonce = "2026-11-30 09:00"\nbrief = "Read my diary."\n'
    'kept_here = true\nchannel = "terminal"\n'
    '[[jobs]]\nid = "gone"\nonce = "2026-01-01 09:00"\nbrief = "Too late."\n'
    '[[jobs]]\nid = "paused"\nevery_minutes = 60\nbrief = "Hi."\nenabled = false\n'
)


def listed(
    folder: Path, ledger: InMemoryJobLedger | None = None
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    made = ledger or InMemoryJobLedger()
    saved = SqliteJobStore(opened(folder / "state.db"))
    code = asyncio.run(jobs_list(saved, made, NOW, out, err))
    return code, out.getvalue(), err.getvalue()


def test_list_shows_each_job_s_next_time_and_the_ledger_s_rows(tmp_path: Path) -> None:
    write_jobs(tmp_path, JOBS)
    ledger = InMemoryJobLedger()
    earlier = dataclasses.replace(
        row_of(),
        key="morning-notes@2026-11-25T07:30:00Z",
        due_at="2026-11-25T07:30:00.000Z",
        session_id="sess-b",
    )
    assert asyncio.run(ledger.record_tick((row_of(), earlier), {}, ())) is None
    at = "2026-11-25T07:31:00.000Z"
    assert asyncio.run(ledger.move(earlier.key, "failed", "model_error", at)) is None
    assert listed(tmp_path, ledger) == (
        0,
        "Jobs, each in its own time zone:\n"
        "  morning-notes (Pacific/Chatham): next 2026-11-27 20:15 Fri\n"
        "  diary (Pacific/Chatham, kept on this Mac): next 2026-11-30 09:00 Mon\n"
        "  gone (Pacific/Chatham): no time left\n"
        "  paused (Pacific/Chatham): paused\n"
        "The last 2 rows of the ledger, newest first:\n"
        "  2026-11-26 21:15 morning-notes running\n"
        "  2026-11-25 21:15 morning-notes failed: model_error\n",
        "",
    )


def test_list_says_row_for_a_ledger_of_one(tmp_path: Path) -> None:
    ledger = InMemoryJobLedger()
    assert asyncio.run(ledger.record_tick((row_of(),), {}, ())) is None
    lines = listed(tmp_path, ledger)[1].splitlines()
    assert "The last 1 row of the ledger, newest first:" in lines


def test_with_no_job_a_removed_one_s_rows_are_told_in_utc(tmp_path: Path) -> None:
    ledger = InMemoryJobLedger()
    assert asyncio.run(ledger.record_tick((row_of(),), {}, ())) is None
    assert listed(tmp_path, ledger)[1].splitlines() == [
        "No jobs are set up.",
        "The last 1 row of the ledger, newest first:",
        "  2026-11-26 07:30 UTC morning-notes running",
    ]
    assert listed(tmp_path)[1].splitlines()[1] == "The ledger has no rows yet."


def test_jobs_that_cannot_be_read_are_said_to_be(tmp_path: Path) -> None:
    write_jobs(tmp_path, JOBS)
    opened(tmp_path / "state.db").execute("UPDATE jobs SET setup = '{}'")
    code, out, err = listed(tmp_path)
    assert (code, out) == (1, "") and "does not read as one" in err


def test_list_says_when_the_ledger_cannot_be_read(tmp_path: Path) -> None:
    ledger = InMemoryJobLedger()
    ledger.fail_next = Failure("unavailable", "none", "The store is locked.", "x")
    assert listed(tmp_path, ledger) == (1, "", "The store is locked.\n")


def test_it_runs_through_the_entry_point(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = str(settings_for(tmp_path))
    store = tmp_path / "store"
    store.mkdir()
    # A list needs the store, as every store command does.
    assert main(["--config", settings, "jobs", "list"]) == 1
    assert "no store" in capsys.readouterr().err
    write_jobs(store, JOBS)
    connection = opened(store / "state.db")
    ledger = SqliteJobLedger(connection)
    assert asyncio.run(ledger.record_tick((row_of(),), {}, ())) is None
    connection.close()
    assert main(["--config", settings, "jobs", "list"]) == 0
    out = capsys.readouterr().out
    assert "  morning-notes (Pacific/Chatham): next " in out
    assert "  2026-11-26 21:15 morning-notes running\n" in out


def test_list_says_that_a_job_waits_for_new_email(tmp_path: Path) -> None:
    write_jobs(tmp_path, (mail_job(),))
    assert "  post-room (UTC): waits for new email\n" in listed(tmp_path)[1]
