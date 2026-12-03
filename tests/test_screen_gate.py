"""The gate's rule for a change to `[screen]`, as the rollout ledger checks a row."""

import dataclasses
import json
from collections.abc import Callable, Sequence

import pytest

from lamplighter.ports import (
    DecisionFacts,
    DecisionWhy,
    Failure,
    GateOutcome,
    GatePassedMove,
    GateScreen,
    MoveRow,
    RolloutRow,
    ScreenOutcomes,
    ScreenTestFacts,
    ScreenValues,
    read_rollout_row,
    refused_rollout_row,
    rollout_row_text,
)
from tests.rollout_kit import FIRST, SECOND, candidate, gate_passed, override

ADAPTER = "f" * 64
WEIGHTS = "9" * 64
VALUES = ScreenValues(
    weights_sha256=WEIGHTS,
    adapter_sha256=ADAPTER,
    yes_token_id=9834,
    threshold_ppm=871_000,
)
TEST = ScreenTestFacts(row_id="made-up-test-row", values=VALUES, pass_mark_met=True)
NO_DIFFERENCE = DecisionFacts(why="no_clear_difference", cost_guard_passed=True)
SCREENED = ScreenOutcomes(hit=3, clear=900, unclear=7, unscreened=10)
SCREEN_ON = GateScreen(
    enabled=True,
    values=VALUES,
    test=TEST,
    dev=NO_DIFFERENCE,
    held_out=NO_DIFFERENCE,
    counts=SCREENED,
)


def screen_rows() -> list[RolloutRow]:
    return [
        override(FIRST, None),
        candidate(SECOND, FIRST, surface="settings", target="screen"),
    ]


def screen_pass(
    screen: GateScreen | None = SCREEN_ON,
    outcome: GateOutcome = "inconclusive",
    guard_down: int = 0,
) -> MoveRow:
    row = gate_passed(SECOND, FIRST)
    assert isinstance(row.body, GatePassedMove)
    sides = {
        name: dataclasses.replace(side, outcome=outcome, guard_down=guard_down)
        for name, side in (("dev", row.body.dev), ("held_out", row.body.held_out))
    }
    body = dataclasses.replace(row.body, screen=screen, **sides)
    return dataclasses.replace(row, body=body, v=2)


def with_screen(**fields: object) -> MoveRow:
    return screen_pass(dataclasses.replace(SCREEN_ON, **fields))


def refused(row: RolloutRow, rows: Sequence[RolloutRow] | None = None) -> str:
    found = refused_rollout_row(screen_rows() if rows is None else rows, row)
    assert isinstance(found, Failure), "the row was let through"
    assert found.kind == "invalid_input"
    return found.message


def let_through(row: RolloutRow) -> None:
    assert refused_rollout_row(screen_rows(), row) is None


def test_no_clear_difference_with_its_test_passes_the_screen() -> None:
    let_through(screen_pass())
    let_through(screen_pass(outcome="keep"))


def test_a_screen_turned_off_needs_only_the_decisions() -> None:
    off = dataclasses.replace(
        SCREEN_ON,
        enabled=False,
        test=None,
        counts=ScreenOutcomes(hit=0, clear=0, unclear=0, unscreened=0),
    )
    let_through(screen_pass(off))
    failed = dataclasses.replace(
        off, dev=dataclasses.replace(NO_DIFFERENCE, why="worse")
    )
    assert "The dev decision is inconclusive, for worse." in refused(
        screen_pass(failed)
    )


@pytest.mark.parametrize(
    "why", ["budget_reached", "infra_over_limit", "task_without_valid_trial"]
)
def test_a_decision_that_did_not_finish_is_not_no_worse(why: DecisionWhy) -> None:
    stopped = DecisionFacts(why=why, cost_guard_passed=False)
    message = refused(with_screen(held_out=stopped))
    assert message == (
        f"The held-out decision is inconclusive, for {why}. A change to the"
        " screen needs a keep or no clear difference."
    )


def test_a_reject_does_not_pass_the_screen() -> None:
    worse = DecisionFacts(why="worse", cost_guard_passed=True)
    message = refused(screen_pass(dataclasses.replace(SCREEN_ON, dev=worse), "reject"))
    assert message.startswith("The dev decision is reject, for worse.")


def test_a_failed_cost_guard_does_not_pass_the_screen() -> None:
    costly = DecisionFacts(why="no_clear_difference", cost_guard_passed=False)
    assert refused(with_screen(dev=costly)) == "The cost guard failed on the dev set."


