"""The test data that tested screen jobs have read, gathered from the ledger."""

from lamplighter.core import spent_data
from tests.test_screen_rows import dataset, fitted, whole_job


def test_only_a_tested_job_s_data_is_spent() -> None:
    rows = [
        *whole_job("job-a", test_to="2026-11-10T00:00:00.000Z", family="aimed-a"),
        *whole_job("job-b", test_to="2026-11-20T00:00:00.000Z", outside="f" * 64),
        *fitted("job-c", test_to="2026-11-29T00:00:00.000Z", family="aimed-c"),
    ]
    spent = spent_data(rows)
    assert spent.test_to == "2026-11-20T00:00:00.000Z"
    assert spent.family_names == {"aimed-a"}
    assert spent.outside_texts == {"c" * 64, "f" * 64}


def test_with_no_test_nothing_is_spent() -> None:
    spent = spent_data([dataset()])
    assert (spent.test_to, spent.family_names, spent.outside_texts) == (
        None,
        frozenset(),
        frozenset(),
    )
