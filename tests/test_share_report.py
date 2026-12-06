"""When the share stops by itself, and what its report finds."""

from lamplighter.core import (
    Checked,
    RolloutRule,
    ShareRun,
    StageVerdict,
    Withdraw,
    promotes_by_wait,
    share_status,
    share_verdict,
)
from lamplighter.ports import CheckOutcome
from tests.test_shadow_report import rule

CHECK = "c" * 64


def one(
    n: int,
    mine: bool,
    outcome: CheckOutcome | None = "pass",
    job: str = "made-up-job",
    check: str = CHECK,
    micro: int = 100,
    denied: bool = False,
) -> ShareRun:
    return ShareRun(
        session_id=f"{'mine' if mine else 'live'}-{job}-{n}",
        job_id=job,
        on_candidate=mine,
        checked=None if outcome is None else Checked(check, outcome),
        micro_dollars=micro,
        denied=denied,
    )


def side(mine: bool, passes: int, runs: int, micro: int = 100) -> list[ShareRun]:
    return [
        one(n, mine, "pass" if n < passes else "fail", micro=micro) for n in range(runs)
    ]


def test_nothing_is_due_with_few_runs_settled() -> None:
    assert share_status(side(True, 19, 19) + side(False, 30, 30), rule()) is None


def test_a_candidates_run_stopped_at_a_wall_withdraws_it() -> None:
    settled = [one(0, True, denied=True)]
    assert share_status(settled, rule()) == Withdraw("denied")
    # A wall the live side met is not the candidate's.
    assert share_status([one(0, False, denied=True)], rule()) is None


def test_three_of_the_first_five_checked_not_passing_trips_the_wire() -> None:
    settled = [
        one(0, True, "fail"),
        one(1, True, None),  # unchecked, so not one of the five
        one(2, True, "unknown"),
        one(3, False, "fail"),  # the live side's
        one(4, True, "pass"),
    ]
    assert share_status(settled, rule()) is None
    assert share_status([*settled, one(5, True, "fail")], rule()) == Withdraw(
        "tripwire"
    )


def test_fails_after_the_first_five_trip_nothing() -> None:
    settled = side(True, 5, 5) + [one(n, True, "fail") for n in range(5, 10)]
    assert share_status(settled, rule()) is None


def test_the_report_is_due_at_the_candidates_twentieth_checked_run() -> None:
    settled = side(True, 20, 20) + side(False, 20, 20)
    verdict = share_status(settled, rule())
    assert verdict == share_verdict(settled, rule())
    assert isinstance(verdict, StageVerdict) and verdict.why is None
    assert verdict.numbers == {
        "p_worse_millionths": 1_000_000,
        "candidate_passes": 20,
        "candidate_checked": 20,
        "candidate_micro_dollars": 2000,
        "live_passes": 20,
        "live_checked": 20,
        "live_micro_dollars": 2000,
    }


def test_only_checks_on_both_sides_are_compared() -> None:
    settled = (
        side(True, 20, 20)
        + side(False, 20, 20)
        + [one(n, False, "fail", job="made-up-other") for n in range(30)]
        + [one(n, True, "fail", check="d" * 64) for n in range(30)]
    )
    verdict = share_verdict(settled, rule())
    assert (verdict.why, verdict.numbers["live_checked"]) == (None, 20)


def test_a_side_short_of_runs_is_too_few() -> None:
    assert share_verdict(side(True, 20, 20) + side(False, 19, 19), rule()).why == (
        "too_few_runs"
    )


def test_a_candidate_that_passes_less_is_worse() -> None:
    # 15 of 20 against 20 of 20 has a chance of 34 in 1,443: under 5%.
    verdict = share_verdict(side(True, 15, 20) + side(False, 20, 20), rule())
    assert verdict.why == "worse"
    assert verdict.numbers["p_worse_millionths"] == 23_563
    # One more pass and the chance is above the level.
    assert share_verdict(side(True, 16, 20) + side(False, 20, 20), rule()).why is None


