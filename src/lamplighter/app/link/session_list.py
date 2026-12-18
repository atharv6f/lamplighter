"""`session.list`: your sessions, newest activity first, a page at a time."""

from collections.abc import Iterable

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.app.link.watch import waiting_at
from lamplighter.core.link import now_of, session_as_sent
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import PAGE, Refusal, refusal

# The kinds listed when the call names none: the sessions you talk to.
LISTED_KINDS: frozenset[records.SessionKind] = frozenset({"chat", "coding", "review"})

# Where a page starts: after the session with this newest time and id.
type _After = tuple[str, str]


async def session_list(
    context: LinkContext, params: records.SessionListParams
) -> records.SessionListReturns | Refusal | Failure:
    """Give a page of sessions, newest activity first, ties by id.

    A session whose first message still waits is in the list too, made
    from that message. The cursor is the newest time and the id of the
    last session on the page before, so the next page starts after it
    whatever is saved meanwhile. A session that moves up with new activity
    while you page arrives on the stream.
    """
    asked = _asked(params)
    if isinstance(asked, Refusal):
        return asked
    limit, after = asked
    # Taken first: an event saved after it is in a fold read later, and
    # comes again on the stream, which starts here. Nothing is missed.
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await _every_session(context, head)
    if isinstance(found, Failure):
        return found
    kinds = LISTED_KINDS if params.kinds is None else frozenset(params.kinds)
    shown = sorted(
        (
            session
            for session in found
            if session.session_kind in kinds
            and (params.folder is None or session.folder == params.folder)
            and (after is None or _place(session) < after)
        ),
        key=_place,
        reverse=True,
    )
    page = shown[:limit]
    more = len(shown) > limit
    return records.SessionListReturns(
        sessions=tuple(page),
        next="|".join(_place(page[-1])) if more else None,
        at_pos=head,
    )


async def _every_session(
    context: LinkContext, head: int
) -> list[records.Session] | Failure:
    # Each begun session from the shelf, and each session made from its
    # waiting first message, every one with its state now.
    parts = context.feed.parts
    infos = await context.log.sessions(None)
    if isinstance(infos, Failure):
        return infos
    shelf = context.own.get(SessionShelf)
    folds = await shelf.folds(parts.log, parts.outside, infos)
    if isinstance(folds, Failure):
        return folds
    waiting = await waiting_at(context, head)
    if isinstance(waiting, Failure):
        return waiting
    service = await parts.service_now()
    if isinstance(service, Failure):
        return service
    now = now_of(service, folds)
    begun = [
        session_as_sent(fold.session, now) for fold in folds if fold.session is not None
    ]
    return [*begun, *_not_begun(waiting, {session.id for session in begun})]


def _not_begun(
    waiting: Iterable[records.WaitingMessage], begun: set[str]
) -> list[records.Session]:
    # A session may have more than one message waiting: it is listed once.
    made: dict[str, records.Session] = {}
    for message in waiting:
        session = message.session
        if session.id not in begun:
            made.setdefault(session.id, session)
    return list(made.values())


def _asked(params: records.SessionListParams) -> tuple[int, _After | None] | Refusal:
    limit = PAGE if params.limit is None else min(params.limit, PAGE)
    if limit < 1:
        return refusal("bad_request", "limit: must be 1 or more.")
    if params.cursor is None:
        return limit, None
    at, mark, session_id = params.cursor.partition("|")
    if not at or not mark or not session_id:
        return refusal("bad_request", "cursor: not one this service gave.")
    return limit, (at, session_id)


def _place(session: records.Session) -> _After:
    # Saved times are all in one form, so they order as text.
    return session.last_at, session.id
