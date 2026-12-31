"""The promises of the effect ledger port, checked on every ledger."""

import asyncio
import dataclasses
import math
from collections.abc import Coroutine
from datetime import timedelta
from typing import Any, cast

import pytest

from lamplighter.ports import (
    Action,
    Begun,
    Effect,
    EffectLedger,
    EffectResult,
    Failure,
    JsonObject,
    Outcome,
)
from tests.contract.stores import MAX_RECORD_BYTES, Stores
from tests.fake_clock import FakeClock
from tests.store_samples import (
    DID_NOT_HAPPEN,
    DONE,
    DONE_WITH_UNDO,
    FAILED,
    HAPPENED,
    PROBE,
    TIMED_OUT,
    UNDO_AFTER,
    UNDO_BEFORE,
    action,
    other_args,
)


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def begun(result: Begun | Failure) -> Begun:
    assert isinstance(result, Begun), result
    return result


def failure_of(result: object) -> Failure:
    assert isinstance(result, Failure), f"expected a failure, got {result!r}"
    return result


def effects(ledger: EffectLedger) -> tuple[Effect, ...]:
    listed = run(ledger.unresolved())
    assert not isinstance(listed, Failure), listed
    return listed


def only(ledger: EffectLedger) -> Effect:
    (effect,) = effects(ledger)
    return effect


@pytest.fixture
def ledger(stores: Stores) -> EffectLedger:
    return stores.ledger()


def test_a_new_intent_is_saved_with_its_recipes_and_its_time(
    ledger: EffectLedger,
) -> None:
    first = begun(run(ledger.begin(action(), PROBE, UNDO_BEFORE)))
    assert first.is_new
    effect = first.effect
    assert effect.effect_id >= 1
    assert effect.effect_key == action().effect_key
    assert effect.action == action()
    assert effect.state == "intended"
    assert (effect.probe, effect.undo) == (PROBE, UNDO_BEFORE)
    assert (effect.result, effect.resolution) == (None, None)
    assert effect.begun_at == "2026-11-26T07:35:12.345Z"
    assert (effect.finished_at, effect.resolved_at) == (None, None)
    assert only(ledger) == effect


def test_a_second_begin_of_one_action_finds_the_first_row(ledger: EffectLedger) -> None:
    first = begun(run(ledger.begin(action(), PROBE, UNDO_BEFORE)))
    second = begun(run(ledger.begin(action(), None, UNDO_AFTER)))
    assert not second.is_new
    assert second.effect == first.effect
    assert second.effect.undo == UNDO_BEFORE
    assert len(effects(ledger)) == 1


def test_a_begin_that_finds_its_row_gives_no_id_away(ledger: EffectLedger) -> None:
    first = begun(run(ledger.begin(action(), None, None)))
    begun(run(ledger.begin(action(), None, None)))
    later = begun(run(ledger.begin(action(call_index=1), None, None)))
    assert later.effect.effect_id == first.effect.effect_id + 1


def test_a_second_begin_finds_the_first_row_when_the_args_hold_a_tuple(
    ledger: EffectLedger,
) -> None:
    # A tuple is saved as a list, so the comparison must be with the action as
    # it was saved, or a repeat of the same action would read as a conflict.
    args = cast(JsonObject, {"lines": ("milk", "tea")})
    with_tuple = dataclasses.replace(action(), args=args)
    first = begun(run(ledger.begin(with_tuple, None, None)))
    second = begun(run(ledger.begin(with_tuple, None, None)))
    assert not second.is_new
    assert second.effect == first.effect
    assert second.effect.action.args == {"lines": ["milk", "tea"]}


def test_a_begin_after_finish_gives_the_row_as_it_now_stands(
    ledger: EffectLedger,
) -> None:
    first = begun(run(ledger.begin(action(), None, None)))
    run(ledger.finish(first.effect.effect_id, DONE))
    again = begun(run(ledger.begin(action(), None, None)))
    assert not again.is_new
    assert again.effect.state == "done"
    assert again.effect.result == DONE


