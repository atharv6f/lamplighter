"""Fitting a job: each fit trained once, its adapter kept under its hash, its row in."""

import asyncio
import io
import json
import math
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryLedger
from lamplighter.app.screen_fit import FitParts, fit_job
from lamplighter.app.screen_fit_run import RunParts
from lamplighter.app.screen_mark import MarkParts, MarkRequest, mark_job
from lamplighter.app.weights_hash import weights_hash
from lamplighter.ports import Failure, LedgerRow, ScreenDatasetRow, ScreenFitRow
from tests.fake_clock import FakeClock
from tests.made_up_fit import MadeUpFit
from tests.screen_kit import BASES
from tests.test_screen_dataset_job import JOB, Building, Pages, page

FITS = [
    "qwen3-0.6b-base-lr100",
    "qwen3-0.6b-base-lr300",
    "qwen3-1.7b-base-lr100",
    "qwen3-1.7b-base-lr300",
]


class Fitting:
    """A marked job with its dataset, and the made-up training script."""

    def __init__(
        self, tmp_path: Path, ledger: InMemoryLedger | None = None, pages: Pages = page
    ) -> None:
        self.building = Building(tmp_path, ledger, pages)
        assert self.building.build() is None
        self.home = self.building.home
        self.script = MadeUpFit()
        self.out = io.StringIO()
        self.ids = CountingIds("f")
        self.clock = FakeClock()

    def parts(self) -> FitParts:
        run = RunParts(
            home=self.home,
            scripts=Path("/made-up/checkout/models/screen"),
            user_home="/made-up/home",
            run_python=self.script,
            clock=self.clock,
        )
        return FitParts(run, self.building.ledger, "5" * 40, self.ids, self.out)

    def fit(self, job: str = JOB) -> Failure | None:
        return asyncio.run(fit_job(job, self.parts()))

    def rows(self) -> list[ScreenFitRow]:
        found = asyncio.run(self.building.ledger.rows())
        assert not isinstance(found, Failure)
        return [row for row in found if isinstance(row, ScreenFitRow)]

    def dataset_id(self) -> str:
        found = asyncio.run(self.building.ledger.rows())
        assert not isinstance(found, Failure)
        (row,) = [r for r in found if isinstance(r, ScreenDatasetRow)]
        return row.body.dataset_id


@pytest.fixture
def fitting(tmp_path: Path) -> Fitting:
    return Fitting(tmp_path)


def test_each_fit_is_kept_under_its_hash_and_its_row_names_it(
    fitting: Fitting,
) -> None:
    assert fitting.fit() is None
    rows = fitting.rows()
    assert [row.body.fit for row in rows] == FITS
    for row in rows:
        kept = fitting.home / "adapters" / row.body.adapter_sha256
        assert weights_hash(kept / "adapter") == row.body.adapter_sha256
        manifest = json.loads((kept / "manifest.json").read_text())
        assert manifest == {
            "base": row.body.base,
            "dataset": fitting.dataset_id(),
            "job": JOB,
            "fit": row.body.fit,
        }
        losses = (kept / "losses.jsonl").read_text()
        assert row.body.last_train_loss_micro == 250_000
        assert row.body.last_valid_loss_micro == 500_000
        assert row.body.peak_memory_mb == 1_500
        assert row.body.settings["fit"] == row.body.fit
        assert len(losses.splitlines()) == 2
    assert [row.body.base for row in rows] == [
        BASES["qwen3-0.6b-base"],
        BASES["qwen3-0.6b-base"],
        BASES["qwen3-1.7b-base"],
        BASES["qwen3-1.7b-base"],
    ]
    said = fitting.out.getvalue().splitlines()
    assert said == [f"{r.body.fit} {r.body.adapter_sha256}" for r in rows]
    assert list((fitting.home / "tmp").iterdir()) == []


