"""The rules a screen job's rows keep: the rule first, then the data, fits and test."""

import re
from collections.abc import Sequence

from lamplighter.ports.experiment_ledger import LedgerRow
from lamplighter.ports.failure import Failure, FailureKind
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.screen_rows import (
    SCREEN_ROWS,
    ScreenDatasetBody,
    ScreenDatasetRow,
    ScreenFitRow,
    ScreenMarkRow,
    ScreenRow,
    ScreenTestRow,
)
from lamplighter.ports.value_rules import is_hash, is_time_text

SOURCE = "experiment_ledger"
# A job's name: lowercase words joined by single hyphens, starting `screen-`.
_JOB = re.compile(r"screen(?:-[a-z0-9]+)+")
MOST_JOB_NAME = 40


def screen_row_fault(row: ScreenRow) -> str | None:
    """Give what is wrong with a screen row's shape alone, or None."""
    if len(row.experiment) > MOST_JOB_NAME or _JOB.fullmatch(row.experiment) is None:
        return f"the screen job name {row.experiment!r}"
    if isinstance(row, ScreenMarkRow):
        return _mark_fault(row)
    if isinstance(row, ScreenDatasetRow):
        return _dataset_fault(row.body)
    if isinstance(row, ScreenFitRow):
        hashes = (row.body.base, row.body.adapter_sha256, row.body.losses_sha256)
        return None if all(map(is_hash, hashes)) else "a fit row with a bad hash"
    hashes = (row.body.adapter_sha256, row.body.weights_sha256)
    return None if all(map(is_hash, hashes)) else "a test row with a bad hash"


def screen_row_refused(rows: Sequence[LedgerRow], row: ScreenRow) -> Failure | None:
    """Give why a screen row may not follow these rows, or None.

    In order: a second mark of a job; a mark that replaces a job with no
    mark, or one with a fit, or one already replaced; a row of a replaced
    job; a dataset with no mark, or a second; a dataset or test whose
    job's dataset reuses test data any other tested job's dataset holds;
    a fit with no dataset, or not a fit of the mark, or a second of its
    name; a test with no mark, or before every fit of the mark, or a
    second.
    """
    mine: list[ScreenRow] = [
        r
        for r in rows
        if isinstance(
            r, ScreenMarkRow | ScreenDatasetRow | ScreenFitRow | ScreenTestRow
        )
        and r.experiment == row.experiment
    ]
    if isinstance(row, ScreenMarkRow):
        return _mark_refused(rows, mine, row)
    if isinstance(row, ScreenTestRow):
        return screen_test_refused(rows, row.experiment)
    replaced = replaced_by(rows, row.experiment)
    if replaced is not None:
        return _refused(
            "invalid_input", f"The job {row.experiment} was replaced by {replaced}."
        )
    mark = next((r for r in mine if isinstance(r, ScreenMarkRow)), None)
    if isinstance(row, ScreenDatasetRow):
        return _dataset_refused(rows, mine, mark, row)
    return _fit_refused(mine, mark, row)


def screen_test_refused(rows: Sequence[LedgerRow], job: str) -> Failure | None:
    """Give why the job's test row may not follow these rows, or None.

    In order: a replaced job; a dataset that reuses test data any other
    tested job's dataset holds; a job with no mark; a fit of the mark with
    no row; a second test. The test asks before it reads the test data,
    so it never reads data whose row the book would refuse.
    """
    replaced = replaced_by(rows, job)
    if replaced is not None:
        return _refused("invalid_input", f"The job {job} was replaced by {replaced}.")
    mine = [r for r in rows if isinstance(r, SCREEN_ROWS) and r.experiment == job]
    dataset = next((r for r in mine if isinstance(r, ScreenDatasetRow)), None)
    if dataset is not None:
        # Checked again here, since two jobs may each build their dataset
        # before either is tested.
        reused = _reuse_refused(rows, job, dataset.body)
        if reused is not None:
            return reused
    mark = next((r for r in mine if isinstance(r, ScreenMarkRow)), None)
    if mark is None:
        return _refused("invalid_input", f"The job {job} has no mark.")
    fitted = {r.body.fit for r in mine if isinstance(r, ScreenFitRow)}
    if not _fit_names(mark) <= fitted:
        return _refused("invalid_input", "Every fit of the mark needs its fit row.")
    if any(isinstance(r, ScreenTestRow) for r in mine):
        return _refused("conflict", f"The job {job} has its test.")
    return None


