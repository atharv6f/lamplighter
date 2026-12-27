"""The count of runs that moved up to a paid model, as the models page shows it."""

import dataclasses

from lamplighter.core.link.moved_up import moves_up_by_reason, runs_moved_up
from lamplighter.ports import Event
from tests.run_history import History

PAID = frozenset({"frontier"})
SINCE = "2026-11-20T00:00:00.000Z"


def asked(history: History, name: str) -> None:
    history.add("model_request", {"deadline_ms": 600_000, "model_name": name})


def moved(history: History, run_id: str, to: str = "frontier") -> None:
    # A run that starts on this Mac, fails, and moves up to `to`.
    history.start(run_id=run_id, native_id=run_id)
    history.chose("local")
    asked(history, "local")
    history.chose(to, 1, "model_failed")
    asked(history, to)


def at(events: list[Event], when: str) -> list[Event]:
    return [dataclasses.replace(event, at=when) for event in events]


def test_each_run_that_moved_up_to_a_paid_model_counts_once() -> None:
    history = History()
    moved(history, "run-1")
    moved(history, "run-2")
    history.start(run_id="run-3", native_id="run-3")
    history.chose("local")
    asked(history, "local")
    assert runs_moved_up(history.events, SINCE, PAID) == 2


def test_a_move_to_a_model_not_paid_is_not_counted() -> None:
    history = History()
    moved(history, "run-1", to="middle")
    assert runs_moved_up(history.events, SINCE, PAID) == 0


def test_a_run_started_before_the_time_is_not_counted() -> None:
    old, new = History(), History()
    moved(old, "run-1")
    moved(new, "run-2")
    events = [*at(old.events, "2026-11-19T23:59:59.999Z"), *new.events]
    assert runs_moved_up(events, SINCE, PAID) == 1


def test_a_run_started_at_the_time_is_counted() -> None:
    history = History()
    moved(history, "run-1")
    assert runs_moved_up(at(history.events, SINCE), SINCE, PAID) == 1


def test_a_run_that_moves_up_on_this_mac_first_then_to_a_paid_model_counts() -> None:
    history = History()
    history.start()
    history.chose("local")
    asked(history, "local")
    history.chose("local-large", 1, "model_failed")
    asked(history, "local-large")
    history.chose("frontier", 2, "model_failed")
    asked(history, "frontier")
    assert runs_moved_up(history.events, SINCE, PAID) == 1


def test_a_run_counts_under_the_signal_of_its_move_to_a_paid_model() -> None:
    history = History()
    history.start()
    history.chose("local")
    asked(history, "local")
    history.chose("local-large", 1, "empty_reply")
    asked(history, "local-large")
    history.chose("frontier", 2, "too_large")
    asked(history, "frontier")
    assert moves_up_by_reason(history.events, SINCE, PAID) == {"too_large": 1}


def test_a_run_that_moves_up_between_paid_models_counts_its_first_move() -> None:
    history = History()
    history.start()
    history.chose("local")
    asked(history, "local")
    history.chose("frontier", 1, "model_failed")
    asked(history, "frontier")
    history.chose("frontier-large", 2, "too_large")
    asked(history, "frontier-large")
    paid = frozenset({"frontier", "frontier-large"})
    assert moves_up_by_reason(history.events, SINCE, paid) == {"model_failed": 1}
