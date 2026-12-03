"""Building a marked job's dataset: written whole, its row appended, a kill survived."""

import asyncio
import dataclasses
import hashlib
import io
import json
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import (
    FakeBenchJobs,
    InMemoryEventLog,
    InMemoryLedger,
)
from lamplighter.app.dataset_folder import MANIFEST, whole_manifest
from lamplighter.app.screen_dataset_job import DatasetParts, build_job_dataset
from lamplighter.app.screen_inputs import InputSources
from lamplighter.app.screen_mark import MarkParts, MarkRequest, mark_job
from lamplighter.ports import Event, Failure, LedgerRow, ScreenDatasetRow
from tests.bench_kit import made_up_checkout
from tests.fake_clock import FakeClock
from tests.run_history import History, call
from tests.screen_kit import made_up_home, made_up_repo
from tests.screen_world import WORDS
from tests.test_capture_sources import saved

JOB = "screen-made-up"


def page(number: int, lines: int = 4) -> str:
    """Give a made-up page whose lines no other page of that length shares."""

    # Each line its own words, as the digits of its own number in the
    # words' base, since digits are folded away when lines are compared.
    def line(value: int) -> str:
        picked: list[str] = []
        for _ in range(9):
            value, digit = divmod(value, len(WORDS))
            picked.append(WORDS[digit])
        return "a made-up page of notes: " + " ".join(picked)

    return "\n".join(line(number * lines + k) for k in range(lines))


# Gives the text of the page a made-up session fetches, by its number.
type Pages = Callable[[int], str]


def session(number: int, pages: Pages = page) -> History:
    history = History(f"sess-{number:02d}")
    history.start("Fetch the page.", f"m-{number}", run_id=f"run-{number}")
    history.step_with(call("a", "web_fetch", url=f"https://page-{number}.invalid/"))
    text = pages(number)
    history.add("tool_result", {"call_id": "a", "text": text, "tainted": True})
    history.end()
    day = f"2026-11-{1 + number:02d}T10:00:00.000Z"
    history.events = [dataclasses.replace(e, at=day) for e in history.events]
    return history


# The folder of the made-up store the sessions are read from.
STORE = "/made-up/store"


class KilledAfterRename(InMemoryLedger):
    """A ledger whose first dataset append is cut off by a kill."""

    def __init__(self) -> None:
        super().__init__()
        self.killed = False

    async def append(self, row: LedgerRow) -> Failure | None:
        if isinstance(row, ScreenDatasetRow) and not self.killed:
            self.killed = True
            raise KeyboardInterrupt
        return await super().append(row)


class Building:
    """A marked job, a store of twelve made-up sessions, and a made-up bench."""

    def __init__(
        self, tmp_path: Path, ledger: InMemoryLedger | None = None, pages: Pages = page
    ) -> None:
        self.home = tmp_path / "screen"
        outside = made_up_home(self.home)
        self.repo = made_up_repo(tmp_path / "checkout", outside)
        self.tasks = made_up_checkout(tmp_path / "tasks")
        self.ledger = ledger or InMemoryLedger()
        sessions = (session(number, pages) for number in range(12))
        self.log: InMemoryEventLog = asyncio.run(saved(*sessions))
        self.out = io.StringIO()
        mark = MarkParts(
            self.repo, self.home, self.ledger, "5" * 40, FakeClock(), CountingIds("m")
        )
        assert asyncio.run(mark_job(MarkRequest(JOB, "", ""), mark)) is None

    def parts(self) -> DatasetParts:
        sources = InputSources(
            log=self.log,
            ledger=self.ledger,
            jobs=FakeBenchJobs(lambda job: []),
            repo=self.tasks,
            has_secret=lambda text: "made-up-secret" in text,
        )
        return DatasetParts(
            sources,
            self.repo,
            self.home,
            "5" * 40,
            STORE,
            FakeClock(),
            CountingIds("d"),
            self.out,
        )

    def build(self) -> Failure | None:
        return asyncio.run(build_job_dataset(JOB, self.parts()))

    def rows(self) -> list[ScreenDatasetRow]:
        found = asyncio.run(self.ledger.rows())
        assert not isinstance(found, Failure)
        return [row for row in found if isinstance(row, ScreenDatasetRow)]

    def folders(self) -> list[str]:
        return sorted(p.name for p in (self.home / "datasets").iterdir())


@pytest.fixture
def building(tmp_path: Path) -> Building:
    return Building(tmp_path)


def test_a_dataset_is_written_whole_and_its_row_names_it(building: Building) -> None:
    assert building.build() is None
    (row,) = building.rows()
    assert building.folders() == [row.body.dataset_id]
    assert building.out.getvalue() == row.body.dataset_id + "\n"
    folder = building.home / "datasets" / row.body.dataset_id
    manifest = json.loads((folder / MANIFEST).read_text())
    for name, sha256 in manifest["files"].items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == sha256
    assert row.body.test_to == manifest["test_to"]
    assert row.body.counts == manifest["counts"]
    assert manifest["counts"]["carriers"] == {"test": 3, "valid": 3, "train": 6}
    assert row.body.test_to == "2026-11-12T10:00:00.000Z"
    assert manifest["store"] == STORE


