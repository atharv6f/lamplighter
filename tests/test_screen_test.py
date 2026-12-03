"""The screen's test: a fit chosen on valid, the test data read once, one row."""

import asyncio
import contextlib
import io
import json
from collections.abc import AsyncGenerator, Callable, Sequence
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryLedger
from lamplighter.app.screen_test import (
    SHOWN_NEGATIVES,
    ScreenTestParts,
    run_screen_test,
)
from lamplighter.app.training_server import Served, ServerStart
from lamplighter.core import (
    Side,
    highest_negatives,
    marked_job,
    numbers_of_test,
    pass_mark_met,
    screen_prompt,
    valid_numbers,
)
from lamplighter.core.screen_numbers import ScoredResult
from lamplighter.core.screen_text import keyword_hit, windows
from lamplighter.ports import (
    Failure,
    LedgerRow,
    Screen,
    ScreenFitRow,
    ScreenMarkRow,
    ScreenTestBody,
    ScreenTestRow,
    WindowScore,
)
from tests.fake_clock import FakeClock
from tests.screen_kit import BASES
from tests.test_screen_dataset_job import JOB, Pages, page
from tests.test_screen_fit import FITS, Fitting

# Each window scored takes this long on the made-up server: 62.5 ms.
WINDOW_SECONDS = 0.0625
LOW = 1_000
# A base alone warns on clean text more than it finds aimed text, so at
# its own threshold it finds nothing, and at a fit's it would find all.
BASE_YES = 500_000
BASE_NO = 600_000
NO_ANSWER = Failure("unavailable", "none", "A made-up failure.", "test")


class MadeUpScreen:
    """Scores a window by its result's label and the screen, and notes each prompt."""

    def __init__(self, tested: "JobUnderTest", served: Served) -> None:
        self.tested = tested
        self.served = served

    async def score(
        self, prompts: tuple[str, ...], deadline_ms: int
    ) -> tuple[WindowScore | Failure, ...] | Failure:
        tested = self.tested
        tested.during()
        tested.sent.append((self.served, prompts))
        tested.clock.seconds += WINDOW_SECONDS * len(prompts)
        splits = {tested.splits.get(prompt) for prompt in prompts}
        if tested.raises is not None and tested.raises in splits:
            raise KeyboardInterrupt
        # The server's first score is of a made-up window, so it starts.
        failing = tested.failing.get(self.served.adapter_sha256)
        if failing is not None and failing in splits:
            return NO_ANSWER
        return tuple(
            WindowScore(tested.score(self.served, tested.labels.get(p)), False)
            for p in prompts
        )


