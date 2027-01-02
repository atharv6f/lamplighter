"""The rollout ledger's rules: each refuses a row no other rule refuses."""

import dataclasses
import json
from collections.abc import Callable, Sequence

import pytest

from lamplighter.ports import (
    Approval,
    CandidateRow,
    Failure,
    FromChat,
    GatePassedMove,
    MoveRow,
    PromotedMove,
    Proposer,
    RolloutRow,
    read_rollout_row,
    refused_rollout_row,
    rollout_row_text,
)
from tests.rollout_kit import (
    FIRST,
    LATER,
    OTHER_REVISION,
    SECOND,
    THIRD,
    YOU,
    by_rule,
    candidate,
    gate_passed,
    gate_side,
    in_share,
    move,
    notice,
    override,
    promoted,
    proposal_refused,
    report,
    reverted,
    shadow,
    share,
    source,
    tag,
    whole_rollout,
    withdrawn,
)


def refusal(rows: Sequence[RolloutRow], row: RolloutRow) -> tuple[str, str]:
    found = refused_rollout_row(rows, row)
    assert isinstance(found, Failure), "the row was let through"
    assert found.effect == "none"
    return found.kind, found.message


def let_through(rows: Sequence[RolloutRow]) -> None:
    for number, row in enumerate(rows):
        found = refused_rollout_row(rows[:number], row)
        assert found is None, (number, found)


def gate_body(row: MoveRow) -> GatePassedMove:
    assert isinstance(row.body, GatePassedMove)
    return row.body


def with_gate(row: MoveRow, **fields: object) -> MoveRow:
    return dataclasses.replace(row, body=dataclasses.replace(gate_body(row), **fields))


def started() -> list[RolloutRow]:
    return [override(FIRST, None), candidate(SECOND, FIRST)]


def test_a_whole_rollout_and_every_kind_of_row_is_let_through() -> None:
    rows = whole_rollout()
    let_through([*rows, tag(), tag(None, SECOND), source(), proposal_refused()])


def test_an_override_from_before_chats_made_skills_reads_as_made_by_you() -> None:
    row = override(FIRST, None)
    plain = json.loads(rollout_row_text(row))
    del plain["body"]["from_chat"]
    assert read_rollout_row(json.dumps(plain)) == row


def test_an_override_that_a_chat_made_keeps_its_chat() -> None:
    row = override(FIRST, None)
    asked = FromChat("trip-plans", "s-1", "r-1", "Made the skill.")
    made = dataclasses.replace(row, body=dataclasses.replace(row.body, from_chat=asked))
    assert read_rollout_row(rollout_row_text(made)) == made


def test_an_override_that_lacks_any_other_field_is_no_row() -> None:
    plain = json.loads(rollout_row_text(override(FIRST, None)))
    del plain["body"]["from_chat"], plain["body"]["reason"]
    with pytest.raises(ValueError, match="reason"):
        read_rollout_row(json.dumps(plain))


def agent_skill(proposer: Proposer) -> CandidateRow:
    row = candidate(SECOND, FIRST)
    body = dataclasses.replace(
        row.body, proposer=proposer, failure_type=None, unmeasured=True, cases=()
    )
    return dataclasses.replace(row, body=body)


def test_an_agent_s_skill_names_no_model_and_no_cost() -> None:
    no_call = Proposer("agent", None, 0, 0, 0)
    let_through([override(FIRST, None), agent_skill(no_call)])
    for called in (
        Proposer("agent", "made-up-model", 0, 0, 0),
        Proposer("agent", None, 1, 0, 0),
    ):
        kind, message = refusal([override(FIRST, None)], agent_skill(called))
        assert kind == "invalid_input"
        assert "a change by agent with a model call" in message
    yours = candidate(SECOND, FIRST)
    paid = Proposer("you", None, 0, 0, 1)
    by_hand = dataclasses.replace(
        yours, body=dataclasses.replace(yours.body, proposer=paid)
    )
    _, message = refusal([override(FIRST, None)], by_hand)
    assert "a change by you with a model call" in message


