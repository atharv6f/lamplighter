"""Ends what a coding session holds when its copy cannot be had, and tells you."""

import dataclasses
from collections.abc import Sequence

from lamplighter.core.approval_step import Waiting
from lamplighter.core.effect_step import settle_unchecked
from lamplighter.core.hold_step import Holding
from lamplighter.core.next_move import CarryChild, EndRun, is_stop
from lamplighter.core.no_child_tools import NO_CHILD_TOOLS
from lamplighter.core.routing import use_up_with_no_run
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_ending import TurnEnd, close_run, end_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_turn import run_turn
from lamplighter.core.run_view import OpenCall, RunView, view_of
from lamplighter.core.save_step import save_with_no_workspace, save_workspace
from lamplighter.core.session_copy import asked_workspace
from lamplighter.core.sub_run_carry import carry_child
from lamplighter.core.tool_step import answer_call
from lamplighter.ports import (
    RUN_END,
    Event,
    Failure,
    InboxEntry,
    Outbound,
    TestRules,
    turned_away_out_id,
    workspace_notice_out_id,
)

# The detail of a run ended because its copy cannot be had. Its session is
# closed by that end, as one with no run is closed by its notice.
_CLOSED_DETAIL = "workspace"
_TAKES_NO_MORE = "It takes no more messages: start a new session."
TURNED_AWAY = (
    "This coding session cannot work in its copy, so it did not read your"
    f" message. {_TAKES_NO_MORE}"
)


def refusal_end(message: str) -> EndRun:
    """Give the end of a run whose copy cannot be had, which closes its session."""
    text = (
        f"This coding run ended, as its session cannot work in its copy: {message}"
        f" {_TAKES_NO_MORE}"
    )
    return EndRun("failed", _CLOSED_DETAIL, "notice", text)


async def is_closed(
    session_id: str, events: Sequence[Event], deps: Deps
) -> bool | Failure:
    """Say whether the session was closed for a copy it cannot have.

    It was when its run ended so, or when, with no run open, it was told
    so by its notice.
    """
    for event in events:
        if event.type == RUN_END and event.payload.get("detail") == _CLOSED_DETAIL:
            return True
    out_id = workspace_notice_out_id(session_id)
    saved = await deps.outbox.rows_of(session_id)
    if isinstance(saved, Failure):
        return saved
    return any(row.out_id == out_id for row in saved)


async def refuse_rows(
    session_id: str,
    events: Sequence[Event],
    rows: Sequence[InboxEntry],
    message: str,
    deps: Deps,
) -> Failure | None:
    """Tell you the session cannot have its copy, then use up its rows.

    For a session with no run open, not told before. The notice goes
    before the rows are used up: a kill between leaves the rows pending,
    and the next turn finds the notice said and the session closed.
    """
    notice = Outbound(
        out_id=workspace_notice_out_id(session_id),
        session_id=session_id,
        kind="notice",
        text=f"This coding session cannot work in its copy: {message} {_TAKES_NO_MORE}",
    )
    queued = await deps.outbox.enqueue(notice)
    if queued is not None:
        return queued
    return await use_up_rows(session_id, events, rows, deps)


async def turn_away_rows(
    session_id: str,
    events: Sequence[Event],
    rows: Sequence[InboxEntry],
    deps: Deps,
) -> Failure | None:
    """Tell you of each message a closed session does not read, then use up its rows.

    The notices go first, each with an id from its message: a kill before
    the rows are used up puts the same notices again, which the outbox
    keeps once. A stop or a press gets none, as there is no run for it.
    """
    for row in rows:
        if row.inbound.kind != "message":
            continue
        out_id = turned_away_out_id(
            session_id, row.inbound.channel, row.inbound.native_id
        )
        notice = Outbound(
            out_id=out_id, session_id=session_id, kind="notice", text=TURNED_AWAY
        )
        queued = await deps.outbox.enqueue(notice)
        if queued is not None:
            return queued
    return await use_up_rows(session_id, events, rows, deps)


