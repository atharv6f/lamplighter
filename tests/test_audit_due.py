"""Whether the weekly audit is due: no label kept in the 7 days before a time."""

from datetime import UTC, datetime, timedelta

from lamplighter.core import audit_due
from lamplighter.ports import AuditRow, utc_text
from tests.ledger_kit import audited

END = datetime(2026, 11, 27, tzinfo=UTC)


def label_at(at: datetime) -> list[AuditRow]:
    return [audited(at=utc_text(at))]


def test_with_no_label_the_audit_is_due() -> None:
    assert audit_due([], END) is True


def test_a_label_of_the_last_7_days_means_it_is_not_due() -> None:
    assert audit_due(label_at(END - timedelta(days=2)), END) is False
    # Exactly 7 days old is not more than 7 days old.
    assert audit_due(label_at(END - timedelta(days=7)), END) is False


def test_a_label_over_7_days_old_means_it_is_due() -> None:
    assert audit_due(label_at(END - timedelta(days=7, milliseconds=1)), END) is True


def test_the_newest_label_is_the_one_that_counts() -> None:
    labels = [
        audited("run-old", at=utc_text(END - timedelta(days=20))),
        audited("run-new", at=utc_text(END - timedelta(days=1))),
        audited("run-mid", at=utc_text(END - timedelta(days=10))),
    ]
    assert audit_due(labels, END) is False


def test_a_label_kept_after_the_time_is_not_counted() -> None:
    # The report of a past day says what was true at that day's end.
    assert audit_due(label_at(END), END) is True
    assert audit_due(label_at(END + timedelta(days=1)), END) is True
