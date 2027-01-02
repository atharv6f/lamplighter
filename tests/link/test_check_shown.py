"""A check as the link shows it: what it found, if it is over, and turning it on."""

import asyncio
import dataclasses
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.sqlite import SqliteFindingStore, SqliteJobStore
from lamplighter.app.link.job_pause import NOT_A_CHECK
from lamplighter.app.link.jobs import job_get, job_list
from lamplighter.app.link.saved_job import A_CHECK, NO_SUCH_JOB
from lamplighter.ports import (
    Failure,
    FindingQuestion,
    JobPut,
    ScheduledJob,
    Standing,
    Until,
)
from lamplighter.ports.owner_records import (
    Job,
    JobGetParams,
    JobGetReturns,
    JobListParams,
    JobListReturns,
    JobWatch,
)
from tests.link.job_act_bench import JobActBench, job_act_bench
from tests.link.jobs_bench import JobsBench
from tests.memory_kit import YOU
from tests.schedule_kit import job, paused
from tests.sqlite.helpers import AT, opened
from tests.watch_kit import PAGE, begin_chat, check_job, finding

LEASE = check_job()
SIGNED = "the lease is signed"
ENDS = dataclasses.replace(LEASE, until=Until(None, SIGNED))
DUE = "2026-12-26T18:00:00.000Z"


class Shown:
    """The link's jobs on a store of their own, with what the lease's looks found."""

    def __init__(self, folder: Path) -> None:
        self.connection: sqlite3.Connection = opened(folder / "state.db")
        begin_chat(self.connection)
        self.jobs = SqliteJobStore(self.connection)
        self.findings = SqliteFindingStore(self.connection)
        self.link = JobsBench(saved=self.jobs, findings=self.findings)

    def put(self, *jobs: ScheduledJob) -> None:
        for each in jobs:
            assert asyncio.run(self.jobs.put(JobPut(each, None, YOU), AT)) is None

    def stands(self, over: str | None) -> None:
        stands = Standing("No news.", "", (), AT, "look-1", False, False, over=over)
        assert asyncio.run(self.jobs.stand(LEASE.id, stands)) is None

    def list(self) -> JobListReturns:
        found = asyncio.run(job_list(self.link.context(), JobListParams()))
        assert not isinstance(found, Failure), found
        return found

    @property
    def job(self) -> Job:
        return self.list().jobs[0]

    @property
    def watch(self) -> JobWatch:
        assert self.job.watch is not None
        return self.job.watch


@pytest.fixture
def shown(tmp_path: Path) -> Iterator[Shown]:
    made = Shown(tmp_path)
    yield made
    made.connection.close()


def test_a_check_says_what_it_looks_at_and_a_job_says_nothing(shown: Shown) -> None:
    shown.put(LEASE, check_job(PAGE, "passports"), job("notes", every_minutes=60))
    by_id = {each.id: each.watch for each in shown.list().jobs}
    assert by_id == {
        LEASE.id: JobWatch(kind="email", found=(), over=None),
        "passports": JobWatch(kind="web", found=(), over=None),
        "notes": None,
    }


def test_what_it_found_is_shown_from_the_moment_it_is_due(shown: Shown) -> None:
    shown.put(LEASE)
    news = finding("news", outside=False)
    must = finding("must", user_must="Sign it.")
    question = FindingQuestion("Which day?", ("Monday", "Friday"))
    asks = finding("asks", question=question)
    later = finding("later")
    assert asyncio.run(shown.findings.save((news, must, asks, later))) is None
    assert shown.watch.found == ()
    before = shown.list().rev
    due = asyncio.run(shown.findings.make_due((news.id, must.id, asks.id), DUE, False))
    assert due is None and shown.list().rev != before

    by_id = {each.id: each for each in shown.watch.found}
    assert set(by_id) == {news.id, must.id, asks.id}
    assert by_id[must.id].headline.text == must.headline
    assert by_id[must.id].words.source == "outside"
    assert by_id[news.id].words.source == "model"
    needs = [by_id[each.id].needs_owner for each in (news, must, asks)]
    assert needs == [False, True, True] and by_id[news.id].due_at == DUE

    # One that was told stays the newest thing found. One that was dropped goes.
    assert asyncio.run(shown.findings.mark_told((must.id,), DUE)) is None
    assert asyncio.run(shown.findings.drop((news.id,), DUE)) is None
    assert {each.id for each in shown.watch.found} == {must.id, asks.id}