def test_a_fit_with_a_row_is_not_fitted_again_and_its_adapter_is_kept(
    fitting: Fitting,
) -> None:
    assert fitting.fit() is None
    kept = {row.body.adapter_sha256 for row in fitting.rows()}
    (fitting.home / "adapters" / ".DS_Store").write_text("made up")
    (fitting.home / "tmp" / ".DS_Store").write_text("made up")
    assert fitting.fit() is None
    assert len(fitting.script.runs) == len(FITS)
    assert len(fitting.rows()) == len(FITS)
    assert {p.name for p in (fitting.home / "adapters").iterdir()} == kept
    assert list((fitting.home / "tmp").iterdir()) == []


def test_what_a_kill_left_is_removed_and_the_fits_with_no_row_run(
    fitting: Fitting,
) -> None:
    fitting.script.code = 9
    assert isinstance(fitting.fit(), Failure)
    left = fitting.home / "adapters" / ".tmp-made-up"
    left.mkdir(parents=True)
    orphan = fitting.home / "adapters" / ("7" * 64)
    orphan.mkdir()
    fitting.script.code = 0
    assert fitting.fit() is None
    kept = {row.body.adapter_sha256 for row in fitting.rows()}
    assert {p.name for p in (fitting.home / "adapters").iterdir()} == kept
    assert list((fitting.home / "tmp").iterdir()) == []


def test_a_fit_with_the_weights_of_another_is_refused(fitting: Fitting) -> None:
    fitting.script.same_weights = True
    failure = fitting.fit()
    assert isinstance(failure, Failure)
    (first,) = fitting.rows()
    assert failure.message == (
        f"The fit {FITS[1]} gave the same weights as the adapter"
        f" {first.body.adapter_sha256}, which another fit's row names."
    )
    adapters = [p.name for p in (fitting.home / "adapters").iterdir()]
    assert adapters == [first.body.adapter_sha256]
    manifest = fitting.home / "adapters" / adapters[0] / "manifest.json"
    assert json.loads(manifest.read_text())["fit"] == FITS[0]


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"code": 4}, "stopped with code 4"),
        ({"train_loss": math.nan}, "a loss is not finite"),
    ],
)
def test_a_fit_that_fails_its_checks_keeps_no_adapter_and_no_row(
    fitting: Fitting, change: dict[str, object], words: str
) -> None:
    # Each check is tested with `screen fit-check`; these two show a
    # refusal stops the fit before its adapter is kept.
    for name, value in change.items():
        setattr(fitting.script, name, value)
    failure = fitting.fit()
    assert isinstance(failure, Failure)
    assert failure.message.startswith(f"The fit {FITS[0]} ")
    assert words in failure.message
    assert fitting.rows() == []
    assert not (fitting.home / "adapters").exists()
    # Its copy of the rows went with it.
    assert list((fitting.home / "tmp").iterdir()) == []


def test_a_dataset_changed_since_its_row_stops_every_fit(fitting: Fitting) -> None:
    folder = fitting.home / "datasets" / fitting.dataset_id()
    (folder / "train.jsonl").write_text("changed\n")
    failure = fitting.fit()
    assert isinstance(failure, Failure)
    assert "has changed" in failure.message
    assert fitting.script.runs == []


def test_a_job_with_no_dataset_is_refused(fitting: Fitting) -> None:
    failure = fitting.fit("screen-other")
    assert isinstance(failure, Failure)
    assert failure.message == "The job screen-other has no mark and dataset to fit."


class RefusesFits(InMemoryLedger):
    """A ledger that refuses every fit row, as on a rule it holds."""

    async def append(self, row: LedgerRow) -> Failure | None:
        if isinstance(row, ScreenFitRow):
            return Failure("invalid_input", "none", "A made-up refusal.", "test")
        return await super().append(row)


def test_a_row_the_ledger_refuses_stops_the_fits_and_prints_none(
    tmp_path: Path,
) -> None:
    fitting = Fitting(tmp_path, RefusesFits())
    failure = fitting.fit()
    assert isinstance(failure, Failure)
    assert failure.message == "A made-up refusal."
    assert len(fitting.script.runs) == 1
    assert fitting.out.getvalue() == ""


def test_a_replaced_job_fits_nothing(fitting: Fitting) -> None:
    building = fitting.building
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
    failure = fitting.fit()
    assert isinstance(failure, Failure)
    assert failure.message == f"The job {JOB} was replaced by screen-newer."
    assert fitting.script.runs == []
