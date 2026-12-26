"""What the rollout rows add up to, and the rollout's laws over random runs of acts."""

import dataclasses
import random
from collections.abc import Callable

import pytest

from lamplighter.ports import (
    Approval,
    CandidateRow,
    GatePassedMove,
    MoveRow,
    NoticeRow,
    OverrideRow,
    PromotedMove,
    RevertedMove,
    RolloutRow,
    refused_rollout_row,
    rollout_state,
)
from tests.rollout_kit import (
    AT,
    FIRST,
    FOURTH,
    LATER,
    OTHER_REVISION,
    SECOND,
    THIRD,
    by_rule,
    candidate,
    gate_passed,
    in_share,
    notice,
    override,
    promoted,
    report,
    reverted,
    shadow,
    share,
    whole_rollout,
    withdrawn,
)


def test_no_rows_is_no_config_in_use() -> None:
    state = rollout_state([])
    assert (state.active, state.history, state.revert_to) == (None, (), None)
    assert (state.rollout, state.out_of_use, state.streak) == (None, frozenset(), 0)


def test_an_override_makes_a_config_active_and_keeps_the_old_one_in_use() -> None:
    state = rollout_state([override(FIRST, None), override(SECOND, FIRST)])
    assert (state.active, state.history, state.revert_to) == (
        SECOND,
        (FIRST, SECOND),
        FIRST,
    )
    assert state.out_of_use == frozenset()


def test_each_stage_of_a_rollout_is_read_from_the_rows() -> None:
    rows = in_share()
    stages = [rollout_state(rows[:n]).rollout for n in range(2, len(rows) + 1)]
    assert [None if s is None else s.stage for s in stages] == [
        None,
        "gate_passed",
        "shadow",
        "shadow",
        "share",
    ]
    last = stages[-1]
    assert last is not None
    assert last.share_permille == 200
    assert last.shadow_report == rows[4]
    assert last.stage_since == rows[5].at


def test_a_promotion_takes_nothing_out_of_use() -> None:
    state = rollout_state(whole_rollout())
    assert (state.active, state.revert_to, state.rollout) == (SECOND, FIRST, None)
    assert state.out_of_use == frozenset()
    assert state.streak == 1


def test_a_withdrawal_takes_the_candidate_out_of_use() -> None:
    state = rollout_state([*in_share(), withdrawn(SECOND, "tripwire")])
    assert (state.active, state.rollout, state.streak) == (FIRST, None, 0)
    assert state.out_of_use == {SECOND}


def test_an_override_cuts_a_rollout_short() -> None:
    state = rollout_state([*in_share(), override(THIRD, FIRST)])
    assert (state.active, state.rollout) == (THIRD, None)
    assert state.out_of_use == {SECOND}


def test_an_override_of_the_candidate_in_rollout_keeps_it_in_use() -> None:
    state = rollout_state([*in_share(), override(SECOND, FIRST, candidate=SECOND)])
    assert (state.active, state.out_of_use) == (SECOND, frozenset())


def test_a_revert_takes_the_config_it_leaves_out_of_use() -> None:
    state = rollout_state([*whole_rollout(), reverted(FIRST, SECOND)])
    assert (state.active, state.revert_to, state.streak) == (FIRST, None, 0)
    assert state.out_of_use == {SECOND}


def test_a_revert_cuts_a_rollout_short() -> None:
    rows = [*whole_rollout(), candidate(THIRD, SECOND), gate_passed(THIRD, SECOND)]
    state = rollout_state([*rows, reverted(FIRST, SECOND)])
    assert state.rollout is None
    assert state.out_of_use == {SECOND, THIRD}


def test_a_gate_pass_brings_a_withdrawn_candidate_back_into_use() -> None:
    rows = [*in_share(), withdrawn(SECOND, "code_changed")]
    state = rollout_state([*rows, gate_passed(SECOND, FIRST, OTHER_REVISION)])
    assert state.out_of_use == frozenset()
    assert state.rollout is not None and state.rollout.shadow_report is None


def test_revert_to_walks_back_down_the_promotions() -> None:
    rows: list[RolloutRow] = [
        override(FIRST, None),
        override(SECOND, FIRST),
        override(THIRD, SECOND),
    ]
    assert rollout_state(rows).revert_to == SECOND
    rows.append(reverted(SECOND, THIRD))
    assert rollout_state(rows).revert_to == FIRST
    rows.append(reverted(FIRST, SECOND))
    assert rollout_state(rows).revert_to is None


def test_a_revert_goes_back_to_the_last_time_its_config_was_active() -> None:
    # FIRST was active twice. Going back to it leaves the stack as it was
    # the second time, with SECOND under it, and not as it was the first.
    rows = [
        override(FIRST, None),
        override(SECOND, FIRST),
        override(FIRST, SECOND),
        override(THIRD, FIRST),
        reverted(FIRST, THIRD),
    ]
    state = rollout_state(rows)
    assert (state.active, state.revert_to) == (FIRST, SECOND)


