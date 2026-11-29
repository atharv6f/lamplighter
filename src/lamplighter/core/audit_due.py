"""Whether the weekly audit is due, which the daily report says under Checks. Pure."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from lamplighter.ports import AuditRow, utc_text

AUDIT_DUE = "The weekly audit is due: lamplighter audit"
_WEEK = timedelta(days=7)


def audit_due(labels: Sequence[AuditRow], at: datetime) -> bool:
    """Say whether no label was kept in the 7 days before `at`.

    A label kept after `at` is not counted, so the report of a past day
    says what was true at that day's end.
    """
    before = utc_text(at)
    newest = max((label.at for label in labels if label.at < before), default=None)
    return newest is None or newest < utc_text(at - _WEEK)
