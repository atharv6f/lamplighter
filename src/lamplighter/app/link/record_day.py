"""`record.day`: the day's report, as `lamplighter report` gives it, with its counts."""

from datetime import date

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import session_events
from lamplighter.app.link.wire_developer import DeveloperParts
from lamplighter.app.report import audit_line, read_day
from lamplighter.core import ModelTotals
from lamplighter.core.link import marked, timeline_of
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

BAD_DAY = "day: write it as 2026-12-09."


async def record_day(
    context: LinkContext, params: records.RecordDayParams
) -> records.RecordDayReturns | Refusal | Failure:
    """Give one UTC day counted from the whole log, and the runs begun or ended in it.

    The lines are the report's day as the command words it: its counts,
    its jobs, its memory, and the day's connector calls. What a connector
    or the improvement loop needs from you now is on their own pages, so
    the lines leave those sections out.
    """
    if not _is_day(params.day):
        return refusal("bad_request", BAD_DAY)
    # Taken first, so what is saved after it comes on the stream.
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    parts = context.own.get(DeveloperParts)
    audit = None if parts.bench is None else await audit_line(parts.bench, params.day)
    read = await read_day(
        context.log, parts.memory, parts.jobs, params.day, audit, None
    )
    if isinstance(read, Failure):
        return read
    runs = await _runs(context, read.counts.runs_of_day(), head)
    if isinstance(runs, Failure):
        return runs
    return records.RecordDayReturns(
        models=tuple(_model_day(totals) for totals in read.counts.model_totals()),
        runs=runs,
        checks=read.counts.verdicts(),
        no_reply_calls=read.counts.no_reply_calls(),
        lines=tuple(marked(line, "harness") for line in read.lines),
        at_pos=head,
    )


async def _runs(
    context: LinkContext, keys: tuple[tuple[str, str], ...], head: int
) -> tuple[records.Run, ...] | Failure:
    # Each session is read once, up to the head, and its runs folded as the
    # stream folds them. A run begun after the head is left for the stream.
    sessions = list(dict.fromkeys(session_id for session_id, _ in keys))
    folded: dict[str, records.Run] = {}
    parts = context.feed.parts
    for session_id in sessions:
        read = await session_events(parts.log, parts.outside, session_id, head + 1)
        if isinstance(read, Failure):
            return read
        folded.update(timeline_of(*read).runs)
    return tuple(folded[run_id] for _, run_id in keys if run_id in folded)


def _model_day(totals: ModelTotals) -> records.ModelDay:
    return records.ModelDay(
        model=totals.model,
        calls=totals.calls,
        seconds=totals.ms / 1000,
        tokens_in=totals.tokens_in,
        tokens_cached=totals.tokens_cached,
        tokens_out=totals.tokens_out,
        cost=totals.cost,
    )


def _is_day(text: str) -> bool:
    # Only the plain form: `fromisoformat` also takes 20261209.
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False
