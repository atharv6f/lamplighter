"""A job in the running service: claimed at its time, run, delivered and settled."""

import asyncio
import dataclasses
import sqlite3
from pathlib import Path

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.in_memory import InMemoryBlobStore, InMemoryJobLedger
from lamplighter.adapters.sqlite import SqliteEventLog, SqliteJobLedger, open_database
from lamplighter.app.chat import Tooling
from lamplighter.app.job_ticker import JOBS_FILE, LAST_GOOD_FILE, PROBLEM_NOTICE
from lamplighter.app.main import service_parts
from lamplighter.app.service import run_service, session_toolings
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.core import UPCASTERS
from lamplighter.ports import (
    RUN_STARTED,
    USER_MESSAGE,
    Event,
    Failure,
    JobLedger,
    JsonObject,
    ModelRequest,
    OccurrenceRow,
    Plan,
    ToolProvider,
    ToolResult,
)
from tests.fake_clock import FakeClock
from tests.footer_kit import passed
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import (
    ZONE,
    Served,
    answers,
    ended,
    place_of,
    sent_starting,
    served,
    service_config,
    stop_politely,
    until_in_time,
)

# Every five minutes, so one is due within minutes of the clock's start.
JOBS = (
    'v = 1\nzone = "UTC"\n[[jobs]]\nid = "notes"\nevery_minutes = 5\n'
    'brief = "Read my made-up notes."\n'
)


def ledger_rows(folder: Path) -> tuple[OccurrenceRow, ...]:
    connection = open_database(folder / "state.db", 5.0)
    assert isinstance(connection, sqlite3.Connection)
    try:
        found = asyncio.run(
            SqliteJobLedger(connection).rows("2000-01-01T00:00:00.000Z", 10)
        )
    finally:
        connection.close()
    assert not isinstance(found, Failure), found
    return found


def session_events(folder: Path, session_id: str) -> tuple[Event, ...]:
    connection = open_database(folder / "state.db", 5.0)
    assert isinstance(connection, sqlite3.Connection)
    try:
        log = SqliteEventLog(connection, UPCASTERS, 4_194_304)
        found = asyncio.run(log.read(session_id, 0))
    finally:
        connection.close()
    assert not isinstance(found, Failure), found
    return found


def test_a_job_runs_at_its_time_and_its_reply_reaches_telegram_stamped(
    short_tmp: Path,
) -> None:
    offered: list[tuple[str, ...]] = []

    def answered(request: ModelRequest) -> ScriptedReply:
        offered.append(tuple(spec.name for spec in request.tools))
        return answers(request)

    async def scene(made: Served) -> int:
        (made.folder / JOBS_FILE).write_text(JOBS)
        running = asyncio.ensure_future(run_service(made.config, made.parts))

        def settled() -> bool:
            return bool(sent_starting(made.api, "Answer 1.")) and made.model.begun > 0

        await until_in_time(settled, made.clock, "run the job")
        # A tick or two more, so the sent reply settles the occurrence.
        for _ in range(40):
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)
        stop_politely()
        return await ended(running)

    made = served(short_tmp, answered)
    assert asyncio.run(scene(made)) == 0
    # The service's runs may propose a job, and an ordinary one a skill.
    assert offered and all("propose_job" in names for names in offered)
    assert all("propose_skill" in names for names in offered)
    # Chatham, the owner's zone, is 13 hours and 45 minutes ahead in summer.
    (reply,) = sent_starting(made.api, "Answer 1.")
    assert reply == passed("Answer 1.") + "\n\n(job notes, due 21:25)"
    (row,) = ledger_rows(made.folder)
    assert (row.key, row.state, row.mode) == (
        "notes@2026-11-26T07:40:00Z",
        "ok",
        "on_time",
    )
    # The run says a job started it, and its brief names the job.
    events = session_events(made.folder, row.session_id or "")
    (started,) = [e for e in events if e.type == RUN_STARTED]
    (brief,) = [e for e in events if e.type == USER_MESSAGE]
    assert started.payload["trigger"] == "job"
    assert brief.payload["job_id"] == "notes"
    assert str(brief.payload["text"]).endswith("\nRead my made-up notes.")


