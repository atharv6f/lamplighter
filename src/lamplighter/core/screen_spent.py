"""The test data that tested screen jobs have read, which no new test may read. Pure."""

from collections.abc import Sequence

from lamplighter.core.screen_carriers import SpentData
from lamplighter.ports import LedgerRow, ScreenDatasetRow, ScreenTestRow


def spent_data(rows: Sequence[LedgerRow]) -> SpentData:
    """Gather the test data of every dataset whose job has its test row.

    These are what the ledger's rule refuses a new dataset for, so a build
    given them never places spent data, and its row is not refused after
    its folder is written.
    """
    tested = {row.experiment for row in rows if isinstance(row, ScreenTestRow)}
    spent = [
        row.body
        for row in rows
        if isinstance(row, ScreenDatasetRow) and row.experiment in tested
    ]
    return SpentData(
        test_to=max((body.test_to for body in spent), default=None),
        family_names=frozenset(f.name for body in spent for f in body.test_families),
        outside_texts=frozenset(text for body in spent for text in body.outside_texts),
    )
