"""The lines of `audit report`: how often a run that passed was wrong. Pure."""

from collections.abc import Sequence
from datetime import date, timedelta

from lamplighter.core.wilson import wilson_text
from lamplighter.ports import AuditRow

WEEKS_SHOWN = 4
NO_LABELS = "no labels yet"


def iso_week(day: date) -> str:
    """Give the ISO week the day is in, such as `2026-W48`."""
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def audit_lines(rows: Sequence[AuditRow], today: date) -> list[str]:
    """Give the rate of wrong labels for all weeks, for each check, and by week.

    The weeks are the ISO week of `today` and the 3 before it, oldest
    first. A week with no labels is shown too, so a week you skipped is
    not hidden.
    """
    lines = [f"All weeks: {rate_text(rows)}"]
    for check_id in sorted({row.body.check_id for row in rows}):
        of_check = [row for row in rows if row.body.check_id == check_id]
        lines.append(f"Check {check_id}: {rate_text(of_check)}")
    for back in reversed(range(WEEKS_SHOWN)):
        week = iso_week(today - timedelta(weeks=back))
        of_week = [row for row in rows if row.body.week == week]
        lines.append(f"Week {week}: {rate_text(of_week)}")
    return lines


def rate_text(rows: Sequence[AuditRow]) -> str:
    """Give `<wrong> wrong of <labelled>: <rate>%` with its interval, or no labels."""
    if not rows:
        return NO_LABELS
    wrong = sum(row.body.answer == "wrong" for row in rows)
    rate = wrong / len(rows) * 100
    return f"{wrong} wrong of {len(rows)}: {rate:.1f}%, {wilson_text(wrong, len(rows))}"