def test_a_different_action_under_a_saved_key_is_a_conflict(
    ledger: EffectLedger,
) -> None:
    first = begun(run(ledger.begin(action(), PROBE, None)))
    failure = failure_of(run(ledger.begin(other_args(action()), PROBE, None)))
    assert (failure.kind, failure.effect) == ("conflict", "none")
    assert only(ledger) == first.effect


def test_each_attempt_of_one_call_has_its_own_row(ledger: EffectLedger) -> None:
    first = begun(run(ledger.begin(action(attempt=0), None, None)))
    second = begun(run(ledger.begin(action(attempt=1), None, None)))
    assert second.is_new
    assert second.effect.effect_id != first.effect.effect_id
    assert [e.action.attempt for e in effects(ledger)] == [0, 1]


@pytest.mark.parametrize("result", [DONE, FAILED, TIMED_OUT], ids=lambda r: r.outcome)
def test_finish_moves_an_intent_to_the_outcome_of_its_result(
    ledger: EffectLedger, clock: FakeClock, result: EffectResult
) -> None:
    effect_id = begun(run(ledger.begin(action(), None, None))).effect.effect_id
    clock.wall += timedelta(seconds=2)
    assert run(ledger.finish(effect_id, result)) is None
    effect = begun(run(ledger.begin(action(), None, None))).effect
    assert effect.state == result.outcome
    assert effect.result == result
    assert effect.finished_at == "2026-11-26T07:35:14.345Z"


def test_an_undo_recipe_from_begin_stays_when_finish_brings_none(
    ledger: EffectLedger,
) -> None:
    effect_id = begun(run(ledger.begin(action(), None, UNDO_BEFORE))).effect.effect_id
    run(ledger.finish(effect_id, DONE))
    assert begun(run(ledger.begin(action(), None, None))).effect.undo == UNDO_BEFORE


def test_an_undo_recipe_from_finish_replaces_the_one_from_begin(
    ledger: EffectLedger,
) -> None:
    effect_id = begun(run(ledger.begin(action(), None, UNDO_BEFORE))).effect.effect_id
    run(ledger.finish(effect_id, DONE_WITH_UNDO))
    effect = begun(run(ledger.begin(action(), None, None))).effect
    assert effect.undo == UNDO_AFTER
    assert effect.result == DONE_WITH_UNDO


def test_a_second_identical_finish_changes_nothing(
    ledger: EffectLedger, clock: FakeClock
) -> None:
    effect_id = begun(run(ledger.begin(action(), None, None))).effect.effect_id
    run(ledger.finish(effect_id, DONE))
    before = begun(run(ledger.begin(action(), None, None))).effect
    clock.wall += timedelta(minutes=1)
    assert run(ledger.finish(effect_id, DONE)) is None
    assert begun(run(ledger.begin(action(), None, None))).effect == before


def test_a_finish_with_another_result_is_a_conflict(ledger: EffectLedger) -> None:
    effect_id = begun(run(ledger.begin(action(), None, None))).effect.effect_id
    run(ledger.finish(effect_id, DONE))
    assert failure_of(run(ledger.finish(effect_id, FAILED))).kind == "conflict"
    assert begun(run(ledger.begin(action(), None, None))).effect.result == DONE


def test_resolve_settles_an_unknown_effect(
    ledger: EffectLedger, clock: FakeClock
) -> None:
    effect_id = begun(run(ledger.begin(action(), None, None))).effect.effect_id
    run(ledger.finish(effect_id, TIMED_OUT))
    clock.wall += timedelta(hours=1)
    assert run(ledger.resolve(effect_id, HAPPENED)) is None
    effect = begun(run(ledger.begin(action(), None, None))).effect
    assert effect.state == "resolved"
    assert effect.resolution == HAPPENED
    assert effect.resolved_at == "2026-11-26T08:35:12.345Z"
    assert effect.result == TIMED_OUT
    assert effects(ledger) == ()


