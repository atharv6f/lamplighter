"""The gate's printed lines show the cost guard's figures and read an older rule's."""

import dataclasses
from typing import cast

from lamplighter.app.bench_lines import decision_lines, ledger_line, noise_floor_line
from lamplighter.bench import GateDecision, GuardResult, SideSummary
from lamplighter.ports import DecisionRow, JsonObject, from_stored, to_plain
from tests.ledger_kit import decision

SIDE = SideSummary(
    passes=2,
    fails=1,
    infra=0,
    planned=3,
    mean_pass_bp=6_667,
    tasks_all_passed=0,
    tasks_any_passed=1,
    micro_dollars_per_valid_trial=1_000,
)
KEPT = GateDecision(
    outcome="keep",
    why="better",
    rule_hash="e" * 64,
    tasks=1,
    tasks_up=1,
    tasks_down=0,
    tasks_same=0,
    difference_bp=3_333,
    interval_low_bp=None,
    interval_high_bp=None,
    p_better_ppm=10_000,
    p_worse_ppm=990_000,
    baseline=dataclasses.replace(SIDE, passes=0, fails=3),
    candidate=SIDE,
    guards=(GuardResult("cost_per_pass", True, None, 1_500),),
    changed=(),
)


def _guard_line(decided: GateDecision) -> str:
    return next(line for line in decision_lines(decided) if "Guard" in line)


def test_the_guard_line_gives_each_side_s_cost_for_a_pass() -> None:
    assert _guard_line(KEPT) == (
        "Guard cost_per_pass: passed; micro-dollars a pass: candidate 1500,"
        " baseline none."
    )


def test_a_pass_that_cost_nothing_reads_as_zero_and_not_as_none() -> None:
    free = dataclasses.replace(KEPT, guards=(GuardResult("cost_per_pass", True, 0, 0),))
    assert _guard_line(free).endswith("candidate 0, baseline 0.")


def _a_a(decided: JsonObject) -> DecisionRow:
    row = decision("made-up-aa")
    body = dataclasses.replace(row.body, decision=decided, same_config=True)
    return dataclasses.replace(row, body=body)


def test_a_decision_of_the_older_cost_rule_still_reads_and_prints() -> None:
    # A row written before the guard counted a pass: its guard holds the cost
    # for each valid trial under other names.
    older = cast(
        JsonObject,
        {
            **cast(JsonObject, to_plain(KEPT)),
            "guards": [
                {
                    "name": "cost_per_valid_trial",
                    "passed": False,
                    "baseline_micro_dollars_per_valid_trial": 1_000,
                    "candidate_micro_dollars_per_valid_trial": 5_000,
                }
            ],
        },
    )
    row = _a_a(older)
    assert ledger_line(row).endswith("keep, because better")
    assert noise_floor_line([row]).startswith(
        "Noise floor, from the A/A experiment made-up-aa: a difference of 33.33"
    )
    read = from_stored(GateDecision, row.body.decision)
    assert _guard_line(read) == "Guard cost_per_valid_trial: failed."
