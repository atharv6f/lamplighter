"""Long work as the owner link shows it: each row as a record, the list, and its mark.

The list holds the work running now and the work that ended in the last
day, newest first. A client needs no older one: an ended row is kept a
while longer, so `operation.get` still finds it.
"""

import hashlib
from collections.abc import Sequence
from datetime import datetime, timedelta

from lamplighter.core.link.marked_text import marked
from lamplighter.ports import Failure, OperationRow, canonical_json, utc_text
from lamplighter.ports import owner_records as records

# How long ended work stays in the list and in its mark.
ENDED_SHOWN = timedelta(hours=24)

# The reason a failure gets when it names none of its own. Only one does:
# the failure of work the service stopped before it ended, which the next
# start gives every row still running. The contract names no reason for
# that, and this one says what happened: the service stopped.
CUT_OFF_REASON = "service_fault"


def operation_of(row: OperationRow) -> records.Operation:
    """Give a saved row as the record a client reads.

    Its line is the harness's own words, since the work writes it.
    """
    return records.Operation(
        id=row.operation_id,
        started_by=row.started_by,
        state=row.state,
        started_at=row.started_at,
        ended_at=row.ended_at,
        done=row.done,
        of=row.of,
        line=None if row.line is None else marked(row.line, "harness"),
        failure=None if row.failure is None else error_of(row.failure),
        result=row.result,
    )


def error_of(failure: Failure) -> records.ErrorData:
    """Give the failure work ended with as a client reads it, without its detail.

    The work's own refusal is saved with its reason in the detail, and
    keeps it. The detail itself never reaches a client.
    """
    reason = failure.detail.get("reason")
    if not isinstance(reason, str) or reason not in records.REASONS:
        reason = CUT_OFF_REASON
    return records.ErrorData(
        kind=failure.kind,
        effect=failure.effect,
        reason=reason,
        message=marked(failure.message, "harness"),
        retry_after_ms=failure.retry_after_ms,
    )


def operations_listed(
    rows: Sequence[OperationRow], now: datetime
) -> tuple[OperationRow, ...]:
    """Give the rows running now and those that ended within a day, newest first.

    `rows` come oldest first, as the store gives them.
    """
    since = utc_text(now - ENDED_SHOWN)
    shown = [
        row
        for row in rows
        if row.state == "running"
        or (row.ended_at is not None and row.ended_at >= since)
    ]
    return tuple(reversed(shown))


def operations_mark(rows: Sequence[OperationRow]) -> str:
    """Give the mark of the list: it moves when work starts, ends, or leaves the list.

    Progress does not move it: each piece of work's own signal carries that.
    """
    shown = [[row.operation_id, row.state] for row in rows]
    return hashlib.sha256(canonical_json(shown).encode("utf-8")).hexdigest()
