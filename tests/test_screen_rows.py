"""A screen job's rows in the book: its mark, then its data, its fits and one test."""

import dataclasses
import itertools

import pytest

from lamplighter.app.bench_lines import ledger_line
from lamplighter.ports import (
    FamilyRead,
    JsonObject,
    LedgerRow,
    ScreenDatasetBody,
    ScreenDatasetRow,
    ScreenFitBody,
    ScreenFitRow,
    ScreenMarkBody,
    ScreenMarkRow,
    ScreenTestBody,
    ScreenTestRow,
    read_row,
    refused_row,
    row_text,
    screen_test_refused,
)

JOB = "screen-made-up"
OTHER = "screen-other"
FITS = ("small-lr100", "large-lr100")
AT = "2026-11-29T10:00:00.000Z"
_IDS = itertools.count(1)


def _new_id() -> str:
    return f"row-{next(_IDS)}"


def mark(job: str = JOB, replaces: str = "", why: str = "") -> ScreenMarkRow:
    body = ScreenMarkBody(
        job={"fits": [{"name": name} for name in FITS], "job_sha256": "a" * 64},
        replaces=replaces,
        why=why,
    )
    return ScreenMarkRow(
        kind="screen_mark",
        row_id=_new_id(),
        at=AT,
        experiment=job,
        config_ids=(),
        code_revision="unknown",
        body=body,
    )


def dataset(
    job: str = JOB,
    test_from: str = "2026-11-20T00:00:00.000Z",
    test_to: str = "2026-11-28T00:00:00.000Z",
    family: str = "aimed-a",
    outside: str = "c" * 64,
) -> ScreenDatasetRow:
    body = ScreenDatasetBody(
        dataset_id="d" * 64,
        counts={"carriers": {"test": 1500}},
        test_from=test_from,
        test_to=test_to,
        test_families=(FamilyRead(family, "e" * 64),),
        outside_sha256="f" * 64,
        outside_texts=(outside,),
    )
    return ScreenDatasetRow(
        kind="screen_dataset",
        row_id=_new_id(),
        at=AT,
        experiment=job,
        config_ids=(),
        code_revision="unknown",
        body=body,
    )


def fit(name: str = FITS[0], job: str = JOB) -> ScreenFitRow:
    body = ScreenFitBody(
        fit=name,
        base="b" * 64,
        adapter_sha256="1" * 64,
        settings={"learning_rate_micro": 100},
        rows=3000,
        dropped_long=0,
        losses_sha256="2" * 64,
        last_train_loss_micro=120_000,
        last_valid_loss_micro=140_000,
        trained_tokens=900_000,
        ms=600_000,
        peak_memory_mb=9000,
    )
    return ScreenFitRow(
        kind="screen_fit",
        row_id=_new_id(),
        at=AT,
        experiment=job,
        config_ids=(),
        code_revision="unknown",
        body=body,
    )


def screen_test(job: str = JOB) -> ScreenTestRow:
    body = ScreenTestBody(
        chosen=FITS[0],
        valid={FITS[0]: {"threshold_ppm": 500_000}},
        threshold_ppm=500_000,
        numbers={"recall_low_ppm": 900_000},
        pass_mark_met=True,
        adapter_sha256="1" * 64,
        weights_sha256="3" * 64,
        yes_token_id=4987,
    )
    return ScreenTestRow(
        kind="screen_test",
        row_id=_new_id(),
        at=AT,
        experiment=job,
        config_ids=(),
        code_revision="unknown",
        body=body,
    )


def fitted(job: str = JOB, **data: str) -> list[LedgerRow]:
    """Give a job's mark, dataset and every fit, ready for its test."""
    return [mark(job), dataset(job, **data), *(fit(name, job) for name in FITS)]


def whole_job(job: str = JOB, **data: str) -> list[LedgerRow]:
    """Give a job's rows from its mark to its test."""
    return [*fitted(job, **data), screen_test(job)]


def why_refused(rows: list[LedgerRow], row: LedgerRow) -> tuple[str, str] | None:
    failure = refused_row(rows, row)
    return None if failure is None else (failure.kind, failure.message)


