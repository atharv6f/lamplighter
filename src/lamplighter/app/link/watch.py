"""The capability `watch`: a client's snapshot, and the stream that follows it."""

from collections.abc import Callable

from lamplighter.app.link.attention import attention_now
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold
from lamplighter.app.link.marks import every_mark
from lamplighter.app.link.session_now import starting_mode_shown
from lamplighter.app.link.stream import LinkWatch
from lamplighter.core.link import (
    SessionFold,
    is_waiting,
    now_of,
    question_as_sent,
    session_mode,
    waiting_as_sent,
    waiting_message,
)
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Watch


async def open_watch(
    context: LinkContext,
    after_pos: int | None,
    fault: Callable[[Failure | Exception], None],
) -> tuple[Watch, LinkWatch] | Failure:
    """Give the snapshot as of the log's newest place, and start the stream after it.

    The stream is given twice: in the watch for the client, and as the
    connection's own, which it ends on `watch.close`.

    The stream starts at `after_pos`, or at the newest place when the
    client holds none. A place beyond the newest cannot come from this
    store, so the client is told to start over from the newest.
    """
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    status = await context.status()
    if isinstance(status, Failure):
        return status
    questions = await _open_questions(context, head)
    if isinstance(questions, Failure):
        return questions
    waiting = await waiting_at(context, head)
    if isinstance(waiting, Failure):
        return waiting
    attention = await attention_now(context)
    if isinstance(attention, Failure):
        return attention
    revs = await every_mark(context)
    if isinstance(revs, Failure):
        return revs
    start_over = after_pos is not None and after_pos > head
    snapshot = records.WatchOpenReturns(
        head_pos=head,
        start_over=start_over,
        status=status,
        questions=questions,
        attention=attention,
        waiting=waiting,
        revs=revs,
    )
    place = head if after_pos is None or start_over else after_pos
    stream = LinkWatch(context.feed, context.signals, snapshot, place, fault)
    stream.start()
    return Watch(snapshot=snapshot, stream=stream), stream


async def _open_questions(
    context: LinkContext, head: int
) -> tuple[records.Question, ...] | Failure:
    # A question is open only in a run that has not ended, so only the
    # unfinished sessions are read. They are listed after `head` was read:
    # a session that ended in between sends its question's end in the
    # stream, which starts at `head`.
    infos = await context.log.sessions("unfinished")
    if isinstance(infos, Failure):
        return infos
    parts = context.feed.parts
    folds: list[SessionFold] = []
    for info in infos:
        found = await built_fold(parts.log, parts.outside, info.session_id, head + 1)
        if isinstance(found, Failure):
            return found
        folds.append(found)
    service = await parts.service_now()
    if isinstance(service, Failure):
        return service
    now = now_of(service, folds)
    return tuple(
        question_as_sent(found.question, now)
        for found in folds
        if found.question is not None
    )


async def waiting_now(
    context: LinkContext,
) -> tuple[records.WaitingMessage, ...] | Failure:
    """Give every message that waits for a worker now, each with its session."""
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    return await waiting_at(context, head)


async def waiting_at(
    context: LinkContext, head: int
) -> tuple[records.WaitingMessage, ...] | Failure:
    """Give every message that waits for a worker, each with its session as of `head`.

    A message that starts its session comes with a session made from it.
    The feed's own folds may be behind `head`, and the stream sends
    nothing at or before it, so each session is folded here.
    """
    pending = await context.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    parts = context.feed.parts
    folds: list[SessionFold] = []
    messages: list[records.WaitingMessage] = []
    built: dict[str, SessionFold] = {}
    for entry in filter(is_waiting, pending):
        session_id = entry.inbound.conversation
        found = built.get(session_id) or await built_fold(
            parts.log, parts.outside, session_id, head + 1
        )
        if isinstance(found, Failure):
            return found
        built[session_id] = found
        if found.session is None:
            mode = await starting_mode_shown(context, entry, head)
            if isinstance(mode, Failure):
                return mode
        else:
            # Its own mode is shown; this one is not read.
            mode = session_mode(found)
        made = waiting_message(entry.inbound, found, mode)
        session = made.session if found.session is None else found.session
        folds.append(found)
        messages.append(records.WaitingMessage(session=session, message=made.message))
    service = await parts.service_now()
    if isinstance(service, Failure):
        return service
    now = now_of(service, folds)
    return tuple(waiting_as_sent(message, now) for message in messages)
