"""The capability `notices`: the service's notices, newest first, a page at a time."""

from collections.abc import Callable, Mapping

from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.core.event_types import NOTICE_SAVED, SESSION_DELETED
from lamplighter.core.link import deleted_notice_of, notice_of
from lamplighter.ports import Event, Failure, service_session_id
from lamplighter.ports.owner_link import PAGE, Refusal, refusal
from lamplighter.ports.owner_records import Notice, NoticeListParams, NoticeListReturns

# A seq this service gave has at most this many digits: a store's seq fits
# in 64 bits.
_MOST_DIGITS = 19

# The events of the service's session that are notices, and how each is
# read. A session's delete is its own notice.
_NOTICE_OF: Mapping[str, Callable[[Event], Notice | None]] = {
    NOTICE_SAVED: notice_of,
    SESSION_DELETED: deleted_notice_of,
}


async def notice_list(
    context: LinkContext, params: NoticeListParams
) -> NoticeListReturns | Refusal | Failure:
    """Give a page of notices, newest first, as of the place the answer was read at.

    The cursor is the seq of the oldest notice on the page before, so a
    notice saved later never moves a page that is still to come.
    """
    before = _before(params.cursor)
    if isinstance(before, Refusal):
        return before
    limit = PAGE if params.limit is None else min(params.limit, PAGE)
    if limit < 1:
        return refusal("bad_request", "limit: must be 1 or more.")
    # Taken first, so a notice saved after it comes on the stream and
    # not twice.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    events = await context.log.read(service_session_id(), 0)
    if isinstance(events, Failure):
        return events
    found: list[tuple[int, Notice]] = []
    for event in reversed(events):
        read = _NOTICE_OF.get(event.type)
        if event.pos > at_pos or read is None:
            continue
        if before is not None and event.seq >= before:
            continue
        notice = read(event)
        if notice is not None:
            found.append((event.seq, notice))
        # One past the page says whether there is more.
        if len(found) > limit:
            break
    page = found[:limit]
    more = len(found) > limit
    return NoticeListReturns(
        notices=tuple(notice for _, notice in page),
        next=str(page[-1][0]) if more else None,
        at_pos=at_pos,
    )


def _before(cursor: str | None) -> int | None | Refusal:
    # The seq a page starts before, from a cursor this service gave.
    if cursor is None:
        return None
    if not cursor.isdecimal() or not cursor.isascii() or len(cursor) > _MOST_DIGITS:
        return refusal("bad_request", "cursor: not one this service gave.")
    return int(cursor)


READS: Mapping[str, ReadHandler] = {"notice.list": notice_list}
