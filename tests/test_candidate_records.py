"""A candidate as the owner link gives it: its record, its evidence and its mark."""

import dataclasses
from typing import cast

from lamplighter.app.candidate_records import (
    all_moves,
    candidate_evidence,
    candidate_record,
    changed_texts,
    gate_decisions,
    with_wanted,
)
from lamplighter.bench import GateDecision as BenchDecision
from lamplighter.bench import SideSummary
from lamplighter.ports import (
    CandidateRow,
    DecisionRow,
    LedgerRow,
    Proposer,
    RolloutRow,
    rollout_state,
    to_plain,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import (
    Candidate,
    GateDecision,
    Move,
    WhoApproved,
)
from tests.ledger_kit import decision, plan
from tests.rollout_kit import (
    AT,
    FIRST,
    SECOND,
    THIRD,
    candidate,
    gate_passed,
    in_share,
    notice,
    override,
    report,
    reverted,
    tag,
    whole_rollout,
    withdrawn,
)

SIDE = SideSummary(
    passes=3,
    fails=1,
    infra=0,
    planned=4,
    mean_pass_bp=7500,
    tasks_all_passed=1,
    tasks_any_passed=2,
    micro_dollars_per_valid_trial=None,
)


def decided(experiment: str, candidate: str, up: int | None) -> DecisionRow:
    """Give a decision row of the gate on `candidate`, with `up` tasks better."""
    made = BenchDecision(
        outcome="keep" if up else "inconclusive",
        why="better" if up else "infra_over_limit",
        rule_hash="e" * 64,
        tasks=4,
        tasks_up=up,
        tasks_down=None if up is None else 0,
        tasks_same=None if up is None else 4 - up,
        difference_bp=None,
        interval_low_bp=None,
        interval_high_bp=None,
        p_better_ppm=None,
        p_worse_ppm=None,
        baseline=SIDE,
        candidate=SIDE,
        guards=(),
        changed=(),
    )
    row = decision(experiment)
    body = dataclasses.replace(row.body, decision=cast(JsonObject, to_plain(made)))
    return dataclasses.replace(row, body=body, config_ids=(FIRST, candidate))


def found(rows: list[RolloutRow], config: str = SECOND) -> CandidateRow:
    return next(
        row
        for row in rows
        if isinstance(row, CandidateRow) and row.body.candidate == config
    )


def record_of(
    rows: list[RolloutRow], ledger: list[LedgerRow] | None = None
) -> Candidate:
    evidence = candidate_evidence(rows, ledger or [], SECOND)
    return candidate_record(rows, rollout_state(rows), found(rows), evidence)


def test_a_candidate_in_share_has_its_share_and_its_stage() -> None:
    rows = in_share()
    record = record_of(rows)
    assert (record.id, record.parent) == (SECOND, FIRST)
    assert (record.surface, record.target) == ("skill", "read-first")
    assert (record.stage, record.stage_since) == ("share", AT)
    assert record.share_permille == 200 and record.promote_after is None
    assert (record.proposed_by, record.proposer_cost) == ("model", 9000)
    assert (record.reason.text, record.reason.source) == ("Made-up reason.", "model")
    assert record.can_wait and not record.read_outside and not record.not_measured


def test_only_one_with_no_type_yet_is_to_be_put_in_use_without_a_trial() -> None:
    made = candidate(SECOND, FIRST)
    body = dataclasses.replace(made.body, failure_type=None, unmeasured=True, cases=())
    rows: list[RolloutRow] = [
        override(FIRST, None),
        dataclasses.replace(made, body=body),
    ]
    assert record_of(rows).not_measured
    assert not record_of([*rows, tag(None, of=SECOND)]).not_measured


def test_a_running_wait_gives_when_it_puts_the_candidate_in_use() -> None:
    rows = in_share()
    share_report = report(SECOND, "share", wait=True)
    after = "2026-12-03T10:00:00.000Z"
    rows += [share_report, notice(SECOND, share_report.row_id, after)]
    assert record_of(rows).promote_after == after


def test_one_the_wait_never_acts_on_says_so() -> None:
    outside: list[RolloutRow] = [
        override(FIRST, None),
        candidate(SECOND, FIRST, from_outside=True),
    ]
    assert not record_of(outside).can_wait
    described: list[RolloutRow] = [
        override(FIRST, None),
        candidate(SECOND, FIRST, surface="tool_description", target="read_file"),
    ]
    assert not record_of(described).can_wait


def test_your_own_change_has_your_words_and_no_cost() -> None:
    rows: list[RolloutRow] = [override(FIRST, None), candidate(SECOND, FIRST)]
    mine = found(rows)
    yours = Proposer(
        kind="you", model=None, input_tokens=0, output_tokens=0, micro_dollars=0
    )
    body = dataclasses.replace(mine.body, proposer=yours)
    rows[1] = dataclasses.replace(mine, body=body)
    record = record_of(rows)
    assert (record.proposed_by, record.proposer_cost) == ("you", None)
    assert record.reason.source == "you"


def test_the_gate_s_decisions_are_the_candidate_s_own_with_their_set() -> None:
    ledger: list[LedgerRow] = [
        plan("loop-dev", "dev"),
        plan("loop-held-out", "held_out"),
        decided("loop-dev", SECOND, 3),
        decided("loop-held-out", SECOND, None),
        decided("other", THIRD, 2),
    ]
    assert gate_decisions(ledger, SECOND) == (
        GateDecision(
            experiment="loop-dev",
            set="dev",
            outcome="keep",
            why="better",
            up=3,
            down=0,
            same=1,
        ),
        GateDecision(
            experiment="loop-held-out",
            set="held_out",
            outcome="inconclusive",
            why="infra_over_limit",
            up=0,
            down=0,
            same=0,
        ),
    )


def test_the_reports_and_moves_are_its_own_oldest_first() -> None:
    # Then another candidate's whole rollout, none of which is its own.
    rows = [*whole_rollout(), *whole_rollout(THIRD, SECOND)[1:]]
    evidence = candidate_evidence(rows, [], SECOND)
    assert [each.stage for each in evidence.reports] == ["shadow", "share"]
    assert [each.stage for each in evidence.moves] == [
        "gate_passed",
        "shadow",
        "share",
        "promoted",
    ]
    assert evidence.moves[-1] == Move(
        at=AT,
        stage="promoted",
        candidate=SECOND,
        approved=WhoApproved(by="you", rule=None),
    )


def test_a_withdrawal_says_why_and_an_override_that_ends_it_is_yours() -> None:
    by_rule = candidate_evidence([*in_share(), withdrawn(SECOND, "worse")], [], SECOND)
    assert by_rule.moves[-1].why == "worse"
    ended = candidate_evidence([*in_share(), override(THIRD, FIRST)], [], SECOND)
    assert (ended.moves[-1].stage, ended.moves[-1].why) == ("withdrawn", "you")


def test_the_wanted_counts_go_on_the_reports_in_order() -> None:
    evidence = candidate_evidence(whole_rollout(), [], SECOND)
    counted = with_wanted(evidence, [2, 0])
    assert [each.wanted for each in counted.reports] == [2, 0]


def test_the_mark_moves_with_any_row_about_it_and_not_with_the_counts() -> None:
    rows = in_share()
    first = record_of(rows).candidate_rev
    assert record_of(rows).candidate_rev == first
    assert record_of([*rows, report(SECOND, "share")]).candidate_rev != first
    ledger: list[LedgerRow] = [decided("loop-dev", SECOND, 3)]
    assert record_of(rows, ledger).candidate_rev != first
    evidence = candidate_evidence(rows, [], SECOND)
    counted = with_wanted(evidence, [5])
    state = rollout_state(rows)
    plain = candidate_record(rows, state, found(rows), evidence)
    assert candidate_record(rows, state, found(rows), counted) == plain


def test_one_changed_file_is_its_text_and_a_new_one_replaces_nothing() -> None:
    before = {"AGENTS.md": "Be brief.\n", "skills/read-first/SKILL.md": "Read.\n"}
    after = {**before, "skills/read-first/SKILL.md": "Read it all.\n"}
    old, new = changed_texts(before, after, "model")
    assert old is not None and (old.text, old.source) == ("Read.\n", "you")
    assert (new.text, new.source) == ("Read it all.\n", "model")
    added = {**before, "skills/new/SKILL.md": "New.\n"}
    old, new = changed_texts(before, added, "you")
    assert old is None and new.text == "New.\n"


def test_several_changed_files_are_each_named() -> None:
    before = {"skills/a/SKILL.md": "One.\n"}
    after = {"skills/a/SKILL.md": "Two.\n", "skills/a/notes.md": "Notes.\n"}
    _, new = changed_texts(before, after, "model")
    assert new.text == ("--- skills/a/SKILL.md\nTwo.\n--- skills/a/notes.md\nNotes.\n")


def test_every_move_is_given_newest_first_with_the_config_s_own() -> None:
    you = WhoApproved(by="you", rule=None)
    rows: list[RolloutRow] = [
        override(FIRST, None),
        candidate(SECOND, FIRST),
        gate_passed(SECOND, FIRST),
        # Going back to your own config ends the rollout, and moves the
        # config in use with no candidate of its own.
        override(THIRD, FIRST),
        reverted(FIRST, THIRD),
    ]
    moves = all_moves(rows)
    assert [(m.stage, m.candidate, m.to) for m in moves] == [
        ("reverted", None, FIRST),
        ("promoted", None, THIRD),
        ("withdrawn", SECOND, None),
        ("gate_passed", SECOND, None),
        ("promoted", None, FIRST),
    ]
    assert moves[-1] == Move(at=AT, stage="promoted", approved=you, to=FIRST)


def test_a_going_back_that_leaves_a_candidate_is_its_move_alone() -> None:
    rows: list[RolloutRow] = [
        override(FIRST, None),
        candidate(SECOND, FIRST),
        override(SECOND, FIRST, candidate=SECOND),
        reverted(FIRST, SECOND),
    ]
    assert [(m.stage, m.candidate, m.to) for m in all_moves(rows)] == [
        ("reverted", SECOND, FIRST),
        ("promoted", SECOND, None),
        ("promoted", None, FIRST),
    ]
