"""Where a candidate stands, and since when, from the rollout's rows."""

import dataclasses

from lamplighter.core.link.candidate_stage import StageNow, candidate_stage
from lamplighter.ports import MoveRow, RolloutRow
from tests.rollout_kit import (
    AT,
    FIRST,
    LATER,
    SECOND,
    THIRD,
    candidate,
    in_share,
    override,
    report,
    reverted,
    whole_rollout,
    withdrawn,
)


def stage(rows: list[RolloutRow], config: str = SECOND) -> str | None:
    now = candidate_stage(rows, config)
    return None if now is None else now.stage


def later(row: MoveRow) -> MoveRow:
    return dataclasses.replace(row, at=LATER)


def test_a_candidate_with_no_row_has_no_stage() -> None:
    assert candidate_stage([override(FIRST, None)], SECOND) is None


def test_a_stored_candidate_is_suggested_since_its_row() -> None:
    rows: list[RolloutRow] = [override(FIRST, None), candidate(SECOND, FIRST)]
    assert candidate_stage(rows, SECOND) == StageNow("suggested", AT)


def test_each_move_of_its_rollout_is_its_stage() -> None:
    rows = in_share()
    assert [stage(rows[: n + 1]) for n in range(1, len(rows))] == [
        "suggested",
        "gate_passed",
        "shadow",
        "shadow",
        "share",
    ]
    assert stage(whole_rollout()) == "promoted"


def test_the_time_is_the_row_that_set_the_stage() -> None:
    rows = in_share()
    last = rows[-1]
    assert isinstance(last, MoveRow)
    rows[-1] = later(last)
    assert candidate_stage([*rows, report(SECOND, "share")], SECOND) == StageNow(
        "share", LATER
    )


def test_a_withdrawal_names_it() -> None:
    assert stage([*in_share(), withdrawn(SECOND, "worse")]) == "withdrawn"


def test_an_override_or_a_going_back_ends_its_rollout() -> None:
    assert stage([*in_share(), override(THIRD, FIRST)]) == "withdrawn"
    assert stage([*in_share(), reverted(THIRD, FIRST)]) == "withdrawn"


def test_an_override_of_its_own_config_promotes_it() -> None:
    rows = [*in_share(), override(SECOND, FIRST, candidate=SECOND)]
    assert stage(rows) == "promoted"


def test_a_going_back_that_leaves_it_reverts_it_and_one_to_it_promotes_it() -> None:
    rows = [*whole_rollout(), reverted(FIRST, SECOND)]
    assert stage(rows) == "reverted"
    assert stage([*rows, reverted(SECOND, FIRST)]) == "promoted"


def test_a_suggested_one_stays_so_when_others_move() -> None:
    rows: list[RolloutRow] = [
        override(FIRST, None),
        candidate(SECOND, FIRST),
        *whole_rollout(THIRD)[1:],
        override(FIRST, THIRD),
        reverted(THIRD, FIRST),
    ]
    assert stage(rows) == "suggested"


def test_a_promoted_one_replaced_by_another_stays_promoted() -> None:
    rows = [*whole_rollout(), *whole_rollout(THIRD, SECOND)[1:]]
    assert stage(rows) == "promoted"
