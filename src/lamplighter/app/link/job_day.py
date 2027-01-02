"""A day of your jobs over the owner link: its rows and times, and Activity's board.

A day is yours: it runs from midnight to midnight in the zone your times
are shown in, UTC when you set none. The rows come from the run ledger,
and the times still to come from how your jobs are set up. The board's Up next
is about now, whatever day is asked: each job's next time, however far off.
"""

from collections.abc import Mapping
from datetime import datetime

from lamplighter.app.link.attention import attention_now
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.job_runs import occurrence_now
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.owner import zone_in_use
from lamplighter.app.saved_jobs import jobs_with_a_page
from lamplighter.core.job_runs import job_of
from lamplighter.core.link import day_span, due_times, next_times
from lamplighter.ports import Failure, utc_text
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ActivityBoardParams,
    ActivityBoardReturns,
    JobDayParams,
    JobDayReturns,
)

# The states of a row whose job did not run at that time.
_DID_NOT_RUN = ("skipped", "refused")


async def job_day(
    context: LinkContext, params: JobDayParams
) -> JobDayReturns | Refusal | Failure:
    """Give every row due on the day, and the times still due on it, soonest first."""
    span = _span_of(context, params.day)
    if isinstance(span, Refusal):
        return span
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    rows = await _day_rows(context, span)
    if isinstance(rows, Failure):
        return rows
    upcoming = await _still_due(context, span)
    if isinstance(upcoming, Failure):
        return upcoming
    return JobDayReturns(
        occurrences=tuple(occurrence for occurrence, _ in rows),
        upcoming=upcoming,
        at_pos=at_pos,
    )


async def activity_board(
    context: LinkContext, params: ActivityBoardParams
) -> ActivityBoardReturns | Refusal | Failure:
    """Give Activity's five columns for the day, all read at one place in the log.

    Done holds only runs whose check passed: a run that failed, was
    stopped or could not be checked needs you, and is never done. Up next
    holds each job's next time, whatever day is asked, so a job set up
    tonight for tomorrow shows there. It does not look at the day: when the
    owner set no zone, the service's day is UTC's and the app's is the
    Mac's, so "has this day ended" would have two answers.
    """
    span = _span_of(context, params.day)
    if isinstance(span, Refusal):
        return span
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    rows = await _day_rows(context, span)
    if isinstance(rows, Failure):
        return rows
    up_next = await _up_next(context)
    if isinstance(up_next, Failure):
        return up_next
    status = await context.status()
    if isinstance(status, Failure):
        return status
    needs_you = await attention_now(context)
    if isinstance(needs_you, Failure):
        return needs_you
    return ActivityBoardReturns(
        up_next=up_next,
        running=status.working,
        # Questions first, each kind oldest first as the list keeps them.
        needs_you=tuple(sorted(needs_you, key=lambda entry: entry.kind != "question")),
        done=tuple(run for _, run in rows if run is not None and _passed(run)),
        did_not_run=tuple(o for o, _ in rows if o.state in _DID_NOT_RUN),
        at_pos=at_pos,
    )


def _span_of(context: LinkContext, day: str) -> tuple[datetime, datetime] | Refusal:
    span = day_span(day, zone_in_use(context.settings.held.get()))
    if span is None:
        return refusal("bad_request", "day: not a day written 2026-12-09.")
    return span


async def _day_rows(
    context: LinkContext, span: tuple[datetime, datetime]
) -> list[tuple[records.Occurrence, records.Run | None]] | Failure:
    # Each row due on the day, oldest first, with its session's newest run.
    start, end = span
    ledger = context.own.get(JobsParts).ledger
    # The ledger keeps times as UTC text, compared as text.
    rows = await ledger.due_between(utc_text(start), utc_text(end))
    if isinstance(rows, Failure):
        return rows
    found: list[tuple[records.Occurrence, records.Run | None]] = []
    for row in rows:
        if job_of(row).watch is not None:
            # A check tells what it found in its chat, and its looks are shown nowhere.
            continue
        each = await occurrence_now(context, row)
        if isinstance(each, Failure):
            return each
        found.append(each)
    return found


async def _still_due(
    context: LinkContext, span: tuple[datetime, datetime]
) -> tuple[records.DueTime, ...] | Failure:
    # A time already past is in the ledger, or will be at the next tick.
    parts = context.own.get(JobsParts)
    jobs = await jobs_with_a_page(parts.saved)
    if isinstance(jobs, Failure):
        return jobs
    skips = await parts.ledger.skips()
    if isinstance(skips, Failure):
        return skips
    skipped = {(skip.job_id, skip.due_at) for skip in skips}
    start, end = span
    return due_times(jobs, max(start, context.clock.now()), end, skipped)


async def _up_next(context: LinkContext) -> tuple[records.DueTime, ...] | Failure:
    # The same next time as each job's own record gives, so Up next and
    # the Jobs page agree.
    parts = context.own.get(JobsParts)
    jobs = await jobs_with_a_page(parts.saved)
    if isinstance(jobs, Failure):
        return jobs
    skips = await parts.ledger.skips()
    if isinstance(skips, Failure):
        return skips
    skipped = {(skip.job_id, skip.due_at) for skip in skips}
    return next_times(jobs, context.clock.now(), skipped)


def _passed(run: records.Run) -> bool:
    return run.verdict is not None and run.verdict.outcome == "pass"


READS: Mapping[str, ReadHandler] = {
    "job.day": job_day,
    "activity.board": activity_board,
}