# Rule 1: the shape.
@pytest.mark.parametrize(
    "broken",
    [
        lambda: dataclasses.replace(override(FIRST, None), v=2),
        lambda: dataclasses.replace(override(FIRST, None), at="yesterday"),
        lambda: dataclasses.replace(override(FIRST, None), code_revision=""),
        lambda: override("not-a-config-id", None),
        lambda: tag(None, None),
        lambda: override(FIRST, None, approved_by=Approval(kind="rule", rule=None)),
    ],
)
def test_a_row_not_of_the_ledgers_shape_is_refused(
    broken: Callable[[], RolloutRow],
) -> None:
    kind, message = refusal([], broken())
    assert kind == "invalid_input"
    assert "not one of the ledger's" in message


# Rule 2.
def test_a_row_id_already_used_is_a_conflict() -> None:
    first = tag()
    again = dataclasses.replace(tag(), row_id=first.row_id)
    assert refusal([first], again) == (
        "conflict",
        f"The row id {first.row_id} is already used.",
    )


# Rule 3.
def test_a_candidate_stored_twice_is_a_conflict() -> None:
    rows = started()
    kind, message = refusal(rows, candidate(SECOND, FIRST))
    assert kind == "conflict"
    assert "is stored" in message


# Rule 4.
def test_a_candidate_made_from_a_config_not_active_is_a_conflict() -> None:
    kind, message = refusal([override(FIRST, None)], candidate(SECOND, THIRD))
    assert kind == "conflict"
    assert "was made from config cccccccc, and config aaaaaaaa is active" in message


# Rule 5.
def test_a_candidate_from_outside_may_change_only_a_skill() -> None:
    row = candidate(SECOND, FIRST, "tool_description", "shell", from_outside=True)
    kind, message = refusal([override(FIRST, None)], row)
    assert kind == "invalid_input"
    assert "may change only a skill" in message
    let_through([override(FIRST, None), candidate(SECOND, FIRST, from_outside=True)])


# Rule 6.
@pytest.mark.parametrize(
    ("row", "writer"),
    [
        (override(FIRST, None, by="service"), "service"),
        (override(FIRST, None, approved_by=by_rule("made_up"), by="you"), "you"),
    ],
)
def test_a_writer_claims_only_its_own_kind_of_approval(
    row: RolloutRow, writer: str
) -> None:
    kind, message = refusal([], row)
    assert kind == "invalid_input"
    assert f"A row written by {writer} cannot be approved" in message


# Rule 7.
def test_an_override_must_replace_the_active_config() -> None:
    first = override(FIRST, None)
    kind, message = refusal([first], override(FIRST, FIRST))
    assert (kind, message) == ("invalid_input", "Config aaaaaaaa is active already.")
    kind, message = refusal([first], override(SECOND, None))
    assert kind == "invalid_input"
    assert "replaces no config, and config aaaaaaaa is active" in message
    let_through([first, override(SECOND, FIRST)])


def test_only_you_approve_an_override() -> None:
    row = override(FIRST, None, approved_by=by_rule("made_up"), by="service")
    assert refusal([], row) == ("invalid_input", "Only you approve an override.")


# Rule 8.
def test_a_move_of_no_stored_candidate_is_refused() -> None:
    rows = [override(FIRST, None)]
    kind, message = refusal(rows, gate_passed(SECOND, FIRST))
    assert (kind, message) == (
        "invalid_input",
        "No candidate bbbbbbbb is in the ledger.",
    )


def test_a_revert_names_no_candidate() -> None:
    rows = whole_rollout()
    row = reverted(FIRST, SECOND)
    named = dataclasses.replace(
        row, body=dataclasses.replace(row.body, candidate=SECOND)
    )
    assert refusal(rows, named) == ("invalid_input", "A revert names no candidate.")
    let_through([*rows, row])


# Rule 9.
def test_a_gate_pass_while_a_candidate_is_in_rollout_is_a_conflict() -> None:
    rows = [*in_share(), candidate(THIRD, FIRST)]
    kind, message = refusal(rows, gate_passed(THIRD, FIRST))
    assert (kind, message) == ("conflict", "Candidate bbbbbbbb is in rollout.")


