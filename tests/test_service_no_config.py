"""With no config in use, the running service tells you so and keeps running."""

import asyncio
import dataclasses
import sqlite3
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.adapters.sqlite import SqliteJobLedger, open_database
from lamplighter.app.job_ticker import JOBS_FILE
from lamplighter.app.service import run_service
from lamplighter.core import NO_CONFIG, NO_CONFIG_WHY
from lamplighter.ports import Failure
from tests.service_kit import (
    Served,
    ended,
    sent_starting,
    served,
    stop_politely,
    until_in_time,
)


def _no_config_in_use(made: Served) -> Served:
    # A Mac that has never had a config put in use: its rollout is empty.
    parts = dataclasses.replace(made.parts, rollout=InMemoryRolloutLedger())
    return dataclasses.replace(made, parts=parts)


def test_a_message_with_no_config_in_use_is_told_why_and_the_service_runs_on(
    short_tmp: Path,
) -> None:
    made = _no_config_in_use(served(short_tmp))

    async def scene() -> tuple[bool, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until_in_time(
            lambda: NO_CONFIG in made.api.sent_texts(), made.clock, "tell why"
        )
        # A second message is told too: the first did not end the service.
        made.api.message("Hello again.")
        await until_in_time(
            lambda: made.api.sent_texts().count(NO_CONFIG) == 2,
            made.clock,
            "tell why again",
        )
        alive = not running.done()
        stop_politely()
        return alive, await ended(running)

    alive, code = asyncio.run(scene())
    assert alive
    assert code == 0
    # No model was asked: there was no config to run on.
    assert made.model.requests == []


# Every row the ledger holds is after this.
_SINCE = "2000-01-01T00:00:00.000Z"
# How long, in real time, the jobs may take to be refused.
_REAL_BOUND_S = 60.0
# Two jobs due within minutes of the clock's start: one private, which the
# tick refuses before its brief, and one not, whose brief the worker meets.
_JOBS = (
    'v = 1\nzone = "UTC"\n'
    '[[jobs]]\nid = "notes"\nevery_minutes = 5\nbrief = "Read my made-up notes."\n'
    '[[jobs]]\nid = "diary"\nevery_minutes = 5\nprivate = true\nchannel = "mac"\n'
    'brief = "Read my made-up diary."\n'
)


def test_jobs_due_with_no_config_in_use_are_refused_and_the_service_runs_on(
    short_tmp: Path,
) -> None:
    made = _no_config_in_use(served(short_tmp))
    (made.folder / JOBS_FILE).write_text(_JOBS)

    # The jobs with a time refused for no config so far.
    refused: set[str] = set()

    async def read_refused() -> None:
        # The rows refused for no config, as the service's ledger holds them.
        connection = open_database(made.folder / "state.db", 5.0)
        assert isinstance(connection, sqlite3.Connection)
        try:
            rows = await SqliteJobLedger(connection).rows(_SINCE, 10)
        finally:
            connection.close()
        assert not isinstance(rows, Failure), rows
        refused.update(
            row.job_id
            for row in rows
            if (row.state, row.reason) == ("refused", "no_config")
        )

    async def both_refused() -> None:
        while refused != {"diary", "notes"}:
            await read_refused()
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)

    async def scene() -> tuple[bool, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await asyncio.wait_for(both_refused(), _REAL_BOUND_S)
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Job notes, due")),
            made.clock,
            "tell the plain job's refusal",
        )
        # A message after them is told too: neither job ended the service.
        made.api.message("Hello.")
        await until_in_time(
            lambda: NO_CONFIG in made.api.sent_texts(), made.clock, "tell why"
        )
        alive = not running.done()
        stop_politely()
        return alive, await ended(running)

    alive, code = asyncio.run(scene())
    assert alive
    assert code == 0
    (notice,) = sent_starting(made.api, "Job notes, due")
    assert notice.endswith(f"not run, because {NO_CONFIG_WHY}.")
    assert made.model.requests == []
