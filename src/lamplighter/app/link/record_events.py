"""`record.events`: the log's events as saved, for the Developer page.

Every other screen reads the records the fold makes, so a change to a
payload never breaks them. This page alone shows the payloads themselves.
"""

import json
from collections.abc import Sequence

from lamplighter.app.link.context import LinkContext
from lamplighter.ports import Event, EventLog, Failure, is_id
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import FRAME_BYTES, PAGE, Refusal, refusal

BAD_LIMIT = "limit: must be 1 or more."
BAD_AFTER = "after: must be 0 or more."
# A page's payloads together stay under half a line, so the answer's
# other fields and the envelope always fit beside them.
PAGE_BYTES = FRAME_BYTES // 2
# A payload this large could never be sent in a line beside anything else.
# It is shown as its size, so the pages after it can still be read.
NOT_SHOWN = "This payload is {size:,} bytes, too large to show here."


async def record_events(
    context: LinkContext, params: records.RecordEventsParams
) -> records.RecordEventsReturns | Refusal | Failure:
    """Give a page of events after `after`, in `pos` order: a session's, a run's or all.

    `session` and `run` each narrow the events, and both together give
    the events that are in each. An id that names nothing gives no events.
    The page ends at `limit` events, or sooner when the payloads would
    not fit one line beside each other: `more` then says there are more.
    An event saved after the place the answer is read at is left for the
    next page.
    """
    asked = _asked(params)
    if isinstance(asked, Refusal):
        return asked
    limit, after = asked
    # Taken first, so an event saved after it comes on the next page.
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await _events(context.log, params, after, limit + 1, head)
    if isinstance(found, Failure):
        return found
    page = _page([_saved(event) for event in found[:limit]])
    return records.RecordEventsReturns(
        events=page,
        more=len(page) < len(found),
        at_pos=head,
    )


async def _events(
    log: EventLog,
    params: records.RecordEventsParams,
    after: int,
    most: int,
    head: int,
) -> Sequence[Event] | Failure:
    # Up to `most` events the filters keep, after `after` and up to `head`.
    if params.session is None and params.run is None:
        tail = await log.tail(after, most)
        if isinstance(tail, Failure):
            return tail
        return [event for event in tail if event.pos <= head]
    session_id = await _session_asked(log, params)
    if session_id is None or isinstance(session_id, Failure):
        return [] if session_id is None else session_id
    read = await log.read(session_id, 0)
    if isinstance(read, Failure):
        return read
    kept = [
        event
        for event in read
        if after < event.pos <= head and (params.run in (None, event.run_id))
    ]
    return kept[:most]


async def _session_asked(
    log: EventLog, params: records.RecordEventsParams
) -> str | None | Failure:
    # The one session whose events can match, or None when none can.
    if params.run is None:
        return params.session if params.session and is_id(params.session) else None
    if not is_id(params.run):
        return None
    started_in = await log.session_of_run(params.run)
    if isinstance(started_in, Failure) or started_in is None:
        return started_in
    if params.session is not None and params.session != started_in:
        return None
    return started_in


def _page(saved: Sequence[records.SavedEvent]) -> tuple[records.SavedEvent, ...]:
    # The first event always goes in, so a page never comes back empty
    # while there are events after it.
    taken: list[records.SavedEvent] = []
    size = 0
    for event in saved:
        size += len(_shown_bytes(event.payload))
        if taken and size > PAGE_BYTES:
            break
        taken.append(event)
    return tuple(taken)


def _saved(event: Event) -> records.SavedEvent:
    shown = _shown_bytes(event.payload)
    payload: JsonObject = (
        event.payload
        if len(shown) <= PAGE_BYTES
        else {"not_shown": NOT_SHOWN.format(size=len(shown))}
    )
    return records.SavedEvent(
        pos=event.pos,
        session=event.session_id,
        seq=event.seq,
        event_type=event.type,
        v=event.v,
        at=event.at,
        payload=payload,
    )


def _shown_bytes(payload: JsonValue) -> bytes:
    # The bytes the payload takes in a line, which the socket writes as
    # UTF-8 with no spaces.
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return text.encode("utf-8")


def _asked(params: records.RecordEventsParams) -> tuple[int, int] | Refusal:
    limit = PAGE if params.limit is None else min(params.limit, PAGE)
    if limit < 1:
        return refusal("bad_request", BAD_LIMIT)
    after = 0 if params.after is None else params.after
    if after < 0:
        return refusal("bad_request", BAD_AFTER)
    return limit, after
