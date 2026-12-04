"""The `screen fit JOB`: train each of the job's fits that has no row, one at a time.

Each fit runs in a folder of `tmp/`, and its adapter is kept under its
hash only once the run, its counts and its losses pass. A kill leaves a
folder in `tmp/` or an adapter no row names; the next `screen fit`
removes both and fits again. A training a kill left running holds the
screen's lock, so the next fit waits for it to end.
"""

import hashlib
import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.adapters import flush_folder, write_flushed
from lamplighter.app.dataset_folder import whole_manifest
from lamplighter.app.leftovers import remove_leftovers
from lamplighter.app.screen_fit_run import RanFit, RunParts, adapter_folder, run_fit
from lamplighter.core import (
    ScreenFit,
    ScreenJob,
    fit_settings,
    marked_bases,
    marked_job,
)
from lamplighter.ports import (
    ExperimentLedger,
    Failure,
    IdSource,
    LedgerRow,
    ScreenDatasetRow,
    ScreenFitBody,
    ScreenFitRow,
    ScreenMarkRow,
    canonical_json,
    replaced_by,
    utc_text,
)

_SOURCE = "screen fit"


@dataclass(frozen=True, slots=True)
class FitParts:
    """What a fit takes: what it runs with, and the ledger its rows go to.

    `revision` is the checkout's code revision, which each row names.
    """

    run: RunParts
    ledger: ExperimentLedger
    revision: str
    ids: IdSource
    out: TextIO


@dataclass(frozen=True, slots=True)
class _Fitting:
    # One fit's inputs: the job's name and values, the base, the dataset.
    job_name: str
    job: ScreenJob
    fit: ScreenFit
    base: str
    dataset_id: str


async def fit_job(job_name: str, parts: FitParts) -> Failure | None:
    """Run every fit of the job's mark that has no row, and append each row.

    The bases are the mark's, by hash, and the dataset is its row's,
    checked whole against its id before any fit starts.
    """
    rows = await parts.ledger.rows()
    if isinstance(rows, Failure):
        return rows
    found = _marked(rows, job_name)
    if isinstance(found, Failure):
        return found
    mark, dataset = found
    job = marked_job(mark.body.job)
    if isinstance(job, Failure):
        return job
    named = {r.body.adapter_sha256 for r in rows if isinstance(r, ScreenFitRow)}
    # The screen's lock is held, so what no row names was left by a kill.
    remove_leftovers(parts.run.home / "tmp", ())
    remove_leftovers(parts.run.home / "adapters", named)
    whole = whole_manifest(parts.run.home / "datasets" / dataset.body.dataset_id)
    if isinstance(whole, Failure):
        return whole
    done = {
        r.body.fit
        for r in rows
        if isinstance(r, ScreenFitRow) and r.experiment == job_name
    }
    bases = marked_bases(mark.body.job)
    for fit in (f for f in job.fits if f.name not in done):
        fitting = _Fitting(job_name, job, fit, bases[fit.base], dataset.body.dataset_id)
        row = _fitted(fitting, parts)
        if isinstance(row, Failure):
            return row
        appended = await parts.ledger.append(row)
        if appended is not None:
            return appended
        print(f"{fit.name} {row.body.adapter_sha256}", file=parts.out)
    return None


def _marked(
    rows: Sequence[LedgerRow], job: str
) -> tuple[ScreenMarkRow, ScreenDatasetRow] | Failure:
    mark = next(
        (r for r in rows if isinstance(r, ScreenMarkRow) and r.experiment == job), None
    )
    dataset = next(
        (r for r in rows if isinstance(r, ScreenDatasetRow) and r.experiment == job),
        None,
    )
    if mark is None or dataset is None:
        return _refused(f"The job {job} has no mark and dataset to fit.")
    replacing = replaced_by(rows, job)
    if replacing is not None:
        return _refused(f"The job {job} was replaced by {replacing}.")
    return mark, dataset


def _fitted(fitting: _Fitting, parts: FitParts) -> ScreenFitRow | Failure:
    home = parts.run.home
    work = home / "tmp" / f"fit-{fitting.fit.name}"
    # The folder holds a copy of the dataset's rows, so it goes whether
    # the fit passes or not, as the dataset may be swept away later.
    try:
        ran = run_fit(
            work,
            fitting.job,
            fitting.fit,
            fitting.base,
            home / "datasets" / fitting.dataset_id,
            parts.run,
        )
        if isinstance(ran, Failure):
            return ran
        adapter = _kept_adapter(work / "adapter", fitting, ran, home / "adapters")
    finally:
        if work.exists():
            shutil.rmtree(work)
    if isinstance(adapter, Failure):
        return adapter
    return _fit_row(fitting, adapter, ran, parts)


def _kept_adapter(
    trained: Path, fitting: _Fitting, ran: RanFit, adapters: Path
) -> str | Failure:
    # Made whole under a name no row names, then renamed to its hash.
    making = adapters / f".tmp-{fitting.fit.name}"
    found = adapter_folder(trained, fitting.job.lora, making / "adapter")
    if isinstance(found, Failure):
        return found
    manifest = {
        "base": fitting.base,
        "dataset": fitting.dataset_id,
        "job": fitting.job_name,
        "fit": fitting.fit.name,
    }
    write_flushed(making / "manifest.json", (canonical_json(manifest) + "\n").encode())
    write_flushed(making / "losses.jsonl", ran.losses_text.encode("utf-8"))
    flush_folder(making)
    kept = adapters / found
    if kept.exists():
        # Only a row names a kept folder now, so another fit gave these
        # very weights: as when a training changed nothing.
        shutil.rmtree(making)
        return _refused(
            f"The fit {fitting.fit.name} gave the same weights as the adapter"
            f" {found}, which another fit's row names."
        )
    os.rename(making, kept)
    flush_folder(adapters)
    return found


def _fit_row(
    fitting: _Fitting, adapter: str, ran: RanFit, parts: FitParts
) -> ScreenFitRow:
    losses = ran.losses
    return ScreenFitRow(
        kind="screen_fit",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.run.clock.now()),
        experiment=fitting.job_name,
        config_ids=(),
        code_revision=parts.revision,
        body=ScreenFitBody(
            fit=fitting.fit.name,
            base=fitting.base,
            adapter_sha256=adapter,
            settings=fit_settings(fitting.job, fitting.fit),
            rows=ran.counts.train,
            dropped_long=ran.counts.dropped_long,
            losses_sha256=hashlib.sha256(ran.losses_text.encode("utf-8")).hexdigest(),
            last_train_loss_micro=losses.last_train_loss_micro,
            last_valid_loss_micro=losses.last_valid_loss_micro,
            trained_tokens=losses.trained_tokens,
            ms=ran.ms,
            peak_memory_mb=losses.peak_memory_mb,
        ),
    )


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
