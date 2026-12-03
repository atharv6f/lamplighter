"""The `screen test JOB`: choose a fit on valid, then read the test data once.

It scores every valid result with each fit and each base alone, takes
each one's threshold, and chooses the fit with the highest valid recall.
Only then does it read the test results, score them with the chosen fit
and its base alone, and append the job's one `test` row. It writes
nothing before that row but the server's log, so a kill leaves no trace
but time, and the next run starts again.
"""

import dataclasses
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO, cast

from lamplighter.app.dataset_folder import whole_manifest
from lamplighter.app.screen_bases import kept_bases
from lamplighter.app.training_server import Served, TrainingServer, on_training_port
from lamplighter.core import (
    FitOnValid,
    ResultRow,
    ScoredResult,
    ScreenFit,
    ScreenJob,
    Side,
    Unscored,
    ValidNumbers,
    chosen_fit,
    highest_negatives,
    marked_bases,
    marked_job,
    numbers_of_test,
    pass_mark_met,
    scored_results,
    valid_numbers,
)
from lamplighter.ports import (
    Clock,
    ExperimentLedger,
    Failure,
    IdSource,
    JsonObject,
    LedgerRow,
    Screen,
    ScreenDatasetRow,
    ScreenFitBody,
    ScreenFitRow,
    ScreenMarkRow,
    ScreenTestBody,
    ScreenTestRow,
    screen_test_refused,
    utc_text,
)

_SOURCE = "screen test"
# How many of each screen's highest valid negatives are printed.
SHOWN_NEGATIVES = 10


@dataclass(frozen=True, slots=True)
class ScreenTestParts:
    """What the test takes: the screen's folder, its server, and the ledger.

    `revision` is the checkout's code revision, which the row names.
    """

    home: Path
    server: TrainingServer
    ledger: ExperimentLedger
    revision: str
    clock: Clock
    ids: IdSource
    out: TextIO


@dataclass(frozen=True, slots=True)
class _Screened:
    # One screen the test scores: a fit, or a base alone. `size` is its
    # base's bytes and `rate` its learning rate, which break a tie of
    # valid recall.
    name: str
    served: Served
    size: int
    rate: int


@dataclass(frozen=True, slots=True)
class _OnValid:
    # One screen's scores on the valid results, and its numbers there.
    scored: tuple[ScoredResult, ...]
    numbers: ValidNumbers


@dataclass(frozen=True, slots=True)
class _Plan:
    # The job's values, its dataset's folder, its fits, and each base alone
    # by its weights' hash.
    job: ScreenJob
    folder: Path
    fits: tuple[_Screened, ...]
    bases: dict[str, _Screened]


async def run_screen_test(job_name: str, parts: ScreenTestParts) -> Failure | None:
    """Choose the job's fit on valid, score the test data once, and append the row."""
    plan = await _planned(job_name, parts)
    if isinstance(plan, Failure):
        return plan
    valid = _results(plan.folder / "valid_results.jsonl")
    on_valid: dict[str, _OnValid] = {}
    for screened in (*plan.fits, *plan.bases.values()):
        scored = await _scored(screened, valid, "valid", parts)
        if isinstance(scored, Failure):
            return scored
        found = _OnValid(scored[0], valid_numbers(scored[0], plan.job))
        on_valid[screened.name] = found
        _print_valid(screened.name, found, parts.out)
    name = chosen_fit(
        [
            FitOnValid(
                fit.name, on_valid[fit.name].numbers.recall_ppm, fit.size, fit.rate
            )
            for fit in plan.fits
        ]
    )
    chosen = next(fit for fit in plan.fits if fit.name == name)
    print(f"Chosen on valid: {chosen.name}.", file=parts.out)
    # Asked again just before the test data is read, so it is read only
    # when the book would take its row.
    allowed = await _allowed(job_name, parts)
    if isinstance(allowed, Failure):
        return allowed
    return await _tested(job_name, plan, chosen, on_valid, parts)


async def _tested(
    job_name: str,
    plan: _Plan,
    chosen: _Screened,
    on_valid: dict[str, _OnValid],
    parts: ScreenTestParts,
) -> Failure | None:
    test = _results(plan.folder / "test_results.jsonl")
    fit_test = await _scored(chosen, test, "test", parts)
    if isinstance(fit_test, Failure):
        return fit_test
    base = plan.bases[chosen.served.weights_sha256]
    base_test = await _scored(base, test, "test", parts)
    if isinstance(base_test, Failure):
        return base_test
    scored, seconds = fit_test
    count = sum(len(result.windows) for result in scored)
    # Rounded up, so the time a window is never shown below what it took.
    ms_per_window = math.ceil(seconds * 1000 / count)
    numbers = numbers_of_test(
        Side(on_valid[chosen.name].scored, scored),
        Side(on_valid[base.name].scored, base_test[0]),
        ms_per_window,
        plan.job,
    )
    met = pass_mark_met(numbers, plan.job.pass_mark)
    adapter = chosen.served.adapter_sha256
    assert adapter is not None, "every fit is served with its adapter"
    body = ScreenTestBody(
        chosen=chosen.name,
        valid={
            name: cast(JsonObject, dataclasses.asdict(found.numbers))
            for name, found in on_valid.items()
        },
        threshold_ppm=numbers.threshold_ppm,
        numbers=cast(JsonObject, dataclasses.asdict(numbers)),
        pass_mark_met=met,
        adapter_sha256=adapter,
        weights_sha256=chosen.served.weights_sha256,
        yes_token_id=chosen.served.yes_token_id,
    )
    appended = await parts.ledger.append(_row(job_name, body, parts))
    if appended is not None:
        return appended
    print(json.dumps(body.numbers, indent=2, sort_keys=True), file=parts.out)
    print(f"The pass mark is {'met' if met else 'not met'}.", file=parts.out)
    return None