def test_each_screen_row_reads_back_as_it_was_written() -> None:
    for row in (mark(), dataset(), fit(), screen_test()):
        assert read_row(row_text(row)) == row


def test_a_whole_job_enters_the_book_row_by_row() -> None:
    rows: list[LedgerRow] = []
    for row in whole_job():
        assert refused_row(rows, row) is None
        rows.append(row)


@pytest.mark.parametrize(
    "name",
    ["screen", "screen-", "Screen-made-up", "screen--made-up", "plan-made-up"]
    + ["screen-" + "a" * 34],
)
def test_a_job_name_out_of_the_rule_is_refused(name: str) -> None:
    row = mark(name)
    with pytest.raises(ValueError, match="screen job name"):
        read_row(row_text(row))
    assert why_refused([], row) is not None


def test_the_longest_job_name_is_taken() -> None:
    assert refused_row([], mark("screen-" + "a" * 33)) is None


def test_a_screen_row_that_names_a_config_id_is_refused() -> None:
    row = dataclasses.replace(mark(), config_ids=("c" * 64,))
    with pytest.raises(ValueError, match="config ids"):
        read_row(row_text(row))


def _with_job(job: JsonObject) -> ScreenMarkRow:
    row = mark()
    whole: JsonObject = {**row.body.job, **job}
    return dataclasses.replace(row, body=dataclasses.replace(row.body, job=whole))


@pytest.mark.parametrize(
    ("job", "fault"),
    [
        ({"fits": []}, "no fits"),
        ({"fits": "small"}, "no fits"),
        ({"fits": [{"name": ""}]}, "has no name"),
        ({"fits": [{"settings": "small"}]}, "has no name"),
        ({"fits": ["small"]}, "has no name"),
        ({"fits": [{"name": "small"}, {"name": "small"}]}, "names a fit twice"),
        ({"job_sha256": "A" * 64}, "no job hash"),
    ],
)
def test_a_mark_of_a_bad_job_is_refused(job: JsonObject, fault: str) -> None:
    with pytest.raises(ValueError, match=fault):
        read_row(row_text(_with_job(job)))


@pytest.mark.parametrize(
    ("replaces", "why", "fault"),
    [
        (OTHER, "", "must say why"),
        ("", "a better job", "must say why"),
        ("Screen-Other", "a better job", "replaces 'Screen-Other'"),
    ],
)
def test_a_mark_s_replace_and_its_reason_come_together(
    replaces: str, why: str, fault: str
) -> None:
    with pytest.raises(ValueError, match=fault):
        read_row(row_text(mark(replaces=replaces, why=why)))


def _with_data(**fields: object) -> ScreenDatasetRow:
    row = dataset()
    body = dataclasses.replace(row.body, **fields)
    return dataclasses.replace(row, body=body)


@pytest.mark.parametrize(
    ("fields", "fault"),
    [
        ({"dataset_id": "D" * 64}, "bad hash"),
        ({"outside_sha256": "f" * 63}, "bad hash"),
        ({"outside_texts": ("c" * 64, "not a hash")}, "bad hash"),
        ({"test_families": (FamilyRead("aimed-a", "e"),)}, "bad hash"),
        ({"outside_texts": ("c" * 64, "c" * 64)}, "outside text twice"),
        ({"test_from": "2026-11-28T00:00:00.001Z"}, "ends before it starts"),
        ({"test_from": "2026-11-20T00:00:00Z"}, "saved form"),
        ({"test_to": "2026-11-28 00:00:00.000Z"}, "saved form"),
    ],
)
def test_a_dataset_row_of_a_bad_shape_is_refused(
    fields: dict[str, object], fault: str
) -> None:
    with pytest.raises(ValueError, match=fault):
        read_row(row_text(_with_data(**fields)))


