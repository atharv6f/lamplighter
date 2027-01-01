"""Keeps the sessions the attention list is about up to date, by what the log saved."""

import asyncio
from collections.abc import Sequence

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold, session_of
from lamplighter.app.link.session_shelf import SessionShelf, slim
from lamplighter.core.event_types import SESSION_BROUGHT_BACK, SESSION_DELETED
from lamplighter.core.link import CountedSessions, SessionFold
from lamplighter.ports import Event, Failure, SessionInfo, side_log_id

# How many events one read of the log gives while the sessions catch up.
_PAGE = 1_000


class AttentionSessions:
    """The sessions that count for the attention list, as they are folded now.

    The list is worked out again after each batch of events, so it must not read
    every session each time. Every session is read once, at the first call. From
    then on the log says what was saved since, and only the sessions it names are
    read again.

    A session the feed holds is as the feed has folded it. One whose event the feed
    has not reached yet is read again at each call until it has, as the feed's fold
    may still change.
    """

    def __init__(self) -> None:
        """Start with nothing read."""
        # Two readers of the list take turns, or one would put back a fold that is
        # older than what the other has read.
        self._turn = asyncio.Lock()
        self._counted: CountedSessions | None = None
        self._after = 0
        # Each session to read again, and the newest place that names it.
        self._behind: dict[str, int] = {}

    async def now(self, context: LinkContext) -> tuple[SessionFold, ...] | Failure:
        """Give the fold of each session that counts, after what was saved since."""
        async with self._turn:
            counted = self._counted
            if counted is None:
                counted = await self._read_every_session(context)
                if isinstance(counted, Failure):
                    return counted
                self._counted = counted
            failed = await self._catch_up(context, counted)
            return counted.folds() if failed is None else failed

    async def _read_every_session(
        self, context: LinkContext
    ) -> CountedSessions | Failure:
        # Before the log is read: what is saved meanwhile is read once more.
        self._after = context.feed.place
        folds = await _every_fold(context)
        if isinstance(folds, Failure):
            return folds
        counted = CountedSessions()
        for fold in folds:
            counted.put(fold)
        return counted

    async def _catch_up(
        self, context: LinkContext, counted: CountedSessions
    ) -> Failure | None:
        while True:
            events = await context.feed.parts.log.tail(self._after, _PAGE)
            if isinstance(events, Failure):
                return events
            if not events:
                break
            self._note(events, counted)
            self._after = events[-1].pos
        for session_id, pos in tuple(self._behind.items()):
            reached = context.feed.place >= pos
            fold = await _fold_now(context, session_id)
            if isinstance(fold, Failure):
                return fold
            counted.put(fold)
            if reached:
                del self._behind[session_id]
        return None

    def _note(self, events: Sequence[Event], counted: CountedSessions) -> None:
        for event in events:
            if event.type == SESSION_DELETED:
                gone = str(event.payload["session"])
                counted.drop(gone)
                self._behind.pop(gone, None)
            elif event.type == SESSION_BROUGHT_BACK:
                self._behind[str(event.payload["session"])] = event.pos
            elif (session_id := session_of(event)) is not None:
                self._behind[session_id] = event.pos


async def counted_now(context: LinkContext) -> tuple[SessionFold, ...] | Failure:
    """Give the fold of each session the attention list can have an entry from."""
    kept = context.own.find(AttentionSessions)
    # A link built with no capability's parts, as a test's service is, still serves
    # the attention list: it reads every session each time.
    return await (AttentionSessions() if kept is None else kept).now(context)


async def _every_fold(context: LinkContext) -> tuple[SessionFold, ...] | Failure:
    # Those the feed holds are taken from it, and only the rest are read.
    parts = context.feed.parts
    infos = await parts.log.sessions(None)
    if isinstance(infos, Failure):
        return infos
    session_of_side = {side_log_id(info.session_id): info.session_id for info in infos}
    held: dict[str, SessionFold] = {}
    idle: list[SessionInfo] = []
    for info in infos:
        # A side log goes with its session.
        session_id = session_of_side.get(info.session_id, info.session_id)
        fold = context.feed.held(session_id)
        if fold is None:
            idle.append(info)
        else:
            held[session_id] = fold
    folds = await SessionShelf().folds(parts.log, parts.outside, idle)
    return folds if isinstance(folds, Failure) else (*held.values(), *folds)


async def _fold_now(context: LinkContext, session_id: str) -> SessionFold | Failure:
    held = context.feed.held(session_id)
    if held is not None:
        return held
    parts = context.feed.parts
    fold = await built_fold(parts.log, parts.outside, session_id, _PAST_EVERY_EVENT)
    return fold if isinstance(fold, Failure) else slim(fold)


# A place no event of the log is at or after.
_PAST_EVERY_EVENT = 2**63
