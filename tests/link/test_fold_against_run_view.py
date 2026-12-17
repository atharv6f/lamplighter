"""The fold agrees with the worker's own view on every log the running service leaves.

Each scenario of the service's crash table is played once with no kill.
Every session it leaves is folded event by event, its side log with it,
and after each event the fold's open run and open question are the ones
`core/run_view.py` reads from the same events. No event is left unplaced.
"""

import heapq
from collections.abc import Mapping, Sequence

import pytest

from lamplighter.core.link import Outside, SessionFold, fold, new_fold
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import Event, side_log_id
from tests.service_table.scenarios import (
    PAUSED_IN_THE_APP,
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
    return wrong


# Long work saves no session, so it has nothing to fold, and nor does a
# change to your jobs in the app that runs none.
_NO_SESSION = {PAUSED_IN_THE_APP.name, SAVED_FROM_A_DRAFT.name}
_WITH_SESSIONS = [
    s for s in SCENARIOS if not s.asks_long_work and s.name not in _NO_SESSION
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
