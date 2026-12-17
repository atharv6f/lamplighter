"""The capability `sessions`: your chats as records, and what you say in them.

A message from you is an inbox row on the channel `mac`, saved in one
transaction with its request, so a repeat finds it and a kill never
leaves half of it. Nothing after the inbox knows the link: the lanes take
the row as they take a message typed at the terminal.
"""

from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Saved, SavedRefusal
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.folding import built_fold, session_events
from lamplighter.app.link.session_list import session_list
from lamplighter.app.link.session_now import session_now
from lamplighter.app.link.watch import waiting_at
from lamplighter.core.event_types import SESSION_DELETED
from lamplighter.core.link import (
    Now,
    SessionFold,
    Timeline,
    cap_ends_its_run,
    now_of,
    page_around,
    page_before,
    question_as_sent,
    runs_of,
    timeline_of,
)
from lamplighter.ports import (
    ActChange,
    Failure,
    Inbound,
    Sender,
    inbound_event_id,
    service_session_id,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.inbox_check import check_accept
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import PAGE, Refusal, refusal

_NO_SESSION = "No session has that id."

# The channel of every message and press from the owner link.
MAC_CHANNEL = "mac"
# Who sends on it: you, at this Mac, as the terminal names you.
MAC_SENDER = Sender(id="local", verified=True)
_SOURCE = "sessions"

CAP_REACHED = (
    "Today's cap is reached. Your message is saved, and the run it starts ends"
    " at once with nothing done. Run it again once the cap allows."
)
LOCAL_MODEL_DOWN = (
    "This session is private, so it only uses the model on this Mac, and that"
    " model is not answering. Your message is saved, and the run it starts ends"
    " at once with nothing sent off this Mac. Run it again once the model answers."
)
# The start of the name the service's watch gives each model on this Mac:
# "Local model", or "Local model <name>" when there is more than one.
LOCAL_MODEL_PROGRAM = "Local model"
# The sessions you do not talk to: the service's own, which holds its
# notices, and a helper, which only its parent's run talks to.
_NOT_YOURS = {
    "service": "No run ever starts in the service's own session.",
    "helper": "A helper takes no messages. Send to the session that started it.",
}


async def session_send(
    context: LinkContext, params: records.SessionSendParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the save of your message in a session, as an inbox row on `mac`.

    Expected refusals: `no_such` for a session that never was,
    `session_gone` for one deleted, `bad_request` for a session you do not
    talk to or a message the inbox would refuse, `too_large` for one over
    the inbox's bound. At the cap, or in a private session with the model
    on this Mac down, the message is saved and the answer says so. In safe
    mode it is saved and kept, and nothing is refused for what holds now.
    """
    del client
    parts = context.own.get(ChatParts)
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, params.session, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return await _no_session(context, params.session)
    session = found.session
    if session.session_kind in _NOT_YOURS:
        return refusal("bad_request", _NOT_YOURS[session.session_kind])
    now = utc_text(context.clock.now())
    row = mac_message(params.request_id, session, params.text, params.skill, now)
    unfit = _unfit(row, parts.max_record_bytes)
    if unfit is not None:
        return unfit
    service = await context.feed.parts.service_now()
    if isinstance(service, Failure):
        return service
    result = records.SessionSendReturns(
        message=inbound_event_id(MAC_CHANNEL, params.request_id),
        kept=service.safe,
        at_pos=0,
    )
    change = ActChange(accept=(row,))
    why = None if service.safe else await _why_it_ends(context, parts, session, head)
    if isinstance(why, Failure):
        return why
    way = Saved(change, result) if why is None else SavedRefusal(change, why)
    return Plan(way, state="", session_id=params.session)


async def after_send(
    context: LinkContext, params: records.SessionSendParams, answer: JsonObject
) -> JsonObject:
    """Wake the lanes for the saved row, and tell the watches a message waits.

    It runs after a message saved at the cap too: the row waits all the
    same, and the lane ends its run.
    """
    del params
    context.own.get(ChatParts).wake_lanes()
    context.signals.waiting_changed()
    return answer


def mac_message(
    request_id: str, session: records.Session, text: str, skill: str | None, now: str
) -> Inbound:
    """Give your message to a session as its inbox row on `mac`.

    Its native id is the request's, so a repeat names the same row and
    the same message item. A message to a private session is private too.
    """
    return Inbound(
        channel=MAC_CHANNEL,
        native_id=request_id,
        conversation=session.id,
        sender=MAC_SENDER,
        kind="message",
        text=text,
        sent_at=now,
        received_at=now,
        private=session.private,
        skill=skill,
    )


def _unfit(row: Inbound, max_record_bytes: int) -> Refusal | None:
    # Checked by the inbox's own rule before the save, so nothing is
    # dropped after the act is taken.
    problem = check_accept(row, max_record_bytes, _SOURCE)
    if problem is None:
        return None
    if problem.kind == "too_large":
        return refusal("too_large", f"The message is over {max_record_bytes} bytes.")
    return refusal("bad_request", problem.message)


async def _no_session(context: LinkContext, session_id: str) -> Refusal | Failure:
    # A deleted session has its record in the service's own session, and
    # a message never brings its id back.
    events = await context.log.read(service_session_id(), 0)
    if isinstance(events, Failure):
        return events
    for event in events:
        if event.type == SESSION_DELETED and event.payload.get("session") == session_id:
            return refusal("session_gone", "That session was deleted.")
    return refusal("no_such", _NO_SESSION)


async def _why_it_ends(
    context: LinkContext, parts: ChatParts, session: records.Session, head: int
) -> Refusal | None | Failure:
    # Why the run the message goes to would end at once, or None. The
    # watch's last answer is read, so the act lock never waits on a
    # program that does not answer.
    if session.private:
        up = await _local_model_up(context)
        if isinstance(up, Failure):
            return up
        if not up:
            return refusal("local_model_down", LOCAL_MODEL_DOWN)
    used = await parts.day.used()
    if isinstance(used, Failure):
        return used
    caps = parts.day.caps
    if cap_ends_its_run(used, caps, starts_run=False):
        return refusal("cap_reached", CAP_REACHED)
    if not cap_ends_its_run(used, caps, starts_run=True):
        return None
    # Only the runs cap is reached: it ends the run only if the message
    # starts one.
    opens = await _starts_run(context, session.id, head)
    if isinstance(opens, Failure):
        return opens
    return refusal("cap_reached", CAP_REACHED) if opens else None


async def _local_model_up(context: LinkContext) -> bool | Failure:
    # Whether a model on this Mac answers, by the service's own watch of
    # the programs beside it, as the status shows you. With none set up,
    # none answers.
    status = await context.status()
    if isinstance(status, Failure):
        return status
    return any(
        program.name.startswith(LOCAL_MODEL_PROGRAM) and program.down_since is None
        for program in status.programs
    )


async def _starts_run(
    context: LinkContext, session_id: str, head: int
) -> bool | Failure:
    # A message to a session with a run open joins that run.
    parts = context.feed.parts
    fold = await built_fold(parts.log, parts.outside, session_id, head + 1)
    if isinstance(fold, Failure):
        return fold
    return not _run_open(fold)


def _run_open(fold: SessionFold) -> bool:
    return fold.run is not None and fold.run.state != "ended"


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
}

ACTS: Mapping[str, ActRow] = {
    "session.send": ActRow(handler=session_send, after_save=after_send),
}
