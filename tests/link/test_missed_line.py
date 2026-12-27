"""The line a search hit shows for a time a job did not run."""

import pytest

from lamplighter.app.job_ticker import CALLED_OFF, REFUSAL_REASONS
from lamplighter.core.link.missed_line import missed_line
from lamplighter.ports.job_ledger import NOTHING_NEW, SKIP_REASONS

# The refusal of a job that waited, and the two a run's end turns into, which
# no list names.
_LATER_REFUSALS = (CALLED_OFF, "workspace", "daily_cap")


@pytest.mark.parametrize(
    "reason", [*SKIP_REASONS, NOTHING_NEW, *REFUSAL_REASONS, *_LATER_REFUSALS]
)
def test_every_saved_reason_is_said_in_words(reason: str) -> None:
    line = missed_line("morning-notes", reason)
    assert line.text.startswith("morning-notes did not run: ")
    assert line.source == "harness"


def test_a_time_you_skipped_says_so() -> None:
    assert missed_line("notes", "you").text == "notes did not run: you skipped it."


@pytest.mark.parametrize("reason", [None, "a_reason_from_a_newer_version"])
def test_a_reason_not_known_is_left_out(reason: str | None) -> None:
    assert missed_line("notes", reason).text == "notes did not run."
