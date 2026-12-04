"""The `jobs check` and `jobs list` commands, alone and through the entry point."""

import asyncio
import dataclasses
import io
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.adapters.sqlite import SqliteJobLedger
from lamplighter.app.jobs_commands import NO_FILE, jobs_check, jobs_list
from lamplighter.app.main import main
from lamplighter.ports import Failure, JobLimits
from tests.sqlite.helpers import opened
from tests.test_job_runs import row_of
from tests.test_store_commands import settings_for

LIMITS = JobLimits(max_steps=30, max_seconds=600, max_micro_dollars=1_000_000)
# A made-up Thursday, 21:45 in Chatham, after its 20:15 job.
NOW = datetime(2026, 11, 26, 8, 0, tzinfo=UTC)
JOBS = (
    'v = 1\nzone = "Pacific/Chatham"\n'
    '[[jobs]]\nid = "morning-notes"\ntimes = ["20:15"]\nbrief = "Read my notes."\n'
    '[[jobs]]\nid = "diary"\nonce = "2026-11-30 09:00"\nbrief = "Read my diary."\n'
    'private = true\nchannel = "terminal"\n'
    '[[jobs]]\nid = "gone"\nonce = "2026-01-01 09:00"\nbrief = "Too late."\n'
    '[[jobs]]\nid = "paused"\nevery_minutes = 60\nbrief = "Hi."\nenabled = false\n'
)
BAD = 'v = 1\nzone = "Pacific/Chatham"\n[[jobs]]\nid = "x"\nbrief = "No time."\n'
PROBLEM = (
    'jobs.toml: job "x": exactly one of times, every_minutes and once must be set.'
)


def check(folder: Path) -> tuple[int, str]:
    out = io.StringIO()
    code = jobs_check(folder, LIMITS, frozenset(), out, io.StringIO())
    return code, out.getvalue()


def listed(
    folder: Path, ledger: InMemoryJobLedger | None = None
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    made = ledger or InMemoryJobLedger()
    code = asyncio.run(jobs_list(folder, LIMITS, made, NOW, out, err))
    return code, out.getvalue(), err.getvalue()


def test_check_says_how_many_jobs_or_the_first_problem(tmp_path: Path) -> None:
    unreadable = tmp_path / "unreadable"
    (unreadable / "jobs.toml").mkdir(parents=True)
    err = io.StringIO()
    assert jobs_check(unreadable, LIMITS, frozenset(), io.StringIO(), err) == 1
    assert err.getvalue() == "jobs.toml could not be read: Is a directory.\n"
    assert check(tmp_path) == (0, NO_FILE + "\n")
    (tmp_path / "jobs.toml").write_text(JOBS)
    assert check(tmp_path) == (0, "jobs.toml is valid: 4 jobs.\n")
    (tmp_path / "jobs.toml").write_text(JOBS.split('[[jobs]]\nid = "diary"')[0])
    assert check(tmp_path) == (0, "jobs.toml is valid: 1 job.\n")
    (tmp_path / "jobs.toml").write_text(BAD)
    assert check(tmp_path) == (1, PROBLEM + "\n")


def test_check_says_which_connector_tools_no_reviewed_server_offers(
    tmp_path: Path,
) -> None:
    named = JOBS + 'connector_tools = ["notes__find", "mail__read_inbox"]\n'
    (tmp_path / "jobs.toml").write_text(named)
    out = io.StringIO()
    rows = frozenset({"notes__find"})
    assert jobs_check(tmp_path, LIMITS, rows, out, io.StringIO()) == 1
    assert out.getvalue() == (
        'jobs.toml: job "paused": connector_tools names mail__read_inbox,'
        " which no reviewed server offers now: lamplighter connectors list.\n"
    )
    out = io.StringIO()
    rows = frozenset({"notes__find", "mail__read_inbox"})
    assert jobs_check(tmp_path, LIMITS, rows, out, io.StringIO()) == 0
    assert out.getvalue() == "jobs.toml is valid: 4 jobs.\n"


def test_check_reads_the_run_limits_as_the_service_does(tmp_path: Path) -> None:
    (tmp_path / "jobs.toml").write_text(JOBS + "max_steps = 31\n")
    code, text = check(tmp_path)
    assert code == 1
    assert text.startswith('jobs.toml: job "paused": max_steps must be')


def test_list_shows_each_job_s_next_time_and_the_ledger_s_rows(tmp_path: Path) -> None:
    (tmp_path / "jobs.toml").write_text(JOBS)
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
        "Jobs in force, times in Pacific/Chatham:\n"
        "  morning-notes: next 2026-11-27 20:15 Fri\n"
        "  diary (private): next 2026-11-30 09:00 Mon\n"
        "  gone: no time left\n"
        "  paused: off\n"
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


def test_list_with_a_failing_file_shows_the_last_good_jobs(tmp_path: Path) -> None:
    (tmp_path / "jobs.toml").write_text(BAD)
    code, text, _ = listed(tmp_path)
    assert code == 0
    assert text.splitlines() == [
        PROBLEM,
        "So the last good version is in force, if there is one.",
        "No jobs are in force.",
        "The ledger has no rows yet.",
    ]
    (tmp_path / "jobs.last_good.toml").write_text(JOBS)
    lines = listed(tmp_path)[1].splitlines()
    assert lines[:3] == [
        PROBLEM,
        "So the last good version is in force, if there is one.",
        "Jobs in force, times in Pacific/Chatham:",
    ]


def test_list_says_when_the_ledger_cannot_be_read(tmp_path: Path) -> None:
    ledger = InMemoryJobLedger()
    ledger.fail_next = Failure("unavailable", "none", "The store is locked.", "x")
    assert listed(tmp_path, ledger) == (1, "", "The store is locked.\n")


def store_with_ledger(tmp_path: Path) -> None:
    connection = opened(tmp_path / "store" / "state.db")
    try:
        written = asyncio.run(
            SqliteJobLedger(connection).record_tick((row_of(),), {}, ())
        )
        assert written is None
    finally:
        connection.close()


def test_both_run_through_the_entry_point(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = str(settings_for(tmp_path))
    (tmp_path / "store").mkdir()
    (tmp_path / "store" / "jobs.toml").write_text(JOBS)
    assert main(["--config", settings, "jobs", "check"]) == 0
    assert capsys.readouterr().out == "jobs.toml is valid: 4 jobs.\n"
    # A list needs the store, as every store command does.
    assert main(["--config", settings, "jobs", "list"]) == 1
    assert "no store" in capsys.readouterr().err
    store_with_ledger(tmp_path)
    assert main(["--config", settings, "jobs", "list"]) == 0
    out = capsys.readouterr().out
    assert "  morning-notes: next " in out
    assert "  2026-11-26 21:15 morning-notes running\n" in out