def test_the_newest_few_are_given_the_newest_first(shown: Shown) -> None:
    shown.put(LEASE)
    found = [finding(f"n{n}", found_at=f"2026-12-26T15:0{n}:00.000Z") for n in range(7)]
    assert asyncio.run(shown.findings.save(found)) is None
    ids = [each.id for each in found]
    assert asyncio.run(shown.findings.make_due(ids, DUE, False)) is None
    assert [each.id for each in shown.watch.found] == ids[:1:-1]


def test_the_page_of_one_check_shows_what_it_found_too(shown: Shown) -> None:
    shown.put(LEASE)
    assert asyncio.run(shown.findings.save((finding(),))) is None
    assert asyncio.run(shown.findings.make_due((finding().id,), DUE, False)) is None
    params = JobGetParams(job=LEASE.id)
    got = asyncio.run(job_get(shown.link.context(), params))
    assert isinstance(got, JobGetReturns) and got.job == shown.job
    assert got.job.watch is not None and len(got.job.watch.found) == 1


def test_it_looks_finished_while_its_newest_look_says_so(shown: Shown) -> None:
    shown.put(ENDS)
    assert shown.watch.over is None
    shown.stands(SIGNED)
    assert shown.watch.over == SIGNED
    shown.stands(None)
    assert shown.watch.over is None


@pytest.mark.parametrize(
    "after",
    [
        dataclasses.replace(ENDS, kept_on=SIGNED),
        dataclasses.replace(ENDS, until=Until(None, "I moved out")),
        dataclasses.replace(ENDS, until=None),
        dataclasses.replace(ENDS, ended_at=AT),
        paused(ENDS),
    ],
)
def test_it_is_not_asked_about_once_settled(shown: Shown, after: ScheduledJob) -> None:
    shown.put(after)
    shown.stands(SIGNED)
    assert shown.watch.over is None


# Turning it back on.


@pytest.fixture
def acts(tmp_path: Path) -> Iterator[JobActBench]:
    # The bench saves its jobs before the chat of the check began, and a check is
    # there only while its chat is.
    made = job_act_bench(tmp_path, (paused(LEASE), paused(job("notes"))))
    begin_chat(made.connection)
    yield made
    made.connection.close()


def test_a_check_is_turned_back_on_with_a_press(acts: JobActBench) -> None:
    acts.answered("job.watch_again", job=LEASE.id)
    assert acts.job(LEASE.id) == LEASE
    saved = _changes_saved(acts)
    acts.answered("job.watch_again", "req-2", job=LEASE.id)
    assert _changes_saved(acts) == saved
    acts.answered("job.end", "req-3", job=LEASE.id)
    acts.answered("job.watch_again", "req-4", job=LEASE.id)
    assert acts.job(LEASE.id) == LEASE


def test_any_other_job_is_not_turned_on_so(acts: JobActBench) -> None:
    refused = acts.refused("job.watch_again", job="notes")
    assert (refused.reason, refused.message.text) == ("bad_job", NOT_A_CHECK)
    assert acts.job("notes").paused_at is not None
    assert acts.refused("job.watch_again", job="gone").message.text == NO_SUCH_JOB


def _changes_saved(acts: JobActBench) -> int:
    row = acts.connection.execute("SELECT count(*) FROM changes").fetchone()
    return row[0]


@pytest.mark.parametrize(
    ("method", "fields"),
    [
        ("job.put_back", {"job_hash": "made-up"}),
        ("job.use_model", {"model": "local"}),
        ("job.arrange", {"job_hash": "made-up", "layout": None}),
        ("job.untell", {"job_hash": "made-up", "line": 1}),
    ],
)
def test_what_is_changed_on_a_page_is_refused_for_a_check(
    acts: JobActBench, method: str, fields: dict[str, Any]
) -> None:
    before = acts.job(LEASE.id)
    refused = acts.refused(method, job=LEASE.id, **fields)
    assert (refused.reason, refused.message.text) == ("no_such", A_CHECK)
    assert acts.job(LEASE.id) == before
