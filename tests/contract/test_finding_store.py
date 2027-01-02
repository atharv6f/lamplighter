"""The promises of FindingStore, against every store of what checks found."""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteFindingStore, SqliteJobStore
from lamplighter.ports import (
    Failure,
    Finding,
    FindingQuestion,
    FindingStore,
    JobPut,
    JobStore,
    SavedFinding,
)
from tests.memory_kit import YOU
from tests.sqlite.helpers import AT, opened, run
from tests.watch_kit import check_job, finding

NOW = "2026-12-26T18:00:00.000Z"
LATER = "2026-12-26T19:00:00.000Z"


@dataclass
class World:
    """A store of findings, and the jobs it shares its file with."""

    findings: FindingStore
    jobs: JobStore

    def waiting(self) -> tuple[SavedFinding, ...]:
        found = run(self.findings.waiting())
        assert not isinstance(found, Failure), found
        return found

    def of_job(self, limit: int = 10) -> tuple[SavedFinding, ...]:
        found = run(self.findings.of_job("the-lease", limit))
        assert not isinstance(found, Failure), found
        return found

    def save(self, *findings: Finding) -> None:
        assert run(self.findings.save(findings)) is None


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection: sqlite3.Connection = opened(tmp_path / "state.db")
    jobs = SqliteJobStore(connection)
    assert run(jobs.put(JobPut(check_job(), None, YOU), AT)) is None
    yield World(SqliteFindingStore(connection), jobs)
    connection.close()


def test_a_finding_is_read_back_whole(world: World) -> None:
    whole = finding(
        user_must="Sign the lease",
        otherwise="It ends on Friday",
        by="2027-01-01T17:00:00.000Z",
        question=FindingQuestion("What should I tell Rosa?", ("Yes", "I need time")),
        kept_here=True,
    )
    world.save(whole)
    assert world.waiting() == (SavedFinding(whole),)


def test_a_finding_saved_again_is_kept_once_and_as_it_was(world: World) -> None:
    world.save(finding())
    assert run(world.findings.make_due({"one"}, NOW, True)) is None
    world.save(finding(headline="Other words"))
    assert world.of_job() == (SavedFinding(finding(), due_at=NOW, counted=True),)


def test_a_finding_of_a_job_that_is_gone_is_not_kept(world: World) -> None:
    world.save(finding(job_id="deleted-since"), finding("two"))
    assert [one.finding.id for one in world.waiting()] == ["two"]


def test_what_waits_comes_oldest_first_and_a_checks_own_newest_first(
    world: World,
) -> None:
    world.save(finding("b"), finding("a"), finding("c", found_at=AT))
    assert [one.finding.id for one in world.waiting()] == ["c", "a", "b"]
    assert [one.finding.id for one in world.of_job(2)] == ["b", "a"]


def test_a_finding_is_due_then_told_and_waits_no_more(world: World) -> None:
    world.save(finding())
    # What isn't due is not told.
    assert run(world.findings.mark_told({"one"}, NOW)) is None
    assert world.waiting() == (SavedFinding(finding()),)
    assert run(world.findings.make_due({"one", "unknown"}, NOW, False)) is None
    assert world.waiting() == (SavedFinding(finding(), due_at=NOW),)
    assert run(world.findings.make_due({"one"}, LATER, True)) is None
    assert run(world.findings.mark_told({"one"}, LATER)) is None
    assert run(world.findings.mark_told({"one"}, AT)) is None
    assert world.waiting() == ()
    assert world.of_job() == (SavedFinding(finding(), due_at=NOW, told_at=LATER),)


def test_a_dropped_finding_is_never_told(world: World) -> None:
    world.save(finding(), finding("told"))
    assert run(world.findings.make_due({"one", "told"}, NOW, False)) is None
    assert run(world.findings.mark_told({"told"}, NOW)) is None
    assert run(world.findings.drop({"one", "told"}, LATER)) is None
    assert run(world.findings.mark_told({"one"}, LATER)) is None
    assert world.waiting() == ()
    told, dropped = world.of_job()
    assert (told.finding.id, told.dropped_at) == ("told", None)
    assert (dropped.told_at, dropped.dropped_at) == (None, LATER)