def test_a_candidate_that_costs_more_than_the_rule_allows_is_too_dear() -> None:
    live = side(False, 20, 20, micro=100)
    assert share_verdict(side(True, 20, 20, micro=125) + live, rule()).why is None
    assert share_verdict(side(True, 20, 20, micro=126) + live, rule()).why == "cost"


def test_a_stage_out_of_days_has_too_few_runs() -> None:
    # The report is due only at the candidate's twentieth checked run, so
    # one made before it, when the days run out, has too few.
    verdict = share_verdict(side(True, 19, 19) + side(False, 30, 30), rule())
    assert verdict.why == "too_few_runs"
    assert verdict.numbers["candidate_checked"] == 19


def test_the_wait_promotes_only_after_ten_and_never_from_outside() -> None:
    every = rule()
    assert isinstance(every, RolloutRule)
    assert promotes_by_wait(every, 10, False, "skill")
    assert not promotes_by_wait(every, 9, False, "skill")
    assert not promotes_by_wait(every, 10, True, "skill")
    assert not promotes_by_wait(every, 10, False, "tool_description")


def test_a_wall_comes_before_the_tripwire() -> None:
    settled = [one(n, True, "fail") for n in range(3)] + [one(3, True, denied=True)]
    assert share_status(settled, rule()) == Withdraw("denied")


def test_too_few_runs_comes_before_worse() -> None:
    assert share_verdict(side(True, 0, 19) + side(False, 30, 30), rule()).why == (
        "too_few_runs"
    )


def test_worse_comes_before_the_cost() -> None:
    dear = side(True, 15, 20, micro=1000) + side(False, 20, 20)
    assert share_verdict(dear, rule()).why == "worse"


def test_the_cost_is_per_pass_on_sides_of_unequal_size() -> None:
    # Twenty of the candidate's against eighty live, as a share of a fifth
    # gives: 125 a pass against 100 is the rule's 1,250 thousandths.
    live = side(False, 80, 80, micro=100)
    assert share_verdict(side(True, 20, 20, micro=125) + live, rule()).why is None
    assert share_verdict(side(True, 20, 20, micro=126) + live, rule()).why == "cost"


def test_the_report_names_the_sessions_it_read() -> None:
    other = [one(n, False, job="made-up-other") for n in range(3)]
    verdict = share_verdict(side(True, 20, 20) + side(False, 20, 20) + other, rule())
    assert len(verdict.runs) == 40
    assert verdict.runs[0] == "mine-made-up-job-0"
    assert verdict.runs[-1] == "live-made-up-job-19"
    assert not any("made-up-other" in run for run in verdict.runs)


def test_a_dearer_candidate_that_passes_more_often_is_not_too_dear() -> None:
    # 150 an occurrence against 100 is over the rule's share, but 20 passes
    # against 12 make it 150 a pass against about 167.
    live = side(False, 12, 20, micro=100)
    assert share_verdict(side(True, 20, 20, micro=150) + live, rule()).why is None
    # With the live side passing every time too, it is too dear.
    every = side(False, 20, 20, micro=100)
    assert share_verdict(side(True, 20, 20, micro=150) + every, rule()).why == "cost"


def test_a_live_side_that_passes_nothing_lets_any_cost_through() -> None:
    # The live config's runs stop early and cheaply: no pass to beat.
    live = side(False, 0, 20, micro=25)
    assert share_verdict(side(True, 20, 20, micro=10_000) + live, rule()).why is None


def test_a_candidate_with_no_pass_beside_live_passes_is_too_dear() -> None:
    # One live pass in twenty keeps the exact test from finding it worse,
    # so the cost says what is wrong: nothing bought for its money.
    live = side(False, 1, 20, micro=100)
    assert share_verdict(side(True, 0, 20, micro=1) + live, rule()).why == "cost"
    assert share_verdict(side(True, 0, 20, micro=0) + live, rule()).why is None