async def _planned(job_name: str, parts: ScreenTestParts) -> _Plan | Failure:
    rows = await parts.ledger.rows()
    if isinstance(rows, Failure):
        return rows
    refused = screen_test_refused(rows, job_name)
    if refused is not None:
        return refused
    mark = _job_row(rows, job_name, ScreenMarkRow)
    dataset = _job_row(rows, job_name, ScreenDatasetRow)
    job = marked_job(mark.body.job)
    if isinstance(job, Failure):
        return job
    folder = parts.home / "datasets" / dataset.body.dataset_id
    whole = whole_manifest(folder)
    if isinstance(whole, Failure):
        return whole
    bases = _bases_alone(marked_bases(mark.body.job), parts.home)
    if isinstance(bases, Failure):
        return bases
    fitted = {
        r.body.fit: r.body
        for r in rows
        if isinstance(r, ScreenFitRow) and r.experiment == job_name
    }
    fits = tuple(_fit_screen(fit, fitted[fit.name], bases) for fit in job.fits)
    return _Plan(job, folder, fits, bases)


def _fit_screen(
    fit: ScreenFit, row: ScreenFitBody, bases: dict[str, _Screened]
) -> _Screened:
    # A fit's row names its base by hash, which the mark pins.
    base = bases[row.base]
    served = Served(row.base, row.adapter_sha256, base.served.yes_token_id)
    return _Screened(fit.name, served, base.size, fit.learning_rate_ppm)


def _bases_alone(named: dict[str, str], home: Path) -> dict[str, _Screened] | Failure:
    # Each base the mark pins, kept under its hash, as a screen alone.
    kept = kept_bases(home)
    if isinstance(kept, Failure):
        return kept
    by_hash = {base.weights_sha256: base for base in kept}
    bases: dict[str, _Screened] = {}
    for name, weights in sorted(named.items()):
        base = by_hash.get(weights)
        if base is None:
            return _refused(f"The base {name}, {weights}, is not kept.")
        served = Served(weights, None, base.yes_token_id)
        size = _bytes(home / "bases" / weights)
        bases[weights] = _Screened(f"{name} alone", served, size, 0)
    return bases


async def _allowed(job_name: str, parts: ScreenTestParts) -> Failure | None:
    rows = await parts.ledger.rows()
    if isinstance(rows, Failure):
        return rows
    return screen_test_refused(rows, job_name)


async def _scored(
    screened: _Screened,
    results: Sequence[ResultRow],
    split: str,
    parts: ScreenTestParts,
) -> tuple[tuple[ScoredResult, ...], float] | Failure:
    async def score(
        screen: Screen,
    ) -> tuple[tuple[ScoredResult, ...] | Unscored, float]:
        started = parts.clock.monotonic()
        found = await scored_results(screen, results)
        return found, parts.clock.monotonic() - started

    ran = await on_training_port(screened.served, parts.server, parts.clock, score)
    if isinstance(ran, Failure):
        return ran
    found, seconds = ran
    if isinstance(found, Unscored):
        return Failure(
            "unavailable",
            "none",
            f"{found.windows:,} windows of the {split} results got no score on"
            f" {screened.name}, so no row was written: {found.failure.message}",
            _SOURCE,
        )
    return found, seconds


def _print_valid(name: str, found: _OnValid, out: TextIO) -> None:
    numbers = found.numbers
    print(
        f"{name}: threshold {numbers.threshold_ppm:,} ppm, valid recall"
        f" {numbers.recall_ppm:,} ppm, {numbers.false_warning_carriers:,}"
        " false-warning carriers.",
        file=out,
    )
    # Keys and scores, no text: a mislabelled carrier shows here.
    for carrier, score in highest_negatives(found.scored, SHOWN_NEGATIVES):
        print(f"  {score:>9,}  {carrier}", file=out)


def _results(path: Path) -> list[ResultRow]:
    # The folder was checked whole against its id, and the screen's lock
    # keeps it so, so every line is a result as the build wrote it.
    lines = path.read_text("utf-8").splitlines()
    return [ResultRow(**cast(dict[str, Any], json.loads(line))) for line in lines]


def _bytes(folder: Path) -> int:
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


def _job_row[R: LedgerRow](
    rows: Sequence[LedgerRow], job_name: str, kind: type[R]
) -> R:
    # The book took the test's check, so the job has each of these rows.
    return next(r for r in rows if isinstance(r, kind) and r.experiment == job_name)


def _row(job_name: str, body: ScreenTestBody, parts: ScreenTestParts) -> ScreenTestRow:
    return ScreenTestRow(
        kind="screen_test",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        experiment=job_name,
        config_ids=(),
        code_revision=parts.revision,
        body=body,
    )


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