async def use_up_rows(
    session_id: str,
    events: Sequence[Event],
    rows: Sequence[InboxEntry],
    deps: Deps,
) -> Failure | None:
    """Mark the rows of a session with no run open as routed, starting nothing.

    A new session is started first, with no run, as a stop starts one: so
    its rows have a seq to be routed to, and the sender finds the channel
    for the notice.
    """
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    return await use_up_with_no_run(session_id, view, rows, not events, deps)


async def end_without_copy(
    session_id: str,
    events: Sequence[Event],
    rows: Sequence[InboxEntry],
    move: EndRun,
    spec: RunSpec,
    rules: TestRules | None,
    deps: Deps,
) -> TurnEnd | Failure:
    """End the session's open run as `move` says, with no turn in its copy.

    Each call that had started is answered first, with nothing that looks
    at the copy: a read as cut off; a change from its ledger row, its
    outcome unknown when the row has none; a sub-run from its child's
    report, the child stopped and carried to its end on tools that are gone,
    as when its tools cannot be built again. `spec` is the session's outside a
    copy: the child's spec is made from it with the run's own config id, so
    the child ends for its stop and not for new settings, and only its kind
    is read besides, to send the run's last reply, as no new call is
    decided. `rules` are the test rules of the copy's repository, which a
    tests result must match for the footer to name it, and None when coding
    is off. The copy is saved then, as at the end of every run
    in one, through `deps.workspace`, or kept as not saved when coding is off
    and `deps` has none. The run then ends through the same two writes as any
    run's end, so a kill between them is carried on by `close_ended`. Its
    pending stops are used up with it, and its other rows stay pending for the
    session's next turn.
    """
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    while started := [call for call in view.open_calls if call.intents]:
        answered = await _answer_unchecked(session_id, view, started[0], spec, deps)
        if answered is not None:
            return answered
        view = await _view_now(session_id, deps)
        if isinstance(view, Failure):
            return view
    if not view.copy_saved:
        saved = await _save_copy(session_id, events, view, deps)
        if saved is not None:
            return saved
        view = await _view_now(session_id, deps)
        if isinstance(view, Failure):
            return view
    ended = await end_run(session_id, view, move, rules, deps)
    if ended is not None:
        return ended
    view = await _view_now(session_id, deps)
    if isinstance(view, Failure):
        return view
    return await close_ended(session_id, view, rows, spec, deps)


async def _save_copy(
    session_id: str, events: Sequence[Event], view: RunView, deps: Deps
) -> Failure | None:
    ask = asked_workspace(events, ())
    if ask is None:
        raise ValueError("only a run in a copy is ended with no turn in it")
    if deps.workspace is None:
        return await save_with_no_workspace(session_id, view, ask.workspace_id, deps)
    return await save_workspace(session_id, view, ask.workspace_id, deps)


async def close_ended(
    session_id: str,
    view: RunView,
    rows: Sequence[InboxEntry],
    spec: RunSpec,
    deps: Deps,
) -> TurnEnd | Failure:
    """Close an open run whose end batch is saved, which needs no copy.

    `spec` is the session's outside a copy, read only for its kind.
    """
    if view.ending is None:
        raise ValueError("only a run with its end batch saved is closed")
    stops = tuple(row for row in rows if is_stop(row.inbound))
    return await close_run(session_id, view, view.ending, stops, spec, deps)


async def _answer_unchecked(
    session_id: str, view: RunView, call: OpenCall, spec: RunSpec, deps: Deps
) -> Failure | None:
    if "sub_run" in call.intents[0].payload:
        gone = dataclasses.replace(deps, child_tools=NO_CHILD_TOOLS)
        kept = dataclasses.replace(spec, config_id=view.config_id)
        # No stop of the parent's is passed on: with no tools, a started
        # child is stopped by the carry's own row, and one not started is
        # answered without a turn.
        carried = await carry_child(
            session_id, view, CarryChild(call, False), kept, gone, run_turn
        )
        if isinstance(carried, (Waiting, Holding)):
            raise ValueError("a child carried on tools that are gone ends")
        return carried
    if call.intents[0].action_class in (None, "read"):
        return await answer_call(session_id, view, call, "interrupted", (), deps)
    return await settle_unchecked(session_id, view, call, deps)


async def _view_now(session_id: str, deps: Deps) -> RunView | Failure:
    events = await deps.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    return view_of(events)
