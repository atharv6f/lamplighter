"""The capability `sessions`: your chats as records, and its tables of calls."""

from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.folding import session_events
from lamplighter.app.link.question_answer import (
    after_answer,
    question_answer,
    question_with_changes,
)
from lamplighter.app.link.question_history import question_history
from lamplighter.app.link.run_again import run_again
from lamplighter.app.link.run_get import run_get
from lamplighter.app.link.run_mark_seen import run_mark_seen
from lamplighter.app.link.session_list import session_list
from lamplighter.app.link.session_now import session_now
from lamplighter.app.link.session_send import (
    after_send,
    after_session_send,
    session_send,
)
from lamplighter.app.link.session_start import session_start
from lamplighter.app.link.session_stop import after_stop, session_stop
from lamplighter.app.link.watch import waiting_at
from lamplighter.core.link import (
    Now,
    Timeline,
    now_of,
    page_around,
    page_before,
    question_as_sent,
    runs_of,
    timeline_of,
)
from lamplighter.ports import (
    Failure,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import PAGE, Refusal, refusal

_NO_SESSION = "No session has that id."

# A place this service gave has at most this many digits: it counts the
# items of one session.
_MOST_DIGITS = 19


async def session_get(
    context: LinkContext, params: records.SessionGetParams
) -> records.SessionGetReturns | Refusal | Failure:
    """Give one session as it is now: begun, or made from its message that waits."""
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, params.session, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return refusal("no_such", _NO_SESSION)
    return records.SessionGetReturns(session=found.session, at_pos=head)


async def session_timeline(
    context: LinkContext, params: records.SessionTimelineParams
) -> records.SessionTimelineReturns | Refusal | Failure:
    """Give a page of a session's timeline as of the place the answer was read at.

    The cursor is the place of the page's first item in the timeline, and
    an item never moves, so an item made later never changes a page that
    is still to come. A session whose first message still waits has an
    empty timeline: the message is in `session.waiting`.
    """
    asked = _page_asked(params)
    if isinstance(asked, Refusal):
        return asked
    limit, before = asked
    # Taken first, so a change saved after it comes on the stream and not
    # twice.
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    parts = context.feed.parts
    read = await session_events(parts.log, parts.outside, params.session, head + 1)
    if isinstance(read, Failure):
        return read
    timeline = timeline_of(*read)
    if timeline.fold.session is None:
        found = await session_now(context, params.session, head)
        if isinstance(found, Failure):
            return found
        if found is None:
            return refusal("no_such", _NO_SESSION)
    page = _page_of(timeline, limit, before, params.around)
    if isinstance(page, Refusal):
        return page
    service = await parts.service_now()
    if isinstance(service, Failure):
        return service
    now = now_of(service, (timeline.fold,))
    items = tuple(_item_as_sent(timeline.items[place], now) for place in page)
    return records.SessionTimelineReturns(
        items=items,
        runs=runs_of(timeline, items),
        earlier=str(page.start) if page.start > 0 else None,
        at_pos=head,
    )


async def session_waiting(
    context: LinkContext, params: records.SessionWaitingParams
) -> records.SessionWaitingReturns | Failure:
    """Give every message that is saved and has not started a run, oldest first."""
    del params
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    waiting = await waiting_at(context, head)
    if isinstance(waiting, Failure):
        return waiting
    return records.SessionWaitingReturns(messages=waiting, at_pos=head)


def _page_asked(
    params: records.SessionTimelineParams,
) -> tuple[int, int | None] | Refusal:
    # The page's length, and the place it ends before, from a cursor this
    # service gave.
    if params.before is not None and params.around is not None:
        return refusal("bad_request", "before, around: give one or neither.")
    limit = PAGE if params.limit is None else min(params.limit, PAGE)
    if limit < 1:
        return refusal("bad_request", "limit: must be 1 or more.")
    cursor = params.before
    if cursor is None:
        return limit, None
    if not cursor.isdecimal() or not cursor.isascii() or len(cursor) > _MOST_DIGITS:
        return refusal("bad_request", "before: not a cursor this service gave.")
    return limit, int(cursor)


def _page_of(
    timeline: Timeline, limit: int, before: int | None, around: str | None
) -> range | Refusal:
    count = len(timeline.items)
    if around is None:
        return page_before(count, limit, before)
    for place, item in enumerate(timeline.items):
        if item.id == around:
            return page_around(count, limit, place)
    return refusal("no_such", "No item of this session has that id.")


def _item_as_sent(item: records.Item, now: Now) -> records.Item:
    # A question is the one item with fields about now. A message in the
    # log has been taken by a run, so safe mode does not keep it.
    if isinstance(item, records.Question):
        return question_as_sent(item, now)
    return item


READS: Mapping[str, ReadHandler] = {
    "session.list": session_list,
    "session.get": session_get,
    "session.timeline": session_timeline,
    "session.waiting": session_waiting,
    "run.get": run_get,
    "question.history": question_history,
    "question.with_changes": question_with_changes,
}

ACTS: Mapping[str, ActRow] = {
    "session.start": ActRow(handler=session_start, after_save=after_send),
    "session.send": ActRow(handler=session_send, after_save=after_session_send),
    "session.stop": ActRow(handler=session_stop, after_save=after_stop),
    "question.answer": ActRow(
        handler=question_answer, after_save=after_answer, on_repeat=after_answer
    ),
    "run.mark_seen": ActRow(handler=run_mark_seen),
    "run.again": ActRow(handler=run_again, after_save=after_send),
}
