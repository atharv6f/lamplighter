"""The shadow's rehearsals: how many may be put, when the report is due, its finding."""

import dataclasses

from lamplighter.core import (
    SHADOW_BUDGET,
    Rehearsal,
    RolloutRule,
    RunEnd,
    rollout_rule,
    shadow_ran_out,
    shadow_report,
    shadow_room,
)
from lamplighter.core.run_view import RunReason
from lamplighter.core.stage_verdict import StageVerdict
from tests.test_rollout_rule import plain


def rule() -> RolloutRule:
    found = rollout_rule(plain())
    assert isinstance(found, RolloutRule)
    return found


def end(
    reason: RunReason = "done", detail: str = "", micro: int = 100, denied: bool = False
) -> RunEnd:
    return RunEnd(reason=reason, detail=detail, micro_dollars=micro, denied=denied)


def rehearsal(
    n: int,
    shadow: RunEnd | None = None,
    real: RunEnd | None = None,
    skipped: int = 0,
    replied: bool = True,
) -> Rehearsal:
    return Rehearsal(
        shadow_session=f"shadow-{n}",
        real_session=f"session-{n}",
        shadow=shadow or end(),
        real=real or end(),
        replied=replied,
        skipped=skipped,
    )


def open_one(n: int, replied: bool = False) -> Rehearsal:
    return dataclasses.replace(rehearsal(n), shadow=None, replied=replied)


def five(*changed: Rehearsal) -> list[Rehearsal]:
    return [*changed, *(rehearsal(n) for n in range(len(changed), 5))]


def due(rehearsals: list[Rehearsal]) -> StageVerdict:
    verdict = shadow_report(rehearsals, rule())
    assert verdict is not None
    return verdict


def test_five_quiet_rehearsals_are_within_limits() -> None:
    verdict = due(five(rehearsal(0, skipped=2), rehearsal(1, skipped=1)))
    assert verdict.why is None
    assert verdict.runs[:4] == ("shadow-0", "session-0", "shadow-1", "session-1")
    assert len(verdict.runs) == 10
    assert verdict.numbers["shadow_skipped"] == 3
    pairs = verdict.numbers["pairs"]
    assert isinstance(pairs, list) and len(pairs) == 5
    assert pairs[0] == {
        "shadow_session": "shadow-0",
        "real_session": "session-0",
        "shadow_end": "done",
        "shadow_detail": "",
        "shadow_micro_dollars": 100,
        "real_end": "done",
        "real_detail": "",
        "real_micro_dollars": 100,
    }


def test_the_report_waits_for_five_counted_and_their_real_runs() -> None:
    assert shadow_report(five()[:4], rule()) is None
    # Ended with its real run still open.
    late = dataclasses.replace(rehearsal(4), real=None)
    assert shadow_report([*five()[:4], late], rule()) is None
    # A counted one still open holds back those after it too.
    assert shadow_report([open_one(9, replied=True), *five()], rule()) is None


def test_a_rehearsal_with_no_reply_counts_for_nothing() -> None:
    # Five stopped by the half cap before any reply, and the report waits.
    budget = end("limit", SHADOW_BUDGET)
    unreplied = [rehearsal(n, shadow=budget, replied=False) for n in range(10, 15)]
    assert shadow_report(unreplied, rule()) is None
    verdict = due([*unreplied, *five()])
    assert "shadow-10" not in verdict.runs


def test_the_report_reads_only_the_first_five_counted() -> None:
    sixth = rehearsal(5, shadow=end("failed", "made-up"))
    assert due([*five(), sixth]).why is None


def test_room_keeps_counted_and_open_within_five() -> None:
    assert shadow_room([], rule()) == 5
    taken = [rehearsal(0), open_one(1), rehearsal(2, replied=False)]
    # The one ended with no reply leaves its place for another.
    assert shadow_room(taken, rule()) == 3
    assert shadow_room(five(open_one(0), open_one(1)), rule()) == 0
    assert shadow_room([*five(), rehearsal(5)], rule()) == 0


def test_a_failed_rehearsal_comes_before_a_wall() -> None:
    walled = rehearsal(1, shadow=end(denied=True))
    assert due(five(rehearsal(0, shadow=end("failed", "made-up")), walled)).why == (
        "failed"
    )


def test_a_wall_comes_before_a_limit() -> None:
    walled = rehearsal(0, shadow=end(denied=True))
    limited = rehearsal(1, shadow=end("limit", "max_steps"))
    assert due(five(walled, limited)).why == "denied"


def test_a_limit_comes_before_the_cost() -> None:
    limited = rehearsal(0, shadow=end("limit", "max_steps", micro=10_000))
    assert due(five(limited)).why == "limit"


def test_the_shadow_budget_and_a_shared_limit_are_not_the_candidates() -> None:
    budget = rehearsal(0, shadow=end("limit", SHADOW_BUDGET))
    shared = rehearsal(
        1, shadow=end("limit", "max_steps"), real=end("limit", "max_steps")
    )
    assert due(five(budget, shared)).why is None


def test_rehearsals_dearer_than_the_rule_allows_cost_too_much() -> None:
    # Five pairs at 100 real: 625 in all is the rule's 1,250 thousandths.
    assert due(five(rehearsal(0, shadow=end(micro=225)))).why is None
    assert due(five(rehearsal(0, shadow=end(micro=226)))).why == "cost"


def test_the_cost_is_read_only_beside_real_runs_that_finished() -> None:
    # The one real run that finished cost 100 and its rehearsal 126, over
    # the rule's share. Beside the four that stopped at a limit, all five
    # would come to 526 against 500, which is not.
    stopped = end("limit", "max_steps")
    rest = [rehearsal(n, real=stopped) for n in range(1, 5)]
    dear = rehearsal(0, shadow=end(micro=126))
    assert due([dear, *rest]).why == "cost"
    assert due([rehearsal(0, shadow=end(micro=125)), *rest]).why is None


def test_with_no_real_run_finished_no_cost_is_compared() -> None:
    # A live config whose runs stop at once is cheap because it did less.
    stopped = end("limit", "max_steps", micro=25)
    pairs = [rehearsal(n, shadow=end(micro=1_000), real=stopped) for n in range(5)]
    assert due(pairs).why is None


def test_a_shadow_out_of_days_has_too_few_runs() -> None:
    verdict = shadow_ran_out([rehearsal(0), open_one(1, replied=True), rehearsal(2)])
    assert verdict.why == "too_few_runs"
    # It reads the counted ones ended in order, up to the first still open.
    assert verdict.runs == ("shadow-0", "session-0")
