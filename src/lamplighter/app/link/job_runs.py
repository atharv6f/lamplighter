"""The run ledger over the owner link: its rows a page at a time, and its mark.

Every time a job was due has a row, whether or not it ran. A row that ran
names its session, whose newest run the feed has folded.
"""

import dataclasses
from collections.abc import Mapping

from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core.link import job_runs_mark, occurrence_record
from lamplighter.ports import (
    RUN_STARTED,
    Failure,
    OccurrenceRow,
    RowsQuery,
    is_time_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import PAGE, Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    JobRunsParams,
    JobRunsReturns,
)

# The runs a job starts in its occurrence's session: its own, and each
# repair of it. Your replies there are runs too, and are not its tries.
_JOB_TRIGGERS = ("job", "repair")
# A key is a job id, `@`, a time and at most `#by_hand`: well under this.
_MOST_KEY_CHARS = 200


async def job_runs(
    context: LinkContext, params: JobRunsParams
) -> JobRunsReturns | Refusal | Failure:
    """Give a page of the ledger's rows, newest first, with each one's newest run.

    The cursor names the last row of the page before, so a row written
    later never moves a page that is still to come.
    """
    query = _query_of(params)
    if isinstance(query, Refusal):
        return query
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    ledger = context.own.get(JobsParts).ledger
    # One past the page says whether there is more.
    rows = await ledger.page(dataclasses.replace(query, limit=query.limit + 1))
    if isinstance(rows, Failure):
        return rows
    page = rows[: query.limit]
    occurrences: list[records.Occurrence] = []
    runs: list[records.Run] = []
    for row in page:
        found = await occurrence_now(context, row)
        if isinstance(found, Failure):
            return found
        occurrence, run = found
        occurrences.append(occurrence)
        if run is not None:
            runs.append(run)
    rev = await _job_runs_rev(context)
    if isinstance(rev, Failure):
        return rev
    last = page[-1] if len(rows) > query.limit else None
    return JobRunsReturns(
        occurrences=tuple(occurrences),
        runs=tuple(runs),
        next=None if last is None else f"{last.due_at} {last.key}",
        rev=rev,
        at_pos=at_pos,
    )


def _query_of(params: JobRunsParams) -> RowsQuery | Refusal:
    limit = PAGE if params.limit is None else min(params.limit, PAGE)
    if limit < 1:
        return refusal("bad_request", "limit: must be 1 or more.")
    for name, value in (("from", params.from_), ("to", params.to)):
        # Saved times are compared as text, so only the one saved form is
        # taken: any other spelling of a time would compare wrong.
        if value is not None and not is_time_text(value):
            return refusal("bad_request", f"{name}: not a time in the saved form.")
    older_than = _place_of(params.cursor)
    if isinstance(older_than, Refusal):
        return older_than
    return RowsQuery(
        job_id=params.job,
        states=params.states,
        start=params.from_,
        end=params.to,
        older_than=older_than,
        limit=limit,
    )


def _place_of(cursor: str | None) -> tuple[str, str] | None | Refusal:
    # The due time and key of the last row of the page before, from a
    # cursor this service gave.
    if cursor is None:
        return None
    due_at, _, key = cursor.partition(" ")
    if not is_time_text(due_at) or not 0 < len(key) <= _MOST_KEY_CHARS:
        return refusal("bad_request", "cursor: not one this service gave.")
    return due_at, key


async def occurrence_now(
    context: LinkContext, row: OccurrenceRow
) -> tuple[records.Occurrence, records.Run | None] | Failure:
    """Give a ledger row as the link shows it, with its session's newest run.

    A row that never ran has no session, no run and no tries.
    """
    if row.session_id is None:
        return occurrence_record(row, None, 0), None
    fold = await context.feed.fold_of(row.session_id)
    if isinstance(fold, Failure):
        return fold
    events = await context.log.read(row.session_id, 0)
    if isinstance(events, Failure):
        return events
    tries = sum(
        1
        for event in events
        if event.type == RUN_STARTED and event.payload.get("trigger") in _JOB_TRIGGERS
    )
    return occurrence_record(row, fold.run, tries), fold.run


async def _job_runs_rev(context: LinkContext) -> str | Failure:
    parts = context.own.find(JobsParts)
    if parts is None:
        # A link with no jobs wired, a test's, has an empty ledger.
        return job_runs_mark(0, ())
    rows = await parts.ledger.count()
    if isinstance(rows, Failure):
        return rows
    unsettled = await parts.ledger.unsettled()
    if isinstance(unsettled, Failure):
        return unsettled
    still_open: list[tuple[OccurrenceRow, records.Run | None]] = []
    for row in unsettled:
        if row.session_id is None:
            still_open.append((row, None))
            continue
        fold = await context.feed.fold_of(row.session_id)
        if isinstance(fold, Failure):
            return fold
        still_open.append((row, fold.run))
    return job_runs_mark(rows, still_open)


READS: Mapping[str, ReadHandler] = {"job.runs": job_runs}

MARKS: Mapping[CollectionName, MarkOf] = {"job_runs": _job_runs_rev}
