"""The `screen mark`: fix a job's values in the ledger before its data is built."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.screen_bases import kept_bases
from lamplighter.app.screen_files import read_families, read_job_file
from lamplighter.core import check_job, mark_values
from lamplighter.ports import (
    Clock,
    ExperimentLedger,
    Failure,
    IdSource,
    ScreenMarkBody,
    ScreenMarkRow,
    utc_text,
)

_SOURCE = "screen mark"
JOB_FILE = Path("bench") / "screen" / "job.toml"
FAMILIES = Path("bench") / "screen" / "families"


@dataclass(frozen=True, slots=True)
class MarkRequest:
    """The job to mark, by its name, and the job it replaces with why, or empty."""

    job: str
    replaces: str
    why: str


@dataclass(frozen=True, slots=True)
class MarkParts:
    """What a mark reads and writes: the checkout, the screen's folder and the ledger.

    `revision` is the checkout's code revision, which the row names.
    """

    repo: Path
    home: Path
    ledger: ExperimentLedger
    revision: str
    clock: Clock
    ids: IdSource


async def mark_job(request: MarkRequest, parts: MarkParts) -> Failure | None:
    """Check the job file against this Mac, then append its mark row.

    The job must name bases kept here, one folder each, and the outside
    file it names must be here, so a job is never marked that its data
    could not be built from.
    """
    found = read_job_file(parts.repo / JOB_FILE)
    if isinstance(found, Failure):
        return found
    families = read_families(parts.repo / FAMILIES)
    if isinstance(families, Failure):
        return families
    bases = _bases_by_name(parts.home)
    if isinstance(bases, Failure):
        return bases
    outside = frozenset(path.stem for path in (parts.home / "outside").glob("*.jsonl"))
    refused = check_job(found.job, families, bases, outside)
    if refused is not None:
        return refused
    row = ScreenMarkRow(
        kind="screen_mark",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        experiment=request.job,
        config_ids=(),
        code_revision=parts.revision,
        body=ScreenMarkBody(
            job=mark_values(found.job, found.sha256, families, bases),
            replaces=request.replaces,
            why=request.why,
        ),
    )
    return await parts.ledger.append(row)


def _bases_by_name(home: Path) -> dict[str, str] | Failure:
    # Two folders under one name would leave the mark's choice to chance.
    bases = kept_bases(home)
    if isinstance(bases, Failure):
        return bases
    names = Counter(base.name for base in bases)
    twice = sorted(name for name, count in names.items() if count > 1)
    if twice:
        return Failure(
            kind="conflict",
            effect="none",
            message=f"Two bases here are named {twice[0]}. Keep one of them.",
            source=_SOURCE,
        )
    return {base.name: base.weights_sha256 for base in bases}