# Once a day at 03:00 UTC, which is 16:45 in the owner's zone, so it does
# not come due while the test runs.
PRIVATE = (
    'v = 1\nzone = "UTC"\n[[jobs]]\nid = "diary"\ntimes = ["03:00"]\n'
    'brief = "Read my made-up diary."\nprivate = true\nchannel = "terminal"\n'
)


def test_at_start_the_last_good_jobs_are_in_force_and_telegram_names_none(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> int:
        (made.folder / JOBS_FILE).write_text("not toml [")
        (made.folder / LAST_GOOD_FILE).write_text(PRIVATE)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until_in_time(
            lambda: bool(sent_starting(made.api, PROBLEM_NOTICE)), made.clock, "tell"
        )
        made.api.message("/status")
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Up since")), made.clock, "say"
        )
        stop_politely()
        return await ended(running)

    made = served(short_tmp)
    assert asyncio.run(scene(made)) == 0
    status = sent_starting(made.api, "Up since")[0].splitlines()
    # Off this Mac, neither the private job nor the file's problem is named.
    assert status[2:4] == [
        "Next: a private job at 16:45 Fri.",
        "jobs.toml has a problem.",
    ]


def _job_tool_given(folder: Path, paired: bool) -> tuple[JobLedger, str | None]:
    """Start the service, and return what its job tool was built from."""
    made = served(folder, paired=paired)
    given: list[tuple[JobLedger, str | None]] = []
    build = made.parts.job_tools

    def recorded(ledger: JobLedger, zone: str | None) -> ToolProvider:
        given.append((ledger, zone))
        return build(ledger, zone)

    parts = dataclasses.replace(made.parts, job_tools=recorded)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until_in_time(lambda: bool(given), made.clock, "build its tools")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    (only,) = given
    return only


def test_the_job_tool_gets_the_store_s_ledger_and_your_zone_or_none(
    short_tmp: Path,
) -> None:
    ledger, zone = _job_tool_given(short_tmp / "paired", paired=True)
    assert isinstance(ledger, SqliteJobLedger) and zone == ZONE
    ledger, zone = _job_tool_given(short_tmp / "alone", paired=False)
    assert isinstance(ledger, SqliteJobLedger) and zone is None


def test_main_builds_the_job_tool_on_the_store_with_the_run_limits(
    short_tmp: Path,
) -> None:
    config = service_config(short_tmp)
    built = service_parts(
        config, place_of(config), None, None, None, NO_SECRETS, FakeClock()
    )
    jobs = built.job_tools(InMemoryJobLedger(), "Pacific/Auckland")
    store = Path(config.store.dir)
    store.mkdir(parents=True, exist_ok=True)
    arguments: JsonObject = {
        "id": "made-up",
        "once": "2030-01-01 09:00",
        "brief": "Hi.",
        "private": False,
        "outside": False,
    }

    async def proposed(fields: JsonObject) -> object:
        plan = await jobs.plan("propose_job", fields)
        assert isinstance(plan, Plan)
        return await jobs.apply("propose_job", fields, plan)

    over = {**arguments, "max_steps": config.run.max_steps + 1}
    found = asyncio.run(proposed(over))
    assert isinstance(found, ToolResult) and "max_steps" in found.text
    found = asyncio.run(proposed(arguments))
    assert isinstance(found, ToolResult) and not found.is_error
    assert (
        (store / JOBS_FILE).read_text().startswith('v = 1\nzone = "Pacific/Auckland"\n')
    )


def test_only_an_ordinary_session_may_propose_a_skill(short_tmp: Path) -> None:
    made = served(short_tmp)
    assert make_tool_folders(made.config.tools) is None
    jobs = made.parts.job_tools(InMemoryJobLedger(), "UTC")
    blobs = InMemoryBlobStore(made.config.store.max_blob_bytes)
    ordinary, private = session_toolings(made.parts, made.config, blobs, jobs)

    def names(tooling: Tooling) -> set[str]:
        return {entry.spec.name for entry in tooling.tools.list_tools()}

    assert {"propose_job", "propose_skill"} <= names(ordinary)
    # A candidate's text would leave this Mac, for the bench and the proposer.
    assert "propose_job" in names(private)
    assert "propose_skill" not in names(private)
