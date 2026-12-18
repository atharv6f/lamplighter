"""Which events the fold places, in which stream, and what moves with them."""

from dataclasses import replace

import pytest

from lamplighter.core.event_types import (
    MEMORY_SNAPSHOT,
    MODE_CHANGED,
    NOTICE_SAVED,
    READ_VERSION,
    SESSION_NAMED,
)
from lamplighter.core.link import Folded, Outside, SessionFold, fold, new_fold
from lamplighter.core.link.projector import OWN_CASES, SIDE_CASES, SIDE_LOG_TYPES
from lamplighter.ports import Event, owner_records
from tests.link.made_events import SESSION, SIDE, Log, at


def _fold_all(events: list[Event]) -> list[Folded]:
    state = new_fold(SESSION, Outside())
    out: list[Folded] = []
    for event in events:
        folded = fold(state, event)
        out.append(folded)
        state = folded.fold
    return out


def _started(log: Log) -> SessionFold:
    return fold(new_fold(SESSION, Outside()), log.started()).fold


def test_a_new_fold_names_its_side_log_and_holds_no_session() -> None:
    state = new_fold(SESSION, Outside())
    assert (state.side_log, state.session) == (SIDE, None)


def test_an_event_of_another_session_is_the_callers_mistake() -> None:
    log = Log()
    other = replace(log.started(), session_id="o" * 64)
    with pytest.raises(ValueError, match="is not of session"):
        fold(new_fold(SESSION, Outside()), other)


@pytest.mark.parametrize(
    "change",
    [
        {"type": "made_up_type"},
        {"v": READ_VERSION[MEMORY_SNAPSHOT] + 1},
    ],
    ids=["unknown type", "newer version"],
)
def test_a_type_or_version_the_code_does_not_read_is_not_placed(
    change: dict[str, str | int],
) -> None:
    log = Log()
    state = _started(log)
    event = replace(log.own(MEMORY_SNAPSHOT, {}), **change)  # type: ignore[arg-type]
    folded = fold(state, event)
    assert folded == Folded(state, (), False)


def test_a_side_log_type_in_the_sessions_own_stream_is_not_placed() -> None:
    log = Log()
    state = _started(log)
    wrong = log.own(MODE_CHANGED, {"session": SESSION, "to": "ask", "was": "auto"})
    assert fold(state, wrong) == Folded(state, (), False)


def test_a_sessions_own_type_in_its_side_log_is_not_placed() -> None:
    log = Log()
    state = _started(log)
    wrong = log.side(MEMORY_SNAPSHOT, {})
    assert fold(state, wrong) == Folded(state, (), False)


def test_an_event_before_the_sessions_start_is_not_placed() -> None:
    log = Log()
    state = new_fold(SESSION, Outside())
    assert fold(state, log.own(MEMORY_SNAPSHOT, {})) == Folded(state, (), False)


def test_a_second_start_is_not_placed() -> None:
    log = Log()
    state = _started(log)
    assert fold(state, log.started()) == Folded(state, (), False)


def test_a_type_with_no_case_is_placed_and_changes_nothing_on_the_stream() -> None:
    log = Log()
    state = _started(log)
    folded = fold(state, log.own(MEMORY_SNAPSHOT, {}))
    assert (folded.placed, folded.changes) == (True, ())


def test_a_side_log_event_before_the_start_is_placed() -> None:
    log = Log()
    folded = fold(new_fold(SESSION, Outside()), log.side(SESSION_NAMED, {}))
    assert (folded.placed, folded.changes, folded.fold.session) == (True, (), None)


def test_its_own_events_move_the_newest_time_and_the_next_change_carries_it() -> None:
    log = Log()
    folds = _fold_all(
        [log.started(), log.own(MEMORY_SNAPSHOT, {}), log.side(SESSION_NAMED, {})]
    )
    session = folds[-1].fold.session
    assert session is not None
    assert (session.started_at, session.last_at) == (at(1), at(2))
    changed = fold(folds[-1].fold, log.mode("ask", "auto")).changes[0]
    assert isinstance(changed, owner_records.SessionChange)
    assert changed.session.last_at == at(2)


def test_its_own_events_move_its_newest_place_and_your_own_acts_do_not() -> None:
    log = Log()
    started, snapshot = log.started(), log.own(MEMORY_SNAPSHOT, {})
    named = log.side(SESSION_NAMED, {"session": SESSION, "name": "Trip plans"})
    folds = _fold_all([started, snapshot, named])
    first = folds[0].fold.session
    assert first is not None and first.newest_pos == started.pos
    session = folds[-1].fold.session
    assert session is not None
    assert snapshot.pos < named.pos
    assert session.newest_pos == snapshot.pos


def test_an_earlier_time_later_in_the_log_does_not_move_the_time_back() -> None:
    log = Log()
    state = _started(log)
    late = fold(state, log.own(MEMORY_SNAPSHOT, {})).fold
    early = replace(log.own(MEMORY_SNAPSHOT, {}), at=at(1))
    session = fold(late, early).fold.session
    assert session is not None
    assert session.last_at == at(2)


def test_an_event_that_does_not_fit_its_type_leaves_the_time_alone() -> None:
    log = Log()
    state = _started(log)
    folded = fold(state, log.mode("not_a_mode", "auto"))
    assert folded == Folded(state, (), False)


def test_each_case_is_of_a_type_the_code_reads_in_its_own_stream() -> None:
    assert set(SIDE_CASES) <= SIDE_LOG_TYPES
    assert not set(OWN_CASES) & SIDE_LOG_TYPES
    assert set(OWN_CASES) | set(SIDE_CASES) <= set(READ_VERSION)
    assert NOTICE_SAVED not in SIDE_LOG_TYPES
