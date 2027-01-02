"""What a turn of a re-run from a step runs on: a spec, and parts seeing the past."""

import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from lamplighter.core.forked_log import ForkedLog
from lamplighter.core.from_step import (
    events_before,
    gone_stop,
    own_start_seq,
    started_from,
    stays_on_this_mac,
)
from lamplighter.core.next_move import is_stop
from lamplighter.core.observers import Observers
from lamplighter.core.routing import finish_routing, start_run
from lamplighter.core.run_configs import TurnParts, kept_if_it_starts_here
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_view import view_of
from lamplighter.ports import Event, Failure, OccurrenceRow, utc_text

# Gives the parts of a session's turn from its log, its job's row or None,
# and whether it is kept here, as the worker's `run_parts` does.
type RunParts = Callable[
    [Sequence[Event], OccurrenceRow | None, bool], Awaitable[TurnParts | Failure]
]


@dataclass(frozen=True, slots=True)
class NotStarted:
    """The first run's session no longer holds the call, and the re-run has not started.

    Its first message is to be used up with no run.
    """


async def from_step_parts(
    session_id: str,
    own: Sequence[Event],
    key: str,
    deps: Deps,
    run_parts: RunParts,
) -> TurnParts | NotStarted | Failure:
    """Give the parts of a turn of the re-run `key`, whose own log is `own`.

    The run takes the config in use and the tools of a chat, as a shadow
    run you asked for, so every change is skipped, reads are made, and
    nobody watches it. It is kept here when the first run stays on this Mac,
    so it runs only on a model of this Mac. Its log is seen after the first
    run's events before the call.

    When the first run's session no longer holds the call, a re-run not
    started gets `NotStarted`. One already started is given a stop, so its
    turn ends its run before the next model call, with its own log alone.
    """
    start = started_from(key)
    source_id = await deps.log.session_of_run(start.run_id)
    if isinstance(source_id, Failure):
        return source_id
    source = () if source_id is None else await deps.log.read(source_id, 0)
    if isinstance(source, Failure):
        return source
    before = events_before(source, start)
    if source_id is None or before is None:
        return await _gone(own, key, deps, run_parts)
    kept_here = stays_on_this_mac(source, start.run_id)
    turn = await kept_if_it_starts_here(
        lambda kept_here: run_parts(own, None, kept_here),
        kept_here,
        is_open=own_start_seq(own) is not None,
    )
    if isinstance(turn, Failure):
        return turn
    rehearsing = _rehearsing(turn, turn.deps)
    started = await _start(session_id, own, key, rehearsing)
    if started is not None:
        return started
    log = ForkedLog(turn.deps.log, session_id, source_id, before)
    return _rehearsing(turn, dataclasses.replace(turn.deps, log=log))


async def _start(
    session_id: str, own: Sequence[Event], key: str, turn: TurnParts
) -> NotStarted | Failure | None:
    # The re-run's start is saved, and its brief routed, before its turn
    # sees the fork, which leaves both out. So the turn finds its run open
    # and no message waiting. A stop that came first ends it unstarted.
    deps = turn.deps
    pending = await deps.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    rows = [row for row in pending if row.inbound.conversation == session_id]
    briefs = [row for row in rows if row.inbound.native_id == key]
    if own_start_seq(own) is None:
        if not briefs or any(is_stop(row.inbound) for row in rows):
            return NotStarted()
        view = view_of(own)
        if isinstance(view, Failure):
            return view
        saved = await start_run(session_id, view, briefs, not own, turn.spec, deps)
        if isinstance(saved, Failure):
            return saved
        read = await deps.log.read(session_id, 0)
        if isinstance(read, Failure):
            return read
        own = read
    seq = own_start_seq(own)
    if seq is None:
        raise ValueError(f"the re-run {session_id} saved its start with no message")
    routes = [(row.inbox_id, seq) for row in briefs]
    return await finish_routing(session_id, routes, deps)


async def _gone(
    own: Sequence[Event], key: str, deps: Deps, run_parts: RunParts
) -> TurnParts | NotStarted | Failure:
    if own_start_seq(own) is None:
        return NotStarted()
    put = await deps.inbox.accept(gone_stop(key, utc_text(deps.clock.now())))
    if isinstance(put, Failure):
        return put
    # Kept here, so even a call made before the stop is seen stays here.
    turn = await run_parts(own, None, True)
    return turn if isinstance(turn, Failure) else _rehearsing(turn, turn.deps)


def _rehearsing(turn: TurnParts, deps: Deps) -> TurnParts:
    # Nobody watches a rehearsal, so no line of it is shown anywhere, and
    # it is never carried on in a copy.
    shadow = dataclasses.replace(turn.spec, kind="shadow", reads_off_mac=True)
    return TurnParts(shadow, dataclasses.replace(deps, observers=Observers()), None)