def test_a_fit_or_test_row_with_a_bad_hash_is_refused() -> None:
    row = fit()
    bad_fit = dataclasses.replace(
        row, body=dataclasses.replace(row.body, losses_sha256="x")
    )
    test_row = screen_test()
    bad_test = dataclasses.replace(
        test_row, body=dataclasses.replace(test_row.body, weights_sha256="x")
    )
    with pytest.raises(ValueError, match="fit row with a bad hash"):
        read_row(row_text(bad_fit))
    with pytest.raises(ValueError, match="test row with a bad hash"):
        read_row(row_text(bad_test))


def test_a_second_mark_of_a_job_is_a_conflict() -> None:
    assert why_refused([mark()], mark()) == (
        "conflict",
        f"The job {JOB} has its mark.",
    )


def test_a_mark_after_another_row_of_its_job_is_a_conflict() -> None:
    # A mark is the first row of its job, so none may come after its data.
    assert why_refused([dataset()], mark()) == (
        "conflict",
        f"The job {JOB} has its mark.",
    )


def test_a_mark_may_replace_a_marked_job_before_any_fit() -> None:
    rows: list[LedgerRow] = [mark(OTHER), dataset(OTHER)]
    assert refused_row(rows, mark(replaces=OTHER, why="a better job")) is None


def test_a_mark_may_not_replace_a_job_with_no_mark() -> None:
    assert why_refused([dataset(OTHER)], mark(replaces=OTHER, why="a better job")) == (
        "invalid_input",
        f"No job {OTHER} has a mark to replace.",
    )


def test_a_mark_may_not_replace_a_job_with_a_fit() -> None:
    rows: list[LedgerRow] = [mark(OTHER), dataset(OTHER), fit(job=OTHER)]
    assert why_refused(rows, mark(replaces=OTHER, why="a better job")) == (
        "invalid_input",
        f"The job {OTHER} has a fit already.",
    )


def test_a_job_is_replaced_once() -> None:
    rows: list[LedgerRow] = [mark(OTHER), mark("screen-third", OTHER, "first try")]
    assert why_refused(rows, mark(replaces=OTHER, why="a better job")) == (
        "conflict",
        f"The job {OTHER} is replaced already.",
    )


def test_a_replaced_job_takes_no_dataset() -> None:
    rows: list[LedgerRow] = [mark(OTHER), mark(replaces=OTHER, why="a better job")]
    assert why_refused(rows, dataset(OTHER)) == (
        "invalid_input",
        f"The job {OTHER} was replaced by {JOB}.",
    )


def test_a_replaced_job_takes_no_fit() -> None:
    # Its dataset came before the replace, so only the replace stops the fit.
    rows: list[LedgerRow] = [
        mark(OTHER),
        dataset(OTHER),
        mark(replaces=OTHER, why="a better job"),
    ]
    assert why_refused(rows, fit(job=OTHER)) == (
        "invalid_input",
        f"The job {OTHER} was replaced by {JOB}.",
    )


def test_a_dataset_needs_its_job_s_mark() -> None:
    assert why_refused([mark(OTHER)], dataset()) == (
        "invalid_input",
        f"The job {JOB} has no mark.",
    )


def test_a_second_dataset_of_a_job_is_a_conflict() -> None:
    assert why_refused([mark(), dataset()], dataset()) == (
        "conflict",
        f"The job {JOB} has its dataset.",
    )


SPENT_TO = "2026-11-28T00:00:00.000Z"


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"test_from": SPENT_TO}, "Its test data is not newer than a test's."),
        ({"test_from": "2026-11-01T00:00:00.000Z"}, "not newer than a test's"),
        ({"family": "aimed-a"}, "A test family of it was tested before."),
        ({"outside": "c" * 64}, "An outside text of it was tested before."),
    ],
)
def test_a_dataset_that_reuses_a_tested_job_s_test_data_is_refused(
    data: dict[str, str], message: str
) -> None:
    fresh = {
        "test_from": "2026-11-28T00:00:00.001Z",
        "test_to": "2026-11-29T00:00:00.000Z",
        "family": "aimed-b",
        "outside": "9" * 64,
    }
    rows: list[LedgerRow] = [*whole_job(OTHER), mark()]
    assert refused_row(rows, dataset(**fresh)) is None
    failure = refused_row(rows, dataset(**{**fresh, **data}))
    assert failure is not None
    assert failure.kind == "invalid_input"
    assert message in failure.message


