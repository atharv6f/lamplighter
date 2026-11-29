"""The report command: what one day in UTC cost, used and got wrong, from the log."""

from datetime import date, timedelta

from lamplighter.core import DayReport, jobs_lines
from lamplighter.ports import EventLog, Failure, JobLedger

# Events read at a time. None is kept once it is counted.
_BATCH = 1_000


async def day_lines(log: EventLog, ledger: JobLedger, day: str) -> list[str] | Failure:
    """Give the report of `day`, written as YYYY-MM-DD, from the log and the ledger."""
    lines = await _log_lines(log, day)
    if isinstance(lines, Failure):
        return lines
    next_day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    rows = await ledger.due_between(f"{day}T00:00:00.000Z", f"{next_day}T00:00:00.000Z")
    if isinstance(rows, Failure):
        return rows
    return [*lines, *jobs_lines(rows)]


async def _log_lines(log: EventLog, day: str) -> list[str] | Failure:
    report = DayReport(day)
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
