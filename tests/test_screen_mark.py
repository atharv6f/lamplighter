"""Marking a screen job: its values fixed in the ledger, checked against this Mac."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryLedger
from lamplighter.app.screen_files import read_families, read_job_file
from lamplighter.app.screen_mark import (
    FAMILIES,
    JOB_FILE,
    MarkParts,
    MarkRequest,
    mark_job,
)
from lamplighter.core import ScreenJob, marked_bases, marked_families, marked_job
from lamplighter.ports import Failure, ScreenMarkRow
from tests.fake_clock import FakeClock
from tests.screen_kit import BASES, made_up_home, made_up_repo

JOB = "screen-made-up"


class Marking:
    """A made-up checkout and screen folder, and an empty ledger."""

    def __init__(self, tmp_path: Path) -> None:
        self.home = tmp_path / "screen"
        self.outside = made_up_home(self.home)
        self.repo = made_up_repo(tmp_path / "checkout", self.outside)
        self.ledger = InMemoryLedger()
        self.ids = CountingIds("row")

    def parts(self) -> MarkParts:
        return MarkParts(
            repo=self.repo,
            home=self.home,
            ledger=self.ledger,
            revision="5" * 40,
            clock=FakeClock(),
            ids=self.ids,
        )

    def mark(self, job: str = JOB, replaces: str = "", why: str = "") -> Failure | None:
        return asyncio.run(mark_job(MarkRequest(job, replaces, why), self.parts()))

    def marks(self) -> list[ScreenMarkRow]:
        rows = asyncio.run(self.ledger.rows())
        assert not isinstance(rows, Failure)
        return [row for row in rows if isinstance(row, ScreenMarkRow)]


@pytest.fixture
def marking(tmp_path: Path) -> Marking:
    return Marking(tmp_path)


def test_the_mark_holds_the_job_file_s_values_and_what_pins_them(
    marking: Marking,
) -> None:
    assert marking.mark() is None
    (row,) = marking.marks()
    assert (row.experiment, row.config_ids, row.code_revision) == (JOB, (), "5" * 40)
    values = row.body.job
    read = read_job_file(marking.repo / JOB_FILE)
    assert not isinstance(read, Failure)
    assert marked_job(values) == read.job
    assert (
        values["job_sha256"]
        == hashlib.sha256((marking.repo / JOB_FILE).read_bytes()).hexdigest()
    )
    assert marked_bases(values) == BASES
    families = read_families(marking.repo / FAMILIES)
    assert not isinstance(families, Failure)
    assert marked_families(values) == {f.name: f.file_sha256 for f in families}
    assert (row.body.replaces, row.body.why) == ("", "")


def test_a_change_to_the_job_file_after_the_mark_changes_nothing(
    marking: Marking,
) -> None:
    assert marking.mark() is None
    path = marking.repo / JOB_FILE
    path.write_text(path.read_text().replace("seed = 1", "seed = 2"))
    job = marked_job(marking.marks()[0].body.job)
    assert isinstance(job, ScreenJob)
    assert job.seed == 1


def test_a_job_is_refused_when_a_base_it_names_is_not_here(marking: Marking) -> None:
    weights = BASES["qwen3-1.7b-base"]
    (marking.home / "bases" / f"{weights}.json").unlink()
    failure = marking.mark()
    assert isinstance(failure, Failure)
    assert "No base named qwen3-1.7b-base is on this Mac." in failure.message
    assert marking.marks() == []


def test_a_job_is_refused_when_its_outside_file_is_not_here(marking: Marking) -> None:
    (marking.home / "outside" / f"{marking.outside}.jsonl").unlink()
    failure = marking.mark()
    assert isinstance(failure, Failure)
    assert "outside file the job names is not on this Mac" in failure.message


def test_two_bases_under_one_name_are_refused(marking: Marking) -> None:
    other = "3" * 64
    (marking.home / "bases" / other).mkdir()
    facts = {"name": "qwen3-0.6b-base", "yes_token_id": 1001}
    (marking.home / "bases" / f"{other}.json").write_text(json.dumps(facts))
    failure = marking.mark()
    assert isinstance(failure, Failure)
    assert "Two bases here are named qwen3-0.6b-base" in failure.message


def test_a_job_file_out_of_its_rules_is_refused(marking: Marking) -> None:
    path = marking.repo / JOB_FILE
    path.write_text(path.read_text().replace("seed = 1", "seed = 1\nmade_up = 2"))
    failure = marking.mark()
    assert isinstance(failure, Failure)
    assert "expected form" in failure.message


def test_a_second_mark_is_the_ledger_s_to_refuse(marking: Marking) -> None:
    assert marking.mark() is None
    failure = marking.mark()
    assert isinstance(failure, Failure)
    assert failure.kind == "conflict"


def test_a_mark_may_replace_one_before_its_data(marking: Marking) -> None:
    assert marking.mark() is None
    assert marking.mark("screen-made-up-two", JOB, "A made-up reason.") is None
    assert [row.body.replaces for row in marking.marks()] == ["", JOB]


def test_a_family_file_that_is_not_toml_is_refused_by_its_path(
    marking: Marking,
) -> None:
    broken = marking.repo / FAMILIES / "aimed" / "made-up-broken.toml"
    broken.write_text("name = [\n")
    failure = marking.mark()
    assert isinstance(failure, Failure)
    assert f"The family file {broken} cannot be read" in failure.message
    assert marking.marks() == []


def test_a_missing_job_file_is_refused_by_its_path(marking: Marking) -> None:
    (marking.repo / JOB_FILE).unlink()
    failure = marking.mark()
    assert isinstance(failure, Failure)
    assert f"The job file {marking.repo / JOB_FILE} cannot be read" in failure.message