def test_the_guard_down_on_a_side_does_not_pass_the_screen() -> None:
    assert refused(screen_pass(guard_down=2)) == (
        "The guard is down by 2 or more on the dev set."
    )
    let_through(screen_pass(guard_down=1))


def test_no_test_that_met_the_pass_mark_does_not_pass_the_screen() -> None:
    assert refused(with_screen(test=None)) == (
        "No test of the screen chose adapter ffffffffffff."
    )
    missed = dataclasses.replace(TEST, pass_mark_met=False)
    assert refused(with_screen(test=missed)) == (
        "The screen's test did not meet its pass mark."
    )


@pytest.mark.parametrize(
    "field", ["weights_sha256", "adapter_sha256", "yes_token_id", "threshold_ppm"]
)
def test_a_test_of_other_values_does_not_pass_the_screen(field: str) -> None:
    other = {
        "weights_sha256": "8" * 64,
        "adapter_sha256": "7" * 64,
        "yes_token_id": 902,
        "threshold_ppm": 870_000,
    }[field]
    test = dataclasses.replace(
        TEST, values=dataclasses.replace(VALUES, **{field: other})
    )
    assert refused(with_screen(test=test)) == (
        "The candidate's screen is not the one its test read."
    )


def test_trials_that_screened_nothing_do_not_pass_the_screen() -> None:
    nothing = ScreenOutcomes(hit=0, clear=0, unclear=0, unscreened=40)
    assert refused(with_screen(counts=nothing)) == (
        "The candidate's trials screened no result."
    )
    one = ScreenOutcomes(hit=0, clear=0, unclear=1, unscreened=0)
    let_through(with_screen(counts=one))


def test_more_than_50_in_1000_unscreened_does_not_pass_the_screen() -> None:
    at_most = ScreenOutcomes(hit=50, clear=850, unclear=50, unscreened=50)
    let_through(with_screen(counts=at_most))
    over = ScreenOutcomes(hit=50, clear=849, unclear=50, unscreened=51)
    assert refused(with_screen(counts=over)) == (
        "51 of the candidate's 1000 screen results were not screened, more"
        " than 50 in 1,000."
    )


def test_the_screens_facts_come_exactly_with_a_change_to_the_screen() -> None:
    message = (
        "A gate pass keeps the screen's facts exactly when its candidate"
        " changes [screen]."
    )
    assert refused(screen_pass(None)) == message
    skill = [override(FIRST, None), candidate(SECOND, FIRST)]
    assert refused(screen_pass(), skill) == message


def test_a_gate_pass_of_the_first_version_reads_with_no_screen() -> None:
    first = gate_passed(SECOND, FIRST)
    plain = json.loads(rollout_row_text(first))
    del plain["body"]["screen"]
    assert read_rollout_row(json.dumps(plain)) == first


def test_a_gate_pass_of_the_second_version_must_say_its_screen() -> None:
    plain = json.loads(rollout_row_text(screen_pass(None)))
    del plain["body"]["screen"]
    with pytest.raises(ValueError):
        read_rollout_row(json.dumps(plain))


def test_only_a_gate_pass_of_the_second_version_keeps_a_screen() -> None:
    row = screen_pass()
    assert read_rollout_row(rollout_row_text(row)) == row
    first = dataclasses.replace(row, v=1)
    assert "a gate pass of the first version" in refused(first)
    later = dataclasses.replace(override(FIRST, None), v=2)
    assert "version 2" in refused(later, [])


@pytest.mark.parametrize(
    "broken",
    [
        lambda: with_screen(values=dataclasses.replace(VALUES, adapter_sha256="x")),
        lambda: with_screen(values=dataclasses.replace(VALUES, threshold_ppm=-1)),
        lambda: with_screen(test=dataclasses.replace(TEST, row_id="")),
        lambda: with_screen(
            counts=ScreenOutcomes(hit=-1, clear=1, unclear=0, unscreened=0)
        ),
    ],
)
def test_screen_facts_not_of_their_shape_are_refused(
    broken: Callable[[], RolloutRow],
) -> None:
    assert "not one of the ledger's" in refused(broken())


def test_decisions_of_the_wrong_sets_do_not_pass_the_screen() -> None:
    row = screen_pass()
    body = row.body
    assert isinstance(body, GatePassedMove)
    swapped = dataclasses.replace(body, dev=body.held_out, held_out=body.dev)
    assert refused(dataclasses.replace(row, body=swapped)) == (
        "The decisions are not of the dev set and the held-out set."
    )