def test_a_revert_off_the_stack_can_itself_be_undone() -> None:
    rows = [
        override(FIRST, None),
        override(SECOND, FIRST),
        reverted(FIRST, SECOND),
        reverted(SECOND, FIRST),
    ]
    state = rollout_state(rows)
    assert (state.active, state.revert_to, state.out_of_use) == (
        SECOND,
        FIRST,
        {FIRST},
    )


def test_the_streak_counts_promotions_since_the_last_override() -> None:
    rows = whole_rollout()
    rows += _promotion(THIRD, SECOND)
    assert rollout_state(rows).streak == 2
    assert rollout_state([*rows, override(FOURTH, THIRD)]).streak == 0


@pytest.mark.parametrize(
    "ending",
    [
        lambda: withdrawn(THIRD, "tripwire"),
        lambda: reverted(FIRST, SECOND),
        lambda: override(FOURTH, SECOND),
    ],
)
def test_a_withdrawal_revert_or_override_ends_the_streak(
    ending: Callable[[], RolloutRow],
) -> None:
    rows = [*whole_rollout(), candidate(THIRD, SECOND), gate_passed(THIRD, SECOND)]
    assert rollout_state(rows).streak == 1
    assert rollout_state([*rows, ending()]).streak == 0


def test_a_candidate_withdrawn_before_its_trial_leaves_the_rollout_as_it_was() -> None:
    rows = [*whole_rollout(), candidate(THIRD, SECOND), candidate(FOURTH, SECOND)]
    rows.append(gate_passed(THIRD, SECOND))
    before = rollout_state(rows)
    after = rollout_state([*rows, withdrawn(FOURTH, "you")])
    assert after.rollout == before.rollout and after.rollout is not None
    assert after.streak == before.streak == 1
    assert after.out_of_use == before.out_of_use | {FOURTH}


def _promotion(config: str, active: str) -> list[RolloutRow]:
    gate = gate_passed(config, active)
    shadow_report = report(config, "shadow")
    share_report = report(config, "share")
    return [
        candidate(config, active),
        gate,
        shadow(config),
        shadow_report,
        share(config, shadow_report.row_id),
        share_report,
        promoted(config, share_report.row_id),
    ]


# The laws, over seeded random runs of commands and service acts, with code
# upgrades and retries, as the design's review ran them.
_CONFIGS = tuple(f"{n:x}" * 64 for n in range(1, 10))
_REVISIONS = ("1" * 40, "2" * 40, "3" * 40)
# A wait's end and a promotion's time are drawn from these, so that a
# promotion before the wait ends is tried.
_TIMES = (AT, "2026-11-30T10:00:00.000Z", LATER)


@dataclasses.dataclass
class _World:
    rows: list[RolloutRow] = dataclasses.field(default_factory=list[RolloutRow])
    revision: str = _REVISIONS[0]
    tried: list[RolloutRow] = dataclasses.field(default_factory=list[RolloutRow])


def _attempt(world: _World, chance: random.Random) -> RolloutRow:
    state = rollout_state(world.rows)
    rollout = state.rollout
    active = state.active or chance.choice(_CONFIGS)
    config = chance.choice(_waiting_candidates(world.rows, state.active) or _CONFIGS)
    stale = chance.choice(_CONFIGS)
    shadow_report = None if rollout is None else rollout.shadow_report
    share_report = None if rollout is None else rollout.share_report
    in_rollout = config if rollout is None else rollout.candidate
    choices = [
        lambda: override(config, state.active),
        lambda: override(config, stale),
        lambda: candidate(config, active),
        lambda: candidate(config, stale),
        lambda: gate_passed(config, active, world.revision),
        lambda: gate_passed(config, stale, world.revision),
        lambda: shadow(in_rollout, world.revision),
        lambda: report(in_rollout, "shadow", chance.choice([None, "failed"])),
        lambda: share(in_rollout, _id(shadow_report), world.revision),
        lambda: report(
            in_rollout,
            "share",
            chance.choice([None, "worse"]),
            wait=chance.random() < 0.5,
            streak_needed=chance.randrange(3),
        ),
        lambda: notice(in_rollout, _id(share_report), chance.choice(_TIMES)),
        lambda: promoted(in_rollout, _id(share_report), revision=world.revision),
        lambda: promoted(
            in_rollout,
            _id(share_report),
            Approval(kind="wait", rule=None),
            revision=world.revision,
            at=chance.choice(_TIMES),
        ),
        lambda: withdrawn(in_rollout, chance.choice(["you", "tripwire"])),
        lambda: reverted(state.revert_to or config, active),
        lambda: reverted(chance.choice(state.history or _CONFIGS), active),
        lambda: promoted(
            in_rollout,
            _id(share_report),
            by_rule("share_report"),
            revision=world.revision,
        ),
    ]
    if world.tried and chance.random() < 0.05:
        # A retry of a row already tried, as after a timeout.
        return chance.choice(world.tried)
    if chance.random() < 0.5:
        # Most acts are the next step a real service or command would
        # take, so that runs reach shares, waits and promotions.
        return choices[_next_step(world.rows, chance)]()
    return chance.choice(choices)()