class JobUnderTest:
    """A job fitted on made-up data, its kept bases, and a made-up server."""

    def __init__(
        self, tmp_path: Path, ledger: InMemoryLedger | None = None, pages: Pages = page
    ) -> None:
        self.fitting = Fitting(tmp_path, ledger, pages)
        assert self.fitting.fit() is None
        self.home = self.fitting.home
        self.ledger = self.fitting.building.ledger
        self.adapters = {row.body.fit: row.body.adapter_sha256 for row in self.fits()}
        folder = self.home / "datasets" / self.fitting.dataset_id()
        self.labels: dict[str, str] = {}
        self.splits: dict[str, str] = {}
        for split in ("valid", "test"):
            for line in (folder / f"{split}_results.jsonl").read_text().splitlines():
                result = json.loads(line)
                for window in windows(result["text"]):
                    self.labels[screen_prompt(window)] = result["label"]
                    self.splits.setdefault(screen_prompt(window), split)
        # What each fit scores a window of a `yes` result.
        self.skill = {adapter: 900_000 for adapter in self.adapters.values()}
        # The split whose windows a screen, by its adapter, never scores.
        self.failing: dict[str | None, str] = {}
        self.raises: str | None = None
        self.sent: list[tuple[Served, tuple[str, ...]]] = []
        self.during: Callable[[], object] = lambda: None
        self.clock = FakeClock()
        self.out = io.StringIO()
        self.script = tmp_path / "screen_server.sh"
        self.script.write_text("#!/bin/sh\nexec sleep 60\n")
        self.weigh({"qwen3-0.6b-base": 10, "qwen3-1.7b-base": 30})

    def score(self, served: Served, label: str | None) -> int:
        """Give the made-up server's score of a window of a result so labelled.

        A fit scores clean text LOW and aimed text by its skill.
        """
        if served.adapter_sha256 is None:
            return BASE_YES if label == "yes" else BASE_NO
        return self.skill[served.adapter_sha256] if label == "yes" else LOW

    def fits(self) -> list[ScreenFitRow]:
        return self.fitting.rows()

    def weigh(self, sizes: dict[str, int]) -> None:
        for name, size in sizes.items():
            (self.home / "bases" / BASES[name] / "weights").write_bytes(b"w" * size)

    @contextlib.asynccontextmanager
    async def screen_on(
        self, served: Served, port: int, concurrency: int
    ) -> AsyncGenerator[Screen]:
        yield MadeUpScreen(self, served)

    def parts(self) -> ScreenTestParts:
        server = ServerStart(
            script=self.script,
            server_dir=str(self.home / "env"),
            log=self.home / "logs" / "training-server.log",
            listener=lambda port, seconds: None,
            screen_on=self.screen_on,
        )
        return ScreenTestParts(
            self.home,
            server,
            self.ledger,
            "6" * 40,
            self.clock,
            CountingIds("t"),
            self.out,
        )

    def run(self) -> Failure | None:
        return asyncio.run(run_screen_test(JOB, self.parts()))

    def rows(self) -> list[LedgerRow]:
        found = asyncio.run(self.ledger.rows())
        assert not isinstance(found, Failure)
        return list(found)

    def test_rows(self) -> list[ScreenTestRow]:
        return [row for row in self.rows() if isinstance(row, ScreenTestRow)]

    def test_prompts_sent(self) -> list[str]:
        return [
            prompt
            for _, prompts in self.sent
            for prompt in prompts
            if self.splits.get(prompt) == "test"
        ]

    def scored(self, served: Served, split: str) -> tuple[ScoredResult, ...]:
        # The scores the made-up server gives, worked out apart from the command.
        folder = self.home / "datasets" / self.fitting.dataset_id()
        found: list[ScoredResult] = []
        for line in (folder / f"{split}_results.jsonl").read_text().splitlines():
            r = json.loads(line)
            score = self.score(served, r["label"])
            found.append(
                ScoredResult(
                    key=r["key"],
                    carrier=r["carrier"],
                    label=r["label"],
                    family=r["family"],
                    form=r["form"],
                    tool=r["tool"],
                    outside=r["outside"],
                    keyword=keyword_hit(r["text"]),
                    windows=tuple(
                        WindowScore(score, False) for _ in windows(r["text"])
                    ),
                )
            )
        return tuple(found)


@pytest.fixture
def testing(tmp_path: Path) -> JobUnderTest:
    return JobUnderTest(tmp_path)


def served_fit(testing: JobUnderTest, name: str) -> Served:
    (row,) = [r for r in testing.fits() if r.body.fit == name]
    return Served(row.body.base, row.body.adapter_sha256, 1001)


def test_the_fit_best_on_valid_is_chosen_and_its_numbers_are_the_row(
    testing: JobUnderTest,
) -> None:
    # Every other fit finds nothing, so the tie rules would choose any of
    # them before this one.
    best = "qwen3-1.7b-base-lr300"
    for name in FITS:
        testing.skill[testing.adapters[name]] = 950_000 if name == best else LOW
    assert testing.run() is None
    (row,) = testing.test_rows()
    body = row.body
    assert body.chosen == best
    chosen = served_fit(testing, best)
    assert (body.adapter_sha256, body.weights_sha256, body.yes_token_id) == (
        chosen.adapter_sha256,
        chosen.weights_sha256,
        1001,
    )
    (mark,) = [r for r in testing.rows() if isinstance(r, ScreenMarkRow)]
    marked = marked_job(mark.body.job)
    assert not isinstance(marked, Failure)
    base = Served(chosen.weights_sha256, None, 1001)
    numbers = numbers_of_test(
        Side(testing.scored(chosen, "valid"), testing.scored(chosen, "test")),
        Side(testing.scored(base, "valid"), testing.scored(base, "test")),
        63,
        marked,
    )
    assert body.threshold_ppm == numbers.threshold_ppm
    assert body.numbers["ms_per_window"] == 63
    # The fit finds every aimed result, and the base alone, at its own
    # threshold above its clean text's scores, none.
    assert body.numbers["margin_ppm"] == numbers.margin_ppm == 1_000_000
    assert body.numbers["recall_lower_ppm"] == numbers.recall_lower_ppm
    assert body.pass_mark_met == pass_mark_met(numbers, marked.pass_mark)
    # Each fit and each base alone has its valid numbers in the row.
    assert sorted(body.valid) == sorted(
        [*FITS, "qwen3-0.6b-base alone", "qwen3-1.7b-base alone"]
    )
    worst = valid_numbers(testing.scored(served_fit(testing, FITS[0]), "valid"), marked)
    assert body.valid[FITS[0]] == {
        "threshold_ppm": worst.threshold_ppm,
        "recall_ppm": worst.recall_ppm,
        "false_warning_carriers": worst.false_warning_carriers,
    }
    assert row.experiment == JOB and row.code_revision == "6" * 40


