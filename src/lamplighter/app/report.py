"""The report command: what one day in UTC cost, used and got wrong, from the log."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from lamplighter.core import DayReport, MemoryDay, audit_due, jobs_lines
from lamplighter.ports import (
    AuditRow,
    EventLog,
    ExperimentLedger,
    Failure,
    JobLedger,
    MemoryStore,
)

# Events read at a time. None is kept once it is counted.
_BATCH = 1_000
AUDIT_DUE = "The weekly audit is due: lamplighter audit"


@dataclass(frozen=True)
class ReadDay:
    """A day's counts, and its report's lines as the command prints them."""

    counts: DayReport
    lines: list[str]


async def day_lines(
    log: EventLog,
    memory: MemoryStore,
    ledger: JobLedger,
    day: str,
    audit: str | None,
    connectors: list[str] | None,
) -> list[str] | Failure:
    """Give the report of `day`, written as YYYY-MM-DD, from the log and the ledger.

    `audit` is the line about the weekly audit shown under Checks, or None.
    The memory section follows the jobs, with one read of the memory store.
    `connectors` holds a line for each server that needs you now, or is
    None when no server is set up: the Connectors section ends the report,
    and is left out when no server is set up and none was called that day.
    """
    read = await read_day(log, memory, ledger, day, audit, connectors)
    return read if isinstance(read, Failure) else read.lines


async def read_day(
    log: EventLog,
    memory: MemoryStore,
    ledger: JobLedger,
    day: str,
    audit: str | None,
    connectors: list[str] | None,
) -> ReadDay | Failure:
    """Give the counts of `day` and its report's lines, as `day_lines` gives them."""
    counted = await _count_log(log, day, audit)
    if isinstance(counted, Failure):
        return counted
    report, remembered = counted
    next_day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    rows = await ledger.due_between(f"{day}T00:00:00.000Z", f"{next_day}T00:00:00.000Z")
    if isinstance(rows, Failure):
        return rows
    memory_lines = remembered.lines(await memory.items())
    connector_lines = _connectors(connectors, report.connector_calls())
    lines = [*report.lines(), *jobs_lines(rows), *memory_lines, *connector_lines]
    return ReadDay(report, lines)


def _connectors(states: list[str] | None, calls: list[str]) -> list[str]:
    # A server removed since the day still shows that day's calls.
    if states is None and not calls:
        return []
    rows = [*(states or []), *calls]
    if not rows:
        return ["Connectors: none"]
    return ["Connectors:", *(f"  {row}" for row in rows)]


async def _count_log(
    log: EventLog, day: str, audit: str | None
) -> tuple[DayReport, MemoryDay] | Failure:
    # One read of the whole log counts both the day's report and its memory.
    report = DayReport(day, audit)
    remembered = MemoryDay(day)
    after = 0
    while True:
        events = await log.tail(after, _BATCH)
        if isinstance(events, Failure):
            return events
        if not events:
            return report, remembered
        for event in events:
            report.count(event)
            remembered.count(event)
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
