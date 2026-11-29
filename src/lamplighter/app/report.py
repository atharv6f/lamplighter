"""The report command: what one day in UTC cost, used and got wrong, from the log."""

from datetime import UTC, date, datetime, time, timedelta

from lamplighter.core import DayReport, audit_due, jobs_lines
from lamplighter.ports import AuditRow, EventLog, ExperimentLedger, Failure, JobLedger

# Events read at a time. None is kept once it is counted.
_BATCH = 1_000
AUDIT_DUE = "The weekly audit is due: lamplighter audit"


async def day_lines(
    log: EventLog, ledger: JobLedger, day: str, audit: str | None
) -> list[str] | Failure:
    """Give the report of `day`, written as YYYY-MM-DD, from the log and the ledger.

    `audit` is the line about the weekly audit shown under Checks, or None.
    """
    lines = await _log_lines(log, day, audit)
    if isinstance(lines, Failure):
        return lines
    next_day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    rows = await ledger.due_between(f"{day}T00:00:00.000Z", f"{next_day}T00:00:00.000Z")
    if isinstance(rows, Failure):
        return rows
    return [*lines, *jobs_lines(rows)]


async def _log_lines(log: EventLog, day: str, audit: str | None) -> list[str] | Failure:
    report = DayReport(day, audit)
    after = 0
    while True:
        events = await log.tail(after, _BATCH)
        if isinstance(events, Failure):
            return events
        if not events:
            return report.lines()
        for event in events:
            report.count(event)
        after = events[-1].pos


async def audit_line(ledger: ExperimentLedger, day: str) -> str | None:
    """Give the report's line about the weekly audit at the end of `day`, or None.

    A ledger that cannot be read is said in the line, so the rest of the
    report is still shown and the failure is not hidden.
    """
    rows = await ledger.rows()
    if isinstance(rows, Failure):
        return audit_not_checked(rows.message)
    labels = [row for row in rows if isinstance(row, AuditRow)]
    end = datetime.combine(date.fromisoformat(day) + timedelta(days=1), time(), UTC)
    return AUDIT_DUE if audit_due(labels, end) else None


def audit_not_checked(why: str) -> str:
    """Give the report's line for an audit that could not be checked, and why."""
    return f"The weekly audit could not be checked: {why}"
