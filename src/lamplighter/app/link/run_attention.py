"""The attention list's source of runs that failed or that no check could judge."""

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.core.link import SessionFold, run_entries
from lamplighter.ports import Failure, side_log_id
from lamplighter.ports.owner_records import AttentionEntry


class IdleFolds:
    """The folds of the sessions the feed does not hold, for the attention list.

    The list is worked out again after each batch of events, so it must not
    fold a long session from its first event each time. The feed holds,
    up to date, every session it has met since the service started; the
    rest have not moved since, so this shelf folds each of them once. It is
    a shelf of its own: the session list's asks for every session, and the
    two would let each other's folds go.
    """

    def __init__(self) -> None:
        """Start with no fold kept."""
        self.shelf = SessionShelf()


async def runs_to_look_at(context: LinkContext) -> tuple[AttentionEntry, ...] | Failure:
    """Give an entry for each session's newest run that failed or was not checked."""
    folds = await folds_now(context)
    if isinstance(folds, Failure):
        return folds
    return run_entries(folds, context.clock.now())


async def folds_now(context: LinkContext) -> tuple[SessionFold, ...] | Failure:
    """Give every session as it is folded now, those the feed holds first."""
    infos = await context.log.sessions(None)
    if isinstance(infos, Failure):
        return infos
    feed = context.feed
    streams = {info.session_id for info in infos}
    session_of_side = {side_log_id(stream): stream for stream in streams}
    held: dict[str, SessionFold] = {}
    for stream in streams - session_of_side.keys():
        fold = feed.held(stream)
        if fold is not None:
            held[stream] = fold
    # A side log goes with its session, to the feed's folds or to the shelf.
    idle = [
        info
        for info in infos
        if session_of_side.get(info.session_id, info.session_id) not in held
    ]
    parts = feed.parts
    folds = await _shelf(context).folds(parts.log, parts.outside, idle)
    if isinstance(folds, Failure):
        return folds
    return (*held.values(), *folds)


def _shelf(context: LinkContext) -> SessionShelf:
    # A link built with no capability's parts, as a test's service is,
    # still serves the attention list: it folds those sessions afresh.
    kept = context.own.find(IdleFolds)
    return SessionShelf() if kept is None else kept.shelf