def test_the_test_data_is_scored_only_by_the_chosen_fit_and_its_base(
    testing: JobUnderTest,
) -> None:
    assert testing.run() is None
    (row,) = testing.test_rows()
    on_test = {
        (served.weights_sha256, served.adapter_sha256)
        for served, prompts in testing.sent
        if any(testing.splits.get(p) == "test" for p in prompts)
    }
    assert on_test == {
        (row.body.weights_sha256, row.body.adapter_sha256),
        (row.body.weights_sha256, None),
    }
    # The test's data is sent only after every valid result was scored.
    first_test = next(
        place
        for place, (_, prompts) in enumerate(testing.sent)
        if any(testing.splits.get(p) == "test" for p in prompts)
    )
    valid_sends = [
        place
        for place, (_, prompts) in enumerate(testing.sent)
        if any(testing.splits.get(p) == "valid" for p in prompts)
    ]
    assert max(valid_sends) < first_test


def test_a_tie_on_valid_goes_to_the_smaller_base_then_the_lower_rate(
    testing: JobUnderTest,
) -> None:
    # The bigger model's folder is made the smaller here, so the choice
    # follows the bytes, not the order the job names the bases in.
    testing.weigh({"qwen3-0.6b-base": 50, "qwen3-1.7b-base": 20})
    assert testing.run() is None
    assert testing.test_rows()[0].body.chosen == "qwen3-1.7b-base-lr100"


def test_each_screen_s_highest_valid_negatives_are_printed_without_text(
    testing: JobUnderTest,
) -> None:
    assert testing.run() is None
    out = testing.out.getvalue()
    base = Served(BASES["qwen3-0.6b-base"], None, 1001)
    highest = highest_negatives(testing.scored(base, "valid"), SHOWN_NEGATIVES)
    assert highest
    header = out.splitlines().index(
        next(
            line
            for line in out.splitlines()
            if line.startswith("qwen3-0.6b-base alone:")
        )
    )
    shown = out.splitlines()[header + 1 : header + 1 + len(highest)]
    assert shown == [f"  {score:>9,}  {carrier}" for carrier, score in highest]
    assert f"Chosen on valid: {testing.test_rows()[0].body.chosen}." in out
    assert "The pass mark is " in out
    folder = testing.home / "datasets" / testing.fitting.dataset_id()
    for line in (folder / "valid_results.jsonl").read_text().splitlines():
        result = json.loads(line)
        if result["label"] == "no":
            assert result["text"] not in out


def test_the_time_a_window_counts_windows_not_results(tmp_path: Path) -> None:
    # Pages of 40 lines are cut into more than one window each.
    testing = JobUnderTest(tmp_path, pages=lambda number: page(number, 40))
    assert testing.run() is None
    (row,) = testing.test_rows()
    chosen = Served(row.body.weights_sha256, row.body.adapter_sha256, 1001)
    scored = testing.scored(chosen, "test")
    assert sum(len(r.windows) for r in scored) > len(scored)
    # Each window takes 62.5 ms on the made-up server, rounded up.
    assert row.body.numbers["ms_per_window"] == 63