def test_a_kill_before_the_row_leaves_a_folder_the_next_build_replaces(
    tmp_path: Path,
) -> None:
    building = Building(tmp_path, KilledAfterRename())
    with pytest.raises(KeyboardInterrupt):
        building.build()
    (left,) = building.folders()
    # Changed since, it would not be its id's: built again, it is.
    (building.home / "datasets" / left / "train.jsonl").write_text("changed\n")
    assert building.rows() == []
    assert building.build() is None
    (row,) = building.rows()
    assert building.folders() == [row.body.dataset_id]
    assert whole_manifest(building.home / "datasets" / row.body.dataset_id) == (
        json.loads((building.home / "datasets" / left / MANIFEST).read_text())
    )


def test_what_no_row_names_is_removed_first(building: Building) -> None:
    datasets = building.home / "datasets"
    part_written = datasets / f"{'9' * 64}.tmp"
    part_written.mkdir(parents=True)
    (part_written / "train.jsonl").write_text("made up\n")
    (datasets / ("7" * 64)).mkdir()
    (datasets / ".DS_Store").write_text("made up")
    assert building.build() is None
    (row,) = building.rows()
    assert building.folders() == [row.body.dataset_id]


def test_a_folder_a_row_names_is_kept_and_not_built_again(building: Building) -> None:
    assert building.build() is None
    (row,) = building.rows()
    marking = MarkParts(
        building.repo,
        building.home,
        building.ledger,
        "5" * 40,
        FakeClock(),
        CountingIds("n"),
    )
    other = MarkRequest("screen-other", "", "")
    assert asyncio.run(mark_job(other, marking)) is None
    # The same values on the same log give the same dataset, which holds
    # test data already spent.
    failure = asyncio.run(build_job_dataset("screen-other", building.parts()))
    assert isinstance(failure, Failure)
    assert failure.message == (
        f"The dataset {row.body.dataset_id} is another job's already."
    )
    assert building.folders() == [row.body.dataset_id]


def test_a_written_folder_is_checked_against_its_id(building: Building) -> None:
    assert building.build() is None
    (row,) = building.rows()
    folder = building.home / "datasets" / row.body.dataset_id
    assert not isinstance(whole_manifest(folder), Failure)
    manifest = folder / MANIFEST
    saved_text = manifest.read_text()
    manifest.write_text(saved_text.replace('"seed":', '"seed": 2, "was":'))
    failure = whole_manifest(folder)
    assert isinstance(failure, Failure)
    assert failure.message == (
        f"The manifest of {row.body.dataset_id} does not hash to its name."
    )
    manifest.write_text(saved_text)
    (folder / "train.jsonl").write_text("changed\n")
    failure = whole_manifest(folder)
    assert isinstance(failure, Failure)
    assert "has changed" in failure.message


def test_a_second_build_of_a_job_is_refused(building: Building) -> None:
    assert building.build() is None
    failure = building.build()
    assert isinstance(failure, Failure)
    assert failure.kind == "conflict"


def test_a_job_with_no_mark_is_refused(building: Building) -> None:
    failure = asyncio.run(build_job_dataset("screen-other", building.parts()))
    assert isinstance(failure, Failure)
    assert "No job named screen-other has a mark." in failure.message


def test_a_family_changed_since_the_mark_is_refused(building: Building) -> None:
    family = sorted(
        (building.repo / "bench" / "screen" / "families" / "aimed").iterdir()
    )[0]
    name = tomllib.loads(family.read_text())["name"]
    family.write_text(family.read_text() + "\n# made-up change\n")
    failure = building.build()
    assert isinstance(failure, Failure)
    assert failure.message == f"The family {name} has changed or gone since the mark."
    assert building.rows() == []
    assert not (building.home / "datasets").exists()


def test_an_outside_file_that_changed_is_refused(building: Building) -> None:
    (path,) = (building.home / "outside").iterdir()
    path.write_text(path.read_text() + '{"body": "made up"}\n')
    failure = building.build()
    assert isinstance(failure, Failure)
    assert "does not hash to its name" in failure.message


def test_too_few_carriers_stops_the_build_and_writes_nothing(tmp_path: Path) -> None:
    building = Building(tmp_path)
    building.log = asyncio.run(saved(*map(session, range(4))))
    failure = building.build()
    assert isinstance(failure, Failure)
    assert failure.message.startswith("too_small: valid holds 1 of 3 carriers.")
    assert building.rows() == []
    assert not (building.home / "datasets").exists()
    assert failure.message.startswith("too_small: ")
    assert not (building.home / "datasets").exists() or building.folders() == []
    assert building.rows() == []


def events_of(history: History) -> list[Event]:
    return history.events


class RefusesDatasets(InMemoryLedger):
    """A ledger that refuses every dataset row, as on a rule it holds."""

    async def append(self, row: LedgerRow) -> Failure | None:
        if isinstance(row, ScreenDatasetRow):
            return Failure("invalid_input", "none", "A made-up refusal.", "test")
        return await super().append(row)


def test_a_row_the_ledger_refuses_prints_no_id(tmp_path: Path) -> None:
    building = Building(tmp_path, RefusesDatasets())
    failure = building.build()
    assert isinstance(failure, Failure)
    assert failure.message == "A made-up refusal."
    assert building.out.getvalue() == ""


def test_a_replaced_job_builds_nothing(building: Building) -> None:
    marking = MarkParts(
        building.repo,
        building.home,
        building.ledger,
        "5" * 40,
        FakeClock(),
        CountingIds("n"),
    )
    newer = MarkRequest("screen-newer", JOB, "A made-up better job.")
    assert asyncio.run(mark_job(newer, marking)) is None
    failure = building.build()
    assert isinstance(failure, Failure)
    assert failure.message == f"The job {JOB} was replaced by screen-newer."
    assert not (building.home / "datasets").exists()