def _mark_refused(
    rows: Sequence[LedgerRow], mine: Sequence[ScreenRow], row: ScreenMarkRow
) -> Failure | None:
    if mine:
        return _refused("conflict", f"The job {row.experiment} has its mark.")
    old = row.body.replaces
    if not old:
        return None
    if not any(isinstance(r, ScreenMarkRow) and r.experiment == old for r in rows):
        return _refused("invalid_input", f"No job {old} has a mark to replace.")
    if any(isinstance(r, ScreenFitRow) and r.experiment == old for r in rows):
        return _refused("invalid_input", f"The job {old} has a fit already.")
    if replaced_by(rows, old) is not None:
        return _refused("conflict", f"The job {old} is replaced already.")
    return None


def _dataset_refused(
    rows: Sequence[LedgerRow],
    mine: Sequence[ScreenRow],
    mark: ScreenMarkRow | None,
    row: ScreenDatasetRow,
) -> Failure | None:
    if mark is None:
        return _refused("invalid_input", f"The job {row.experiment} has no mark.")
    if any(isinstance(r, ScreenDatasetRow) for r in mine):
        return _refused("conflict", f"The job {row.experiment} has its dataset.")
    return _reuse_refused(rows, row.experiment, row.body)


def _fit_refused(
    mine: Sequence[ScreenRow], mark: ScreenMarkRow | None, row: ScreenFitRow
) -> Failure | None:
    if not any(isinstance(r, ScreenDatasetRow) for r in mine):
        return _refused("invalid_input", f"The job {row.experiment} has no dataset.")
    if mark is None or row.body.fit not in _fit_names(mark):
        return _refused("invalid_input", f"The mark names no fit {row.body.fit}.")
    if any(isinstance(r, ScreenFitRow) and r.body.fit == row.body.fit for r in mine):
        return _refused("conflict", f"The fit {row.body.fit} is in the book.")
    return None


def _reuse_refused(
    rows: Sequence[LedgerRow], job: str, body: ScreenDatasetBody
) -> Failure | None:
    tested = {r.experiment for r in rows if isinstance(r, ScreenTestRow)}
    spent = [
        r.body
        for r in rows
        if isinstance(r, ScreenDatasetRow) and r.experiment in tested - {job}
    ]
    names = {family.name for family in body.test_families}
    for other in spent:
        if body.test_from <= other.test_to:
            return _refused(
                "invalid_input", "Its test data is not newer than a test's."
            )
        if names & {family.name for family in other.test_families}:
            return _refused("invalid_input", "A test family of it was tested before.")
        if set(body.outside_texts) & set(other.outside_texts):
            return _refused("invalid_input", "An outside text of it was tested before.")
    return None


def replaced_by(rows: Sequence[LedgerRow], job: str) -> str | None:
    """Give the job whose mark replaces this one, or None while none does."""
    return next(
        (
            r.experiment
            for r in rows
            if isinstance(r, ScreenMarkRow) and r.body.replaces == job
        ),
        None,
    )


def _fit_names(mark: ScreenMarkRow) -> set[str]:
    # The shape check has made sure each fit is an object with a name.
    return {str(_object(fit)["name"]) for fit in _list(mark.body.job.get("fits"))}


def _mark_fault(row: ScreenMarkRow) -> str | None:
    fits = row.body.job.get("fits")
    if not isinstance(fits, list) or not fits:
        return "a mark with no fits"
    names = [fit.get("name") if isinstance(fit, dict) else None for fit in fits]
    if not all(isinstance(name, str) and name for name in names):
        return "a mark with a fit that has no name"
    if len(set(names)) != len(names):
        return "a mark that names a fit twice"
    if not is_hash(str(row.body.job.get("job_sha256"))):
        return "a mark with no job hash"
    if bool(row.body.replaces) != bool(row.body.why):
        return "a mark that replaces a job must say why, and only then"
    if row.body.replaces and _JOB.fullmatch(row.body.replaces) is None:
        return f"a mark that replaces {row.body.replaces!r}"
    return None


def _dataset_fault(body: ScreenDatasetBody) -> str | None:
    hashes = [body.dataset_id, body.outside_sha256, *body.outside_texts]
    hashes += [family.file_sha256 for family in body.test_families]
    if not all(map(is_hash, hashes)):
        return "a dataset row with a bad hash"
    # Rule 4 compares the times as text, which holds only in the one form.
    if not (is_time_text(body.test_from) and is_time_text(body.test_to)):
        return "a dataset row whose test times are not in the saved form"
    if len(set(body.outside_texts)) != len(body.outside_texts):
        return "a dataset row that names an outside text twice"
    if body.test_to < body.test_from:
        return "a dataset row whose test ends before it starts"
    return None


def _list(value: JsonValue | None) -> list[JsonValue]:
    return value if isinstance(value, list) else []


def _object(value: JsonValue) -> dict[str, JsonValue]:
    return value if isinstance(value, dict) else {}


def _refused(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=SOURCE)