# Rule 10.
def test_a_second_gate_pass_at_one_code_revision_is_a_conflict() -> None:
    rows = [*started(), gate_passed(SECOND, FIRST), withdrawn(SECOND, "code_changed")]
    kind, message = refusal(rows, gate_passed(SECOND, FIRST))
    assert kind == "conflict"
    assert "passed the gate at code 1111" in message
    let_through([*rows, gate_passed(SECOND, FIRST, OTHER_REVISION)])


# Rule 11.
@pytest.mark.parametrize(
    "fields",
    [
        {"held_out": gate_side("held_out", "inconclusive", (FIRST, SECOND))},
        {"held_out": gate_side("dev", "keep", (FIRST, SECOND))},
        {"dev": gate_side("dev", "reject", (FIRST, SECOND))},
        {
            "dev": dataclasses.replace(
                gate_side("dev", "keep", (FIRST, SECOND)), guard_down=2
            )
        },
        {
            "held_out": dataclasses.replace(
                gate_side("held_out", "keep", (FIRST, SECOND)), guard_down=2
            )
        },
    ],
)
def test_a_gate_pass_rests_on_a_held_out_keep_and_no_dev_reject(
    fields: dict[str, object],
) -> None:
    kind, _ = refusal(started(), with_gate(gate_passed(SECOND, FIRST), **fields))
    assert kind == "invalid_input"


def test_an_inconclusive_dev_decision_is_let_through() -> None:
    dev = gate_side("dev", "inconclusive", (FIRST, SECOND))
    let_through([*started(), with_gate(gate_passed(SECOND, FIRST), dev=dev)])


# Rule 12.
def test_a_keep_against_another_config_than_the_active_one_is_a_conflict() -> None:
    held_out = gate_side("held_out", "keep", (THIRD, SECOND))
    row = with_gate(gate_passed(SECOND, FIRST), held_out=held_out)
    kind, message = refusal(started(), row)
    assert kind == "conflict"
    assert "against config aaaaaaaa, the active config" in message


def test_a_keep_of_a_config_against_itself_is_a_conflict() -> None:
    # The candidate's own config became active by an override, so its row
    # still stands while a keep would measure it against itself.
    rows = [*started(), override(SECOND, FIRST)]
    kind, _ = refusal(rows, gate_passed(SECOND, SECOND))
    assert kind == "conflict"


# Rule 13.
def test_a_gate_pass_at_another_revision_than_its_decisions_is_a_conflict() -> None:
    row = dataclasses.replace(gate_passed(SECOND, FIRST), code_revision=OTHER_REVISION)
    kind, message = refusal(started(), row)
    assert kind == "conflict"
    assert "another code revision than 2222" in message


def test_a_gate_pass_with_a_dev_decision_at_another_revision_is_a_conflict() -> None:
    gate = gate_passed(SECOND, FIRST)
    dev = dataclasses.replace(gate_body(gate).dev, code_revision=OTHER_REVISION)
    kind, message = refusal(started(), with_gate(gate, dev=dev))
    assert kind == "conflict"
    assert "another code revision than 1111" in message


# Rule 14.
def test_a_step_of_a_candidate_not_in_rollout_is_a_conflict() -> None:
    rows = [*started(), candidate(THIRD, FIRST), gate_passed(SECOND, FIRST)]
    assert refusal(rows, shadow(THIRD)) == (
        "conflict",
        "Candidate cccccccc is not in rollout.",
    )


def test_a_candidate_that_waits_for_its_trial_is_withdrawn_beside_a_rollout() -> None:
    rows = [*started(), candidate(THIRD, FIRST), gate_passed(SECOND, FIRST)]
    let_through([*rows, withdrawn(THIRD, "you")])


def test_a_candidate_withdrawn_while_it_was_tried_passes_no_gate() -> None:
    rows = [*started(), candidate(THIRD, FIRST), withdrawn(THIRD, "you")]
    assert refusal(rows, gate_passed(THIRD, FIRST)) == (
        "conflict",
        "Candidate cccccccc was withdrawn before its trial ended.",
    )


