"""`record.decisions`: the safety record, newest first, with its counts for a period.

Every call the rules decided is a row: allowed, asked or denied, with its
rule, the detector's flag on what it read, and for a question how it
ended. Every change of a session's mode is a row too. The rows are folded
from each session's events as the timeline folds them, so the record says
what the chat says.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import session_events
from lamplighter.core.event_types import MODE_CHANGED
from lamplighter.core.link import SessionFold, timeline_of
from lamplighter.ports import Event, Failure, SessionInfo, is_time_text, side_log_id
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import PAGE, Refusal, refusal

BAD_LIMIT = "limit: must be 1 or more."
BAD_CURSOR = "cursor: not one this service gave."
BAD_TIME = "{name}: not a time in the saved form."
# A call the rules never reached was not decided.
_DECIDED = ("allow", "ask", "deny")


@dataclass(frozen=True)
class _Row:
    """One row, and the place that orders it: its time, then a key of its own."""

    at: str
    key: str
    row: records.DecisionRow


@dataclass(frozen=True)
class _Asked:
    limit: int
    after: tuple[str, str] | None


async def record_decisions(
    context: LinkContext, params: records.RecordDecisionsParams
) -> records.RecordDecisionsReturns | Refusal | Failure:
    """Give a page of the period's rows, newest first, and the period's counts.

    `from` and `to` bound the period, each end included; with neither it
    is the whole record. `rule` keeps one rule's rows on the page. The
    counts are the whole period's, every rule's, so a page of one rule
    still shows how it stands among the others. The cursor is the time
    and key of the last row of the page before, so a page never moves.
    """
    asked = _asked(params)
    if isinstance(asked, Refusal):
        return asked
    # Taken first, so a decision saved after it comes on the stream.
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    rows = await _period_rows(context, params, head)
    if isinstance(rows, Failure):
        return rows
    kept = [
        row
        for row in sorted(rows, key=_place, reverse=True)
        if (params.rule is None or row.row.rule == params.rule)
        and (asked.after is None or _place(row) < asked.after)
    ]
    page = kept[: asked.limit]
    return records.RecordDecisionsReturns(
        rows=tuple(row.row for row in page),
        by_rule=dict(Counter(r.row.rule for r in rows if r.row.rule is not None)),
        by_ending=dict(Counter(r.row.ending for r in rows if r.row.ending is not None)),
        next="|".join(_place(page[-1])) if len(kept) > asked.limit else None,
        at_pos=head,
    )


async def _period_rows(
    context: LinkContext, params: records.RecordDecisionsParams, head: int
) -> list[_Row] | Failure:
    infos = await context.log.sessions(None)
    if isinstance(infos, Failure):
        return infos
    found: list[_Row] = []
    for session_id in _sessions_since(infos, params.from_):
        parts = context.feed.parts
        read = await session_events(parts.log, parts.outside, session_id, head + 1)
        if isinstance(read, Failure):
            return read
        found.extend(
            row
            for row in _rows_of(session_id, *read)
            if (params.from_ is None or row.at >= params.from_)
            and (params.to is None or row.at <= params.to)
        )
    return found


def _sessions_since(infos: Sequence[SessionInfo], start: str | None) -> list[str]:
    # Each session whose own stream or side log was written in the period.
    # A side log is read with its session, never as a session of its own.
    last_at = {info.session_id: info.last_at for info in infos}
    sides = {side_log_id(stream) for stream in last_at}
    return [
        stream
        for stream, at in last_at.items()
        if stream not in sides
        and (start is None or max(at, last_at.get(side_log_id(stream), "")) >= start)
    ]


def _rows_of(session_id: str, fold: SessionFold, events: Sequence[Event]) -> list[_Row]:
    timeline = timeline_of(fold, events)
    questions = {
        item.step: item for item in timeline.items if isinstance(item, records.Question)
    }
    steps = [
        _step_row(session_id, item, questions.get(item.id))
        for item in timeline.items
        if isinstance(item, records.StepItem) and item.decision in _DECIDED
    ]
    modes = [
        _mode_row(session_id, event) for event in events if event.type == MODE_CHANGED
    ]
    return [*steps, *modes]


def _step_row(
    session_id: str, step: records.StepItem, question: records.Question | None
) -> _Row:
    row = records.DecisionRow(
        at=step.at,
        session=session_id,
        run=step.run,
        step=step.id,
        tool=step.tool,
        action_class=step.action_class,
        decision=step.decision,
        rule=step.rule,
        strong=None if question is None else question.why_strong,
        ending=None if question is None else question.ending,
        flagged=step.flagged,
        mode_to=None,
    )
    return _Row(step.at, f"{session_id}:{step.id}", row)


def _mode_row(session_id: str, event: Event) -> _Row:
    # The change is saved in the session's side log, and is about the session.
    row = records.DecisionRow(
        at=event.at,
        session=session_id,
        run=None,
        step=None,
        tool=None,
        action_class=None,
        decision=None,
        rule=None,
        strong=None,
        ending=None,
        flagged=False,
        mode_to=cast(records.PermissionMode, event.payload["to"]),
    )
    return _Row(event.at, f"{session_id}:{event.event_id}", row)


def _place(row: _Row) -> tuple[str, str]:
    # Saved times are all in one form, so they order as text.
    return row.at, row.key


def _asked(params: records.RecordDecisionsParams) -> _Asked | Refusal:
    limit = PAGE if params.limit is None else min(params.limit, PAGE)
    if limit < 1:
        return refusal("bad_request", BAD_LIMIT)
    for name, value in (("from", params.from_), ("to", params.to)):
        # Saved times are compared as text, so only the saved form is taken:
        # any other spelling of a time would compare wrong.
        if value is not None and not is_time_text(value):
            return refusal("bad_request", BAD_TIME.format(name=name))
    if params.cursor is None:
        return _Asked(limit, None)
    at, mark, key = params.cursor.partition("|")
    if not is_time_text(at) or not mark or not key:
        return refusal("bad_request", BAD_CURSOR)
    return _Asked(limit, (at, key))