def _next_step(rows: list[RolloutRow], chance: random.Random) -> int:
    # The index in `_attempt`'s list of the act that moves things on.
    state = rollout_state(rows)
    rollout = state.rollout
    if state.active is None:
        return 0
    if rollout is None:
        return chance.choice([2, 4, 4])
    if rollout.stage == "gate_passed":
        return 6
    if rollout.stage == "shadow":
        return 7 if rollout.shadow_report is None else 8
    if rollout.share_report is None:
        return 9
    if rollout.share_report.body.wait and rollout.notice is None:
        return 10
    return chance.choice([11, 12, 13])


def _waiting_candidates(rows: list[RolloutRow], active: str | None) -> list[str]:
    return [
        r.body.candidate
        for r in rows
        if isinstance(r, CandidateRow) and r.body.parent == active
    ]


def _id(row: RolloutRow | None) -> str:
    return "row-none" if row is None else row.row_id


def _check_laws(rows: list[RolloutRow]) -> None:
    state = rollout_state(rows)
    # Each row is checked once, when it is added, against the rows before it.
    _check_the_new_config_was_approved(rows[:-1], rows[-1])
    _check_a_promotion_was_approved(rows[:-1], rows[-1])
    # A run may always start on the active config.
    assert state.active not in state.out_of_use
    if state.active is not None:
        for config in {state.revert_to, *state.history} - {None, state.active}:
            assert config is not None
            assert refused_rollout_row(rows, reverted(config, state.active)) is None
        old = next((c for c in state.history if c != state.active), None)
        if old is not None and state.rollout is None:
            fresh = next(c for c in _CONFIGS if c not in state.history)
            with_candidate = [*rows, candidate(fresh, state.active)]
            found = refused_rollout_row(with_candidate, gate_passed(fresh, old))
            assert found is not None and found.kind == "conflict"


def _check_the_new_config_was_approved(rows: list[RolloutRow], row: RolloutRow) -> None:
    # A config made active by a promotion stands on a keep against the
    # config it replaced, at the promotion's own code revision.
    if isinstance(row, OverrideRow):
        assert row.body.approved_by.kind == "you"
    if isinstance(row, MoveRow) and isinstance(row.body, PromotedMove):
        before = rollout_state(rows)
        assert before.rollout is not None
        gate = before.rollout.gate_passed.body
        assert isinstance(gate, GatePassedMove)
        assert before.rollout.gate_passed.code_revision == row.code_revision
        assert gate.held_out.outcome == "keep"
        assert gate.held_out.config_ids == (before.active, row.body.candidate)
    if isinstance(row, MoveRow) and isinstance(row.body, RevertedMove):
        assert row.body.to in rollout_state(rows).history


def _check_a_promotion_was_approved(rows: list[RolloutRow], row: RolloutRow) -> None:
    if not (isinstance(row, MoveRow) and isinstance(row.body, PromotedMove)):
        return
    assert row.body.approved_by.kind in ("you", "wait")
    if row.body.approved_by.kind == "wait":
        before = rollout_state(rows).rollout
        assert before is not None
        assert isinstance(before.notice, NoticeRow)
        assert before.notice.body.promote_after <= row.at


@pytest.mark.parametrize("seed", range(3))
def test_the_rollout_laws_hold_over_random_acts(seed: int) -> None:
    # 3 seeds of 100 runs of 40 acts each; the slow test runs 3,000.
    assert _promotions_in_random_runs(seed) > 0


@pytest.mark.slow
@pytest.mark.parametrize("seed", range(3, 30))
def test_the_rollout_laws_hold_over_many_more_random_acts(seed: int) -> None:
    assert _promotions_in_random_runs(seed) > 0


def _promotions_in_random_runs(seed: int) -> int:
    promotions = 0
    for run in range(100):
        rows = _random_run(random.Random(seed * 100 + run))
        promotions += sum(
            isinstance(r, MoveRow) and isinstance(r.body, PromotedMove) for r in rows
        )
    return promotions


def _random_run(chance: random.Random) -> list[RolloutRow]:
    world = _World()
    for _ in range(40):
        if chance.random() < 0.05:
            world.revision = chance.choice(_REVISIONS)
        row = _attempt(world, chance)
        world.tried.append(row)
        if refused_rollout_row(world.rows, row) is None:
            world.rows.append(row)
            _check_laws(world.rows)
    return world.rows