def test_a_second_identical_resolve_changes_nothing_and_another_is_a_conflict(
    ledger: EffectLedger,
) -> None:
    effect_id = begun(run(ledger.begin(action(), None, None))).effect.effect_id
    run(ledger.finish(effect_id, TIMED_OUT))
    run(ledger.resolve(effect_id, HAPPENED))
    assert run(ledger.resolve(effect_id, HAPPENED)) is None
    assert failure_of(run(ledger.resolve(effect_id, DID_NOT_HAPPEN))).kind == (
        "conflict"
    )
    resolution = begun(run(ledger.begin(action(), None, None))).effect.resolution
    assert resolution == HAPPENED


def test_a_finish_after_resolve_with_the_saved_result_changes_nothing(
    ledger: EffectLedger,
) -> None:
    effect_id = begun(run(ledger.begin(action(), None, None))).effect.effect_id
    run(ledger.finish(effect_id, TIMED_OUT))
    run(ledger.resolve(effect_id, HAPPENED))
    assert run(ledger.finish(effect_id, TIMED_OUT)) is None
    assert failure_of(run(ledger.finish(effect_id, DONE))).kind == "conflict"


@pytest.mark.parametrize("finished_with", [None, DONE, FAILED])
def test_only_an_unknown_effect_can_be_resolved(
    ledger: EffectLedger, finished_with: EffectResult | None
) -> None:
    effect_id = begun(run(ledger.begin(action(), None, None))).effect.effect_id
    if finished_with is not None:
        run(ledger.finish(effect_id, finished_with))
    failure = failure_of(run(ledger.resolve(effect_id, HAPPENED)))
    assert (failure.kind, failure.effect) == ("conflict", "none")


@pytest.mark.parametrize("effect_id", [0, -1, 99])
def test_an_effect_id_never_given_out_is_refused(
    ledger: EffectLedger, effect_id: int
) -> None:
    run(ledger.begin(action(), None, None))
    assert failure_of(run(ledger.finish(effect_id, DONE))).kind == "invalid_input"
    assert failure_of(run(ledger.resolve(effect_id, HAPPENED))).kind == (
        "invalid_input"
    )


def test_unresolved_lists_intended_and_unknown_effects_oldest_first(
    ledger: EffectLedger,
) -> None:
    ids = [
        begun(run(ledger.begin(action(call_index=n), None, None))).effect.effect_id
        for n in range(5)
    ]
    run(ledger.finish(ids[0], DONE))
    run(ledger.finish(ids[1], TIMED_OUT))
    run(ledger.finish(ids[3], FAILED))
    run(ledger.finish(ids[4], TIMED_OUT))
    run(ledger.resolve(ids[4], DID_NOT_HAPPEN))
    listed = effects(ledger)
    assert [e.effect_id for e in listed] == [ids[1], ids[2]]
    assert [e.state for e in listed] == ["unknown", "intended"]


def test_an_empty_ledger_has_nothing_unresolved(ledger: EffectLedger) -> None:
    assert effects(ledger) == ()


def of_session(ledger: EffectLedger, session_id: str) -> tuple[Effect, ...]:
    listed = run(ledger.effects_of(session_id))
    assert not isinstance(listed, Failure), listed
    return listed


def test_effects_of_gives_every_row_of_one_session_in_each_state_oldest_first(
    ledger: EffectLedger,
) -> None:
    ids = [
        begun(run(ledger.begin(action(call_index=n), None, None))).effect.effect_id
        for n in range(4)
    ]
    other = begun(run(ledger.begin(action("sess-b"), None, None))).effect.effect_id
    run(ledger.finish(ids[0], DONE))
    run(ledger.finish(ids[1], TIMED_OUT))
    run(ledger.resolve(ids[1], HAPPENED))
    run(ledger.finish(ids[2], FAILED))
    listed = of_session(ledger, "sess-a")
    assert [e.effect_id for e in listed] == ids
    assert [e.state for e in listed] == ["done", "resolved", "failed", "intended"]
    assert listed[1].resolution == HAPPENED
    assert [e.effect_id for e in of_session(ledger, "sess-b")] == [other]


def test_a_session_with_no_effect_has_none(ledger: EffectLedger) -> None:
    run(ledger.begin(action("sess-b"), None, None))
    assert of_session(ledger, "sess-a") == ()


