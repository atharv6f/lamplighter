"""The fold agrees with the worker's own view on every log the running service leaves.

Each scenario of the service's crash table is played once with no kill.
Every session it leaves is folded event by event, its side log with it,
and after each event the fold's open run, open question and open steps are
the ones `core/run_view.py` reads from the same events. No event is left
unplaced.
"""

import heapq
from collections.abc import Mapping, Sequence

import pytest

from lamplighter.core.link import Outside, SessionFold, fold, new_fold
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import Event, side_log_id
from tests.service_table.scenarios import (
    PAUSED_IN_THE_APP,
    PROMOTED_IN_THE_APP,
    SAVED_FROM_A_DRAFT,
    SCENARIOS,
    ServiceScenario,
)
from tests.service_table.world import played, remove


def _streams(events: Mapping[str, tuple[Event, ...]]) -> dict[str, tuple[Event, ...]]:
    # Each session's own events and its side log's, merged by place.
    sides = {side_log_id(session): session for session in events}
    merged: dict[str, tuple[Event, ...]] = {}
    for session, own in events.items():
        if session in sides:
            continue
        side = events.get(side_log_id(session), ())
        merged[session] = tuple(heapq.merge(own, side, key=lambda e: e.pos))
    return merged


def _open_question(view: RunView) -> str | None:
    asked = [
        call.request.approval_id
        for call in view.open_calls
        if call.request is not None and not call.request.closed
    ]
    assert len(asked) <= 1
    return asked[0] if asked else None


def _disagreements(session: str, events: Sequence[Event]) -> list[str]:
    state: SessionFold = new_fold(session, Outside())
    wrong: list[str] = []
    own: list[Event] = []
    for event in events:
        folded = fold(state, event)
        state = folded.fold
        if not folded.placed:
            wrong.append(f"{event.type} at seq {event.seq} was not placed")
        if event.session_id != session:
            continue
        own.append(event)
        view = view_of(own)
        assert isinstance(view, RunView)
        run = state.run
        open_run = run.id if run is not None and run.state != "ended" else None
        question = state.question.id if state.question is not None else None
        seen = (view.run_id, _open_question(view))
        if (open_run, question) != seen:
            wrong.append(
                f"after {event.type} at seq {event.seq}: the fold has"
                f" {(open_run, question)}, the view {seen}"
            )
        steps, calls = _open_steps(state), _begun_calls(view)
        if steps != calls:
            wrong.append(
                f"after {event.type} at seq {event.seq}: the fold's open steps are"
                f" {steps}, the view's begun calls {calls}"
            )
    return wrong


def _open_steps(state: SessionFold) -> list[str]:
    # The tools of the steps with no result yet, by their place in the reply.
    open_run = state.run is not None and state.run.state != "ended"
    return [
        step.tool
        for _, step in sorted(state.steps.items())
        if open_run and step.ended_at is None
    ]


def _begun_calls(view: RunView) -> list[str]:
    # A call the view holds open that a question or an intent was saved
    # for. A call with neither has no step yet.
    return [
        call.call.name
        for call in view.open_calls
        if call.intents or call.request is not None
    ]


# Long work, a rule put from the app, a promotion in the app and a change
# to your jobs in the app that runs none save no session, so they have
# nothing to fold.
_NO_SESSION = {
    PROMOTED_IN_THE_APP.name,
    PAUSED_IN_THE_APP.name,
    SAVED_FROM_A_DRAFT.name,
}
_WITH_SESSIONS = [
    s
    for s in SCENARIOS
    if not s.asks_long_work and not s.puts_rule and s.name not in _NO_SESSION
]


@pytest.mark.parametrize(
    "scenario", _WITH_SESSIONS, ids=[s.name for s in _WITH_SESSIONS]
)
def test_the_fold_agrees_with_the_workers_view(scenario: ServiceScenario) -> None:
    world = played(scenario)
    try:
        saved = world.saved()
    finally:
        remove(world)
    streams = _streams(saved.events)
    assert streams
    wrong = [
        f"{session[:8]}: {problem}"
        for session, events in sorted(streams.items())
        for problem in _disagreements(session, events)
    ]
    assert wrong == []
