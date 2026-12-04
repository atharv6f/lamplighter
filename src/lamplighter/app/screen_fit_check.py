"""The `screen fit-check DIR`: one fit on a made-up dataset, to time it and repeat it.

It trains the job file's first fit on the dataset folder given, in
`tmp/`, and prints the adapter's hash, the rows dropped and the time
per row. It appends no row and keeps nothing: its folder is removed
whether the fit passes or not.
"""

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.app.screen_bases import kept_bases
from lamplighter.app.screen_files import read_job_file
from lamplighter.app.screen_fit_run import RunParts, adapter_folder, run_fit
from lamplighter.ports import Failure

_SOURCE = "screen fit-check"


@dataclass(frozen=True, slots=True)
class CheckParts:
    """What a check takes: what a fit runs with, the job file, and where to print."""

    run: RunParts
    job_file: Path
    out: TextIO


def fit_check(dataset: Path, parts: CheckParts) -> Failure | None:
    """Train the job file's first fit on `dataset`, print what it gave, keep nothing."""
    read = read_job_file(parts.job_file)
    if isinstance(read, Failure):
        return read
    job = read.job
    fit = job.fits[0]
    bases = kept_bases(parts.run.home)
    if isinstance(bases, Failure):
        return bases
    base = next((b for b in bases if b.name == fit.base), None)
    if base is None:
        return _refused(f"No base named {fit.base} is on this Mac.")
    work = parts.run.home / "tmp" / "fit-check"
    shutil.rmtree(work, ignore_errors=True)
    try:
        ran = run_fit(work, job, fit, base.weights_sha256, dataset, parts.run)
        if isinstance(ran, Failure):
            return ran
        found = adapter_folder(work / "adapter", job.lora, work / "kept")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if isinstance(found, Failure):
        return found
    rows = ran.counts.iters * job.training.batch
    print(f"Adapter: {found}", file=parts.out)
    print(f"Rows dropped as too long: {ran.counts.dropped_long:,}", file=parts.out)
    print(f"Time per row trained: {ran.ms / rows:,.0f} ms, of {rows:,}", file=parts.out)
    return None


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