def test_effect_gives_one_row_by_its_id_as_it_now_stands(
    ledger: EffectLedger,
) -> None:
    first = begun(run(ledger.begin(action(call_index=0), None, None))).effect
    second = begun(run(ledger.begin(action(call_index=1), None, None))).effect
    run(ledger.finish(second.effect_id, DONE_WITH_UNDO))
    assert run(ledger.effect(first.effect_id)) == first
    found = run(ledger.effect(second.effect_id))
    assert found == of_session(ledger, "sess-a")[1]
    assert isinstance(found, Effect) and found.state == "done"


def test_effect_gives_none_for_an_id_never_given_out(ledger: EffectLedger) -> None:
    made = begun(run(ledger.begin(action(), None, None))).effect
    assert run(ledger.effect(made.effect_id + 1)) is None
    assert run(ledger.effect(made.effect_id - 1)) is None


BROKEN_ACTIONS = {
    "a session id that breaks the rule": dataclasses.replace(
        action(), session_id="-sess"
    ),
    "a negative reply seq": dataclasses.replace(action(), reply_seq=-1),
    "a negative call index": dataclasses.replace(action(), call_index=-1),
    "a negative attempt": dataclasses.replace(action(), attempt=-1),
    "a key that is no hash": dataclasses.replace(action(), effect_key="key-1"),
    "an action hash that is no hash": dataclasses.replace(
        action(), action_hash="A" * 64
    ),
    "v zero": dataclasses.replace(action(), v=0),
    "arguments that are no JSON": dataclasses.replace(
        action(), args={"ratio": math.nan}
    ),
}


@pytest.mark.parametrize("broken", BROKEN_ACTIONS.values(), ids=BROKEN_ACTIONS.keys())
def test_an_action_that_breaks_a_rule_is_refused(
    ledger: EffectLedger, broken: Action
) -> None:
    failure = failure_of(run(ledger.begin(broken, None, None)))
    assert (failure.kind, failure.effect) == ("invalid_input", "none")
    assert effects(ledger) == ()


BIG = {"kind": "blob", "v": 1, "text": "x" * MAX_RECORD_BYTES}


def test_a_value_over_the_size_limit_is_too_large_and_saves_nothing(
    ledger: EffectLedger,
) -> None:
    big_action = dataclasses.replace(action(), args=BIG)
    for probe, undo, made in (
        (BIG, None, action()),
        (None, BIG, action()),
        (None, None, big_action),
    ):
        failure = failure_of(run(ledger.begin(made, probe, undo)))
        assert (failure.kind, failure.effect) == ("too_large", "none")
    assert effects(ledger) == ()
    effect_id = begun(run(ledger.begin(action(), None, None))).effect.effect_id
    big_result = EffectResult(outcome="unknown", output=BIG)
    assert failure_of(run(ledger.finish(effect_id, big_result))).kind == "too_large"
    run(ledger.finish(effect_id, TIMED_OUT))
    big_outcome = Outcome(happened=True, settled_by="check", evidence=BIG)
    assert failure_of(run(ledger.resolve(effect_id, big_outcome))).kind == ("too_large")
    assert only(ledger).state == "unknown"


def finished(ledger: EffectLedger, result: EffectResult, call_index: int = 0) -> int:
    """Begin an action and finish it with `result`, and give its id."""
    effect_id = begun(
        run(ledger.begin(action(call_index=call_index), None, None))
    ).effect.effect_id
    assert run(ledger.finish(effect_id, result)) is None
    return effect_id


def row_of(ledger: EffectLedger, effect_id: int) -> Effect:
    (found,) = [e for e in of_session(ledger, "sess-a") if e.effect_id == effect_id]
    return found


def test_a_done_effect_is_marked_undone_by_the_undo_s_own(
    ledger: EffectLedger, clock: FakeClock
) -> None:
    effect_id = finished(ledger, DONE)
    by = finished(ledger, DONE, call_index=1)
    clock.wall += timedelta(hours=2)
    assert run(ledger.mark_undone(effect_id, by)) is None
    effect = row_of(ledger, effect_id)
    assert (effect.state, effect.undone_by) == ("undone", by)
    assert effect.undone_at == "2026-11-26T09:35:12.345Z"
    assert effect.result == DONE
    assert (row_of(ledger, by).state, row_of(ledger, by).undone_by) == ("done", None)