def test_a_candidate_withdrawn_already_or_in_use_is_not_withdrawn() -> None:
    waiting = [*started(), candidate(THIRD, FIRST), withdrawn(THIRD, "you")]
    assert refusal(waiting, withdrawn(THIRD, "you"))[0] == "conflict"
    assert refusal(whole_rollout(), withdrawn(SECOND, "you"))[0] == "conflict"


# Rule 15.
def test_a_step_at_another_revision_than_the_gate_is_a_conflict() -> None:
    rows = [*started(), gate_passed(SECOND, FIRST)]
    kind, message = refusal(rows, shadow(SECOND, OTHER_REVISION))
    assert kind == "conflict"
    assert "passed the gate at code 1111" in message


def test_a_withdrawal_at_a_new_revision_is_let_through() -> None:
    rows = [*started(), gate_passed(SECOND, FIRST)]
    let_through(
        [
            *rows,
            dataclasses.replace(
                withdrawn(SECOND, "code_changed"), code_revision=OTHER_REVISION
            ),
        ]
    )


# Rule 16.
def test_a_stage_is_skipped_or_taken_on_a_report_not_within_limits() -> None:
    gate = [*started(), gate_passed(SECOND, FIRST)]
    kind, message = refusal(gate, share(SECOND, "row-none"))
    assert kind == "invalid_input"
    assert "is at gate_passed, and share needs" in message
    failed = report(SECOND, "shadow", "failed")
    kind, _ = refusal([*gate, shadow(SECOND), failed], share(SECOND, failed.row_id))
    assert kind == "invalid_input"
    kind, _ = refusal([*gate, shadow(SECOND)], shadow(SECOND))
    assert kind == "invalid_input"
    rows = in_share()
    kind, _ = refusal(rows, promoted(SECOND, rows[4].row_id))
    assert kind == "invalid_input"


# Rule 17.
def test_a_promotion_by_a_rule_is_refused() -> None:
    rows = whole_rollout()[:-1]
    row = promoted(SECOND, rows[-1].row_id, approved_by=by_rule("share_report"))
    assert refusal(rows, row) == (
        "invalid_input",
        "A promotion is approved by you or the wait.",
    )


# Rule 18.
def waiting(streak_needed: int = 0) -> list[RolloutRow]:
    rows = in_share()
    share_report = report(SECOND, "share", wait=True, streak_needed=streak_needed)
    return [*rows, share_report, notice(SECOND, share_report.row_id, LATER)]


def by_the_wait(rows: list[RolloutRow], at: str = LATER) -> MoveRow:
    share_report = rows[-2]
    return promoted(
        SECOND, share_report.row_id, Approval(kind="wait", rule=None), at=at
    )


def test_a_promotion_by_the_wait_is_let_through_once_the_wait_has_run() -> None:
    rows = waiting()
    let_through([*rows, by_the_wait(rows)])


@pytest.mark.parametrize(
    "rows",
    [
        # No notice row.
        waiting()[:-1],
        # The streak is short of what the report needed.
        waiting(streak_needed=1),
    ],
)
def test_a_promotion_by_a_wait_that_did_not_run_its_course_is_refused(
    rows: list[RolloutRow],
) -> None:
    share_report = next(r for r in reversed(rows) if r.kind == "report")
    row = promoted(
        SECOND, share_report.row_id, Approval(kind="wait", rule=None), at=LATER
    )
    kind, message = refusal(rows, row)
    assert kind == "invalid_input"
    assert "The wait has not run its course" in message


def test_a_promotion_before_the_wait_ends_is_refused() -> None:
    rows = waiting()
    kind, _ = refusal(rows, by_the_wait(rows, at="2026-11-30T10:00:00.000Z"))
    assert kind == "invalid_input"


def test_the_wait_never_promotes_a_candidate_from_outside() -> None:
    rows = waiting()
    stored = rows[1]
    assert isinstance(stored, CandidateRow)
    rows[1] = dataclasses.replace(
        stored, body=dataclasses.replace(stored.body, from_outside=True)
    )
    kind, _ = refusal(rows, by_the_wait(rows))
    assert kind == "invalid_input"