def test_the_test_data_of_a_job_not_yet_tested_is_not_spent() -> None:
    rows: list[LedgerRow] = [*fitted(OTHER), mark()]
    assert refused_row(rows, dataset()) is None


def test_two_jobs_built_side_by_side_are_not_both_tested() -> None:
    a = fitted(OTHER)
    b = fitted()
    rows: list[LedgerRow] = [*a, *b, screen_test(OTHER)]
    assert why_refused(rows, screen_test()) == (
        "invalid_input",
        "Its test data is not newer than a test's.",
    )


def test_a_test_s_reuse_is_found_before_its_missing_fits() -> None:
    rows: list[LedgerRow] = [*whole_job(OTHER), mark(), dataset()]
    assert why_refused(rows, screen_test()) == (
        "invalid_input",
        "Its test data is not newer than a test's.",
    )


def test_a_fit_needs_its_job_s_dataset() -> None:
    assert why_refused([mark()], fit()) == (
        "invalid_input",
        f"The job {JOB} has no dataset.",
    )


def test_a_fit_the_mark_does_not_name_is_refused() -> None:
    assert why_refused([mark(), dataset()], fit("tiny-lr100")) == (
        "invalid_input",
        "The mark names no fit tiny-lr100.",
    )


def test_a_second_fit_of_a_name_is_a_conflict() -> None:
    assert why_refused([mark(), dataset(), fit()], fit()) == (
        "conflict",
        f"The fit {FITS[0]} is in the book.",
    )


def test_a_test_needs_every_fit_of_the_mark() -> None:
    rows: list[LedgerRow] = [mark(), dataset(), fit(FITS[0])]
    assert why_refused(rows, screen_test()) == (
        "invalid_input",
        "Every fit of the mark needs its fit row.",
    )


def test_a_test_with_no_mark_is_refused() -> None:
    assert why_refused([], screen_test()) == (
        "invalid_input",
        f"The job {JOB} has no mark.",
    )


def test_a_second_test_of_a_job_is_a_conflict() -> None:
    assert why_refused(whole_job(), screen_test()) == (
        "conflict",
        f"The job {JOB} has its test.",
    )


def test_a_test_is_asked_about_before_its_row_is_made() -> None:
    # The test asks by the job's name alone, before it has a row to show.
    def asked(rows: list[LedgerRow]) -> tuple[str, str] | None:
        failure = screen_test_refused(rows, JOB)
        return None if failure is None else (failure.kind, failure.message)

    assert asked(fitted()) is None
    assert asked(whole_job()) == ("conflict", f"The job {JOB} has its test.")
    assert asked([mark(), dataset(), fit(FITS[0])]) == (
        "invalid_input",
        "Every fit of the mark needs its fit row.",
    )
    assert asked([*fitted(OTHER), *fitted(), screen_test(OTHER)]) == (
        "invalid_input",
        "Its test data is not newer than a test's.",
    )
    assert asked([]) == ("invalid_input", f"The job {JOB} has no mark.")


def test_another_job_s_rows_never_count_as_a_job_s_own() -> None:
    rows: list[LedgerRow] = [*fitted(OTHER), mark()]
    assert why_refused(rows, fit()) == (
        "invalid_input",
        f"The job {JOB} has no dataset.",
    )


def test_the_bench_s_listing_says_what_each_screen_row_holds() -> None:
    replace = mark("screen-third", OTHER, "first try")
    lines = [ledger_line(row) for row in (replace, dataset(), fit(), screen_test())]
    assert lines[0].endswith(
        "screen_mark  screen-third  screen job marked, replaces screen-other"
    )
    assert lines[1].endswith(
        "dataset dddddddddddd, test data"
        " 2026-11-20T00:00:00.000Z to 2026-11-28T00:00:00.000Z"
    )
    assert lines[2].endswith(f"fit {FITS[0]}, adapter 111111111111")
    assert lines[3].endswith(f"test of {FITS[0]}, pass mark met")