def test_an_effect_settled_as_having_happened_can_be_undone(
    ledger: EffectLedger,
) -> None:
    effect_id = finished(ledger, TIMED_OUT)
    run(ledger.resolve(effect_id, HAPPENED))
    by = finished(ledger, DONE, call_index=1)
    assert run(ledger.mark_undone(effect_id, by)) is None
    effect = row_of(ledger, effect_id)
    assert (effect.state, effect.resolution) == ("undone", HAPPENED)


def test_a_second_mark_by_the_same_undo_changes_nothing_and_another_conflicts(
    ledger: EffectLedger, clock: FakeClock
) -> None:
    effect_id = finished(ledger, DONE)
    by = finished(ledger, DONE, call_index=1)
    other = finished(ledger, DONE, call_index=2)
    run(ledger.mark_undone(effect_id, by))
    first = row_of(ledger, effect_id)
    clock.wall += timedelta(hours=1)
    assert run(ledger.mark_undone(effect_id, by)) is None
    assert row_of(ledger, effect_id) == first
    failure = failure_of(run(ledger.mark_undone(effect_id, other)))
    assert (failure.kind, failure.effect) == ("conflict", "none")
    assert row_of(ledger, effect_id) == first


@pytest.mark.parametrize("ending", ["intended", "failed", "unknown", "never"])
def test_only_an_effect_that_happened_is_marked_undone(
    ledger: EffectLedger, ending: str
) -> None:
    effect_id = begun(run(ledger.begin(action(), None, None))).effect.effect_id
    if ending != "intended":
        run(ledger.finish(effect_id, FAILED if ending == "failed" else TIMED_OUT))
    if ending == "never":
        run(ledger.resolve(effect_id, DID_NOT_HAPPEN))
    before = row_of(ledger, effect_id)
    by = finished(ledger, DONE, call_index=1)
    failure = failure_of(run(ledger.mark_undone(effect_id, by)))
    assert (failure.kind, failure.effect) == ("conflict", "none")
    assert row_of(ledger, effect_id) == before


@pytest.mark.parametrize("missing", [0, -1, 99])
def test_a_mark_with_an_id_never_given_out_is_refused(
    ledger: EffectLedger, missing: int
) -> None:
    effect_id = finished(ledger, DONE)
    for marked, by in ((missing, effect_id), (effect_id, missing)):
        failure = failure_of(run(ledger.mark_undone(marked, by)))
        assert failure.kind == "invalid_input"
    assert row_of(ledger, effect_id).state == "done"


def test_went_out_gives_what_left_this_mac_newest_first(ledger: EffectLedger) -> None:
    def made(n: int, **fields: Any) -> int:
        out = dataclasses.replace(
            action(call_index=n), outward=True, action_class="irreversible"
        )
        begin = ledger.begin(dataclasses.replace(out, **fields), None, None)
        return begun(run(begin)).effect.effect_id

    sent = made(0)
    here = made(1, outward=False)
    read = made(2, action_class="read")
    undo = made(3, tool="undo")
    failed, not_known, never, back = made(4), made(5), made(6), made(7)
    made(8)
    for each in (sent, here, read, undo, back):
        run(ledger.finish(each, DONE))
    run(ledger.finish(failed, FAILED))
    for each in (not_known, never):
        run(ledger.finish(each, TIMED_OUT))
    run(ledger.resolve(never, dataclasses.replace(HAPPENED, happened=False)))
    run(ledger.mark_undone(back, undo))

    def ids(before: int | None, limit: int) -> list[int]:
        found = run(ledger.went_out(before, limit))
        assert not isinstance(found, Failure), found
        return [each.effect_id for each in found]

    assert ids(None, 10) == [back, not_known, sent]
    assert ids(None, 2) == [back, not_known]
    assert ids(not_known, 10) == [sent]
    run(ledger.resolve(not_known, HAPPENED))
    assert ids(None, 10) == [back, not_known, sent]