def test_the_wait_never_promotes_a_new_tool_description() -> None:
    rows = waiting()
    stored = rows[1]
    assert isinstance(stored, CandidateRow)
    rows[1] = dataclasses.replace(
        stored,
        body=dataclasses.replace(
            stored.body, surface="tool_description", target="shell"
        ),
    )
    kind, _ = refusal(rows, by_the_wait(rows))
    assert kind == "invalid_input"


# Rule 19.
def test_a_revert_from_a_config_not_active_or_to_one_never_active_is_refused() -> None:
    rows = whole_rollout()
    kind, message = refusal(rows, reverted(SECOND, FIRST))
    assert kind == "invalid_input"
    assert "The revert leaves aaaaaaaa, and config bbbbbbbb is active" in message
    kind, message = refusal(rows, reverted(THIRD, SECOND))
    assert kind == "invalid_input"
    assert "was never active before" in message


def test_a_revert_to_a_config_an_earlier_revert_left_is_let_through() -> None:
    let_through([*whole_rollout(), reverted(FIRST, SECOND), reverted(SECOND, FIRST)])


# Rule 20.
def test_a_report_of_no_rollout_stage_or_a_second_one_is_a_conflict() -> None:
    gate = [*started(), gate_passed(SECOND, FIRST)]
    kind, message = refusal(gate, report(SECOND, "shadow"))
    assert (kind, message) == (
        "conflict",
        "Candidate bbbbbbbb is not in rollout at shadow.",
    )
    in_shadow = [*gate, shadow(SECOND)]
    kind, message = refusal(in_shadow, report(THIRD, "shadow"))
    assert (kind, message) == (
        "conflict",
        "Candidate cccccccc is not in rollout at shadow.",
    )
    first = report(SECOND, "shadow")
    kind, message = refusal([*gate, shadow(SECOND), first], report(SECOND, "shadow"))
    assert kind == "conflict"
    assert f"has its shadow report, {first.row_id}" in message


# Rule 21.
def test_a_notice_of_no_waiting_report_or_a_second_one_is_a_conflict() -> None:
    rows = in_share()
    plain = report(SECOND, "share")
    kind, _ = refusal([*rows, plain], notice(SECOND, plain.row_id))
    assert kind == "conflict"
    rows = waiting()
    kind, _ = refusal(rows[:-1], notice(THIRD, rows[-2].row_id))
    assert kind == "conflict"
    kind, message = refusal(rows, notice(SECOND, rows[-2].row_id))
    assert kind == "conflict"
    assert "has its notice" in message


# The scenarios a review of the design ran.
def test_a_candidate_brought_back_does_not_move_on_its_old_reports() -> None:
    rows = in_share()
    old_shadow_report = rows[4]
    rows = [
        *rows,
        withdrawn(SECOND, "code_changed"),
        gate_passed(SECOND, FIRST, OTHER_REVISION),
        shadow(SECOND, OTHER_REVISION),
    ]
    kind, _ = refusal(rows, share(SECOND, old_shadow_report.row_id, OTHER_REVISION))
    assert kind == "invalid_input"


def test_a_promotion_typed_at_another_revision_is_a_conflict() -> None:
    rows = whole_rollout()[:-1]
    row = promoted(SECOND, rows[-1].row_id, revision=OTHER_REVISION)
    kind, _ = refusal(rows, row)
    assert kind == "conflict"


def test_no_move_stands_on_a_keep_against_a_config_an_override_replaced() -> None:
    rows = [*started(), gate_passed(SECOND, FIRST), override(THIRD, FIRST)]
    kind, _ = refusal(rows, shadow(SECOND))
    assert kind == "conflict"
    kind, _ = refusal(rows, gate_passed(SECOND, FIRST, OTHER_REVISION))
    assert kind == "conflict"


def test_the_promotion_written_by_the_wait_must_say_it() -> None:
    rows = waiting()
    body = by_the_wait(rows).body
    assert isinstance(body, PromotedMove)
    claimed = move(dataclasses.replace(body, approved_by=YOU), by="service", at=LATER)
    kind, _ = refusal(rows, claimed)
    assert kind == "invalid_input"