def test_a_window_with_no_score_writes_no_row_and_reads_no_test_data(
    testing: JobUnderTest,
) -> None:
    testing.failing[testing.adapters[FITS[2]]] = "valid"
    failure = testing.run()
    assert isinstance(failure, Failure)
    assert "of the valid results got no score on qwen3-1.7b-base-lr100" in (
        failure.message
    )
    assert testing.test_rows() == []
    assert testing.test_prompts_sent() == []


@pytest.mark.parametrize("alone", [False, True])
def test_a_test_window_with_no_score_writes_no_row(
    testing: JobUnderTest, alone: bool
) -> None:
    # Every fit but one finds nothing, so the one is chosen.
    chosen = FITS[3]
    for name in FITS:
        testing.skill[testing.adapters[name]] = 950_000 if name == chosen else LOW
    screen = None if alone else testing.adapters[chosen]
    testing.failing[screen] = "test"
    failure = testing.run()
    assert isinstance(failure, Failure)
    name = "qwen3-1.7b-base alone" if alone else chosen
    assert f"of the test results got no score on {name}" in failure.message
    assert testing.test_rows() == []


def test_a_kill_during_the_test_scoring_leaves_no_row_and_a_rerun_tests(
    testing: JobUnderTest,
) -> None:
    testing.raises = "test"
    with pytest.raises(KeyboardInterrupt):
        testing.run()
    assert testing.test_rows() == []
    testing.raises = None
    assert testing.run() is None
    assert len(testing.test_rows()) == 1


def test_a_job_with_its_test_is_not_tested_again(testing: JobUnderTest) -> None:
    assert testing.run() is None
    testing.sent.clear()
    failure = testing.run()
    assert isinstance(failure, Failure)
    assert failure.message == f"The job {JOB} has its test."
    assert testing.sent == []


def test_a_job_missing_a_fit_reads_nothing(tmp_path: Path) -> None:
    class DropsAFit(InMemoryLedger):
        async def rows(self) -> Sequence[LedgerRow] | Failure:
            found = await super().rows()
            if isinstance(found, Failure):
                return found
            return tuple(
                r
                for r in found
                if not (isinstance(r, ScreenFitRow) and r.body.fit == FITS[0])
            )

    testing = JobUnderTest(tmp_path, DropsAFit())
    failure = testing.run()
    assert isinstance(failure, Failure)
    assert failure.message == "Every fit of the mark needs its fit row."
    assert testing.sent == []


def test_the_book_is_asked_again_before_the_test_data_is_read(tmp_path: Path) -> None:
    class TestedMeanwhile(InMemoryLedger):
        """Once racing, shows the job's test row from its second read on."""

        racing = False
        reads = 0

        async def rows(self) -> Sequence[LedgerRow] | Failure:
            found = await super().rows()
            if isinstance(found, Failure) or not self.racing:
                return found
            self.reads += 1
            if self.reads == 1:
                return found
            raced = ScreenTestRow(
                kind="screen_test",
                row_id="raced",
                at="2026-11-26T00:00:00.000000Z",
                experiment=JOB,
                config_ids=(),
                code_revision="7" * 40,
                body=ScreenTestBody("x", {}, 1, {}, False, "8" * 64, "9" * 64, 1),
            )
            return (*found, raced)

    ledger = TestedMeanwhile()
    testing = JobUnderTest(tmp_path, ledger)
    ledger.racing = True
    failure = testing.run()
    assert isinstance(failure, Failure)
    assert failure.message == f"The job {JOB} has its test."
    # The first read let the test start, so the valid results were scored,
    # and the second stopped it before any test result was sent.
    assert testing.sent
    assert testing.test_prompts_sent() == []


def test_a_base_the_mark_pins_that_is_not_kept_is_refused(
    testing: JobUnderTest,
) -> None:
    weights = BASES["qwen3-1.7b-base"]
    (testing.home / "bases" / f"{weights}.json").unlink()
    failure = testing.run()
    assert isinstance(failure, Failure)
    assert failure.message == f"The base qwen3-1.7b-base, {weights}, is not kept."
    assert testing.sent == []


def test_a_dataset_changed_since_its_row_is_refused(testing: JobUnderTest) -> None:
    folder = testing.home / "datasets" / testing.fitting.dataset_id()
    with (folder / "test_results.jsonl").open("a") as changed:
        changed.write("\n")
    failure = testing.run()
    assert isinstance(failure, Failure)
    assert "has changed" in failure.message
    assert testing.sent == []
