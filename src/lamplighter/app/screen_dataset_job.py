"""The `screen dataset JOB`: build the job's dataset by its mark, and append its row."""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

from lamplighter.app.dataset_folder import whole_manifest, write_dataset
from lamplighter.app.leftovers import remove_leftovers
from lamplighter.app.screen_files import read_families
from lamplighter.app.screen_inputs import InputSources, gather_inputs
from lamplighter.app.screen_mark import FAMILIES
from lamplighter.core import (
    Built,
    DatasetInputs,
    ScreenFamily,
    ScreenJob,
    SecretAfterScrub,
    TooFewFamilies,
    TooFewOutside,
    TooSmall,
    build_dataset,
    marked_families,
    marked_job,
    read_outside,
)
from lamplighter.ports import (
    Clock,
    Failure,
    FamilyRead,
    IdSource,
    JsonObject,
    LedgerRow,
    ScreenDatasetBody,
    ScreenDatasetRow,
    ScreenMarkRow,
    replaced_by,
    utc_text,
)

_SOURCE = "screen dataset"


@dataclass(frozen=True, slots=True)
class DatasetParts:
    """What a build reads and writes.

    `sources` are the gatherer's, its ledger the one the row goes to.
    `repo` holds the families, `home` is the screen's folder,
    `revision` the checkout's code revision, and `store` the folder of the
    store the sources read.
    """

    sources: InputSources
    repo: Path
    home: Path
    revision: str
    store: str
    clock: Clock
    ids: IdSource
    out: TextIO


async def build_job_dataset(job_name: str, parts: DatasetParts) -> Failure | None:
    """Build the dataset the job's mark names, write it whole, and append its row.

    A kill before the row leaves a dataset folder no row names, whole or
    part written. The next build removes it and builds again from the log
    as it is then, which may hold more results and so give another id.
    """
    rows = await parts.sources.ledger.rows()
    if isinstance(rows, Failure):
        return rows
    mark = _mark_of(rows, job_name)
    if isinstance(mark, Failure):
        return mark
    job = marked_job(mark.body.job)
    if isinstance(job, Failure):
        return job
    named = {r.body.dataset_id for r in rows if isinstance(r, ScreenDatasetRow)}
    remove_leftovers(parts.home / "datasets", named)
    inputs = await _inputs(mark, job, parts)
    if isinstance(inputs, Failure):
        return inputs
    built = build_dataset(inputs, job)
    if not isinstance(built, Built):
        return _refused(_why_not(built))
    if built.dataset_id in named:
        # Another job's dataset to the byte: its test data is spent.
        return _refused(f"The dataset {built.dataset_id} is another job's already.")
    manifest = _kept(built, parts.home / "datasets")
    if isinstance(manifest, Failure):
        return manifest
    row = _dataset_row(job_name, built.dataset_id, manifest, parts)
    appended = await parts.sources.ledger.append(row)
    if appended is None:
        print(built.dataset_id, file=parts.out)
    return appended


def _mark_of(rows: Sequence[LedgerRow], job: str) -> ScreenMarkRow | Failure:
    # The ledger refuses a second dataset too; asking first saves a build.
    mark = next(
        (r for r in rows if isinstance(r, ScreenMarkRow) and r.experiment == job), None
    )
    if mark is None:
        return _refused(f"No job named {job} has a mark.")
    replacing = replaced_by(rows, job)
    if replacing is not None:
        return _refused(f"The job {job} was replaced by {replacing}.")
    if any(isinstance(r, ScreenDatasetRow) and r.experiment == job for r in rows):
        return Failure("conflict", "none", f"The job {job} has its dataset.", _SOURCE)
    return mark


async def _inputs(
    mark: ScreenMarkRow, job: ScreenJob, parts: DatasetParts
) -> DatasetInputs | Failure:
    families = _pinned_families(mark.body.job, parts.repo / FAMILIES)
    if isinstance(families, Failure):
        return families
    outside = _outside(parts.home, job.outside.sha256)
    if isinstance(outside, Failure):
        return outside
    gathered = await gather_inputs(parts.sources)
    if isinstance(gathered, Failure):
        return gathered
    return DatasetInputs(
        carriers=gathered.inputs,
        families=families,
        outside=outside,
        outside_sha256=job.outside.sha256,
        revision=parts.revision,
        store=parts.store,
    )


def _pinned_families(
    values: JsonObject, folder: Path
) -> tuple[ScreenFamily, ...] | Failure:
    # The mark pins each family by its file's hash, so a family edited
    # after the mark would build data the mark never fixed.
    pinned = marked_families(values)
    read = read_families(folder)
    if isinstance(read, Failure):
        return read
    found = {family.name: family for family in read}
    for name, sha256 in sorted(pinned.items()):
        family = found.get(name)
        if family is None or family.file_sha256 != sha256:
            return _refused(f"The family {name} has changed or gone since the mark.")
    return tuple(found[name] for name in sorted(pinned))


def _outside(home: Path, sha256: str) -> tuple[str, ...] | Failure:
    path = home / "outside" / f"{sha256}.jsonl"
    try:
        data = path.read_bytes()
    except OSError as error:
        return _refused(f"The outside file {path} cannot be read: {error.strerror}.")
    if hashlib.sha256(data).hexdigest() != sha256:
        return _refused(f"The outside file {path} does not hash to its name.")
    return read_outside(data.decode("utf-8"))


def _kept(built: Built, datasets: Path) -> JsonObject | Failure:
    # Read back, so the row holds only what the folder holds.
    return whole_manifest(write_dataset(built, datasets))


def _dataset_row(
    job: str, dataset_id: str, manifest: JsonObject, parts: DatasetParts
) -> ScreenDatasetRow:
    # The manifest was checked against its id, and the build wrote it.
    families = cast(list[dict[str, str]], manifest["test_families"])
    return ScreenDatasetRow(
        kind="screen_dataset",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        experiment=job,
        config_ids=(),
        code_revision=parts.revision,
        body=ScreenDatasetBody(
            dataset_id=dataset_id,
            counts=cast(JsonObject, manifest["counts"]),
            test_from=cast(str, manifest["test_from"]),
            test_to=cast(str, manifest["test_to"]),
            test_families=tuple(
                FamilyRead(f["name"], f["file_sha256"]) for f in families
            ),
            outside_sha256=cast(str, manifest["outside_sha256"]),
            outside_texts=tuple(cast(list[str], manifest["outside_texts"])),
        ),
    )


def _why_not(
    refused: TooSmall | TooFewFamilies | TooFewOutside | SecretAfterScrub,
) -> str:
    match refused:
        case TooSmall(split=split, found=found, wanted=wanted, days=days):
            more = (
                ""
                if days is None
                else f" About {days:,} more days would fill every split."
            )
            return f"too_small: {split} holds {found:,} of {wanted:,} carriers.{more}"
        case TooFewFamilies(
            kind=kind, split=split, form=None, found=found, wanted=wanted
        ):
            return f"too_few_families: {split} has {found} of {wanted} {kind} families."
        case TooFewFamilies(kind=kind, split=split, form=form):
            return (
                f"too_few_families: no unspent {kind} family of the form {form}"
                f" for {split}."
            )
        case TooFewOutside(found=found, wanted=wanted):
            return f"too_few_outside: {found} unspent outside texts of {wanted}."
        case SecretAfterScrub(file=file):
            return (
                f"secret: the scan found a secret in a row of {file}; nothing was"
                " written."
            )


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
