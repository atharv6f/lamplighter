"""The shadow report's finding over its pairs."""

from lamplighter.core import (
    SHADOW_BUDGET,
    RolloutRule,
    RunEnd,
    ShadowPair,
    rollout_rule,
    shadow_verdict,
)
from lamplighter.core.run_view import RunReason
from tests.test_rollout_rule import plain


def rule() -> RolloutRule:
    found = rollout_rule(plain())
    assert isinstance(found, RolloutRule)
    return found


def end(
    reason: RunReason = "done", detail: str = "", micro: int = 100, denied: bool = False
) -> RunEnd:
    return RunEnd(reason=reason, detail=detail, micro_dollars=micro, denied=denied)


def pair(
    n: int, shadow: RunEnd | None = None, real: RunEnd | None = None, skipped: int = 0
) -> ShadowPair:
    return ShadowPair(
        shadow_session=f"shadow-{n}",
        real_session=f"session-{n}",
        shadow=shadow or end(),
        real=real or end(),
        skipped=skipped,
    )


def five(*changed: ShadowPair) -> tuple[ShadowPair, ...]:
    rest = [pair(n) for n in range(len(changed), 5)]
    return (*changed, *rest)


def test_five_quiet_rehearsals_are_within_limits() -> None:
    verdict = shadow_verdict(five(pair(0, skipped=2), pair(1, skipped=1)), rule())
    assert verdict.why is None
    assert verdict.numbers["shadow_skipped"] == 3
    pairs = verdict.numbers["pairs"]
    assert isinstance(pairs, list)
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


def test_a_failed_rehearsal_comes_first() -> None:
    pairs = five(
        pair(0, shadow=end("failed", "made-up")), pair(1, shadow=end(denied=True))
    )
    assert shadow_verdict(pairs, rule()).why == "failed"


def test_a_rehearsal_stopped_at_a_wall_is_denied() -> None:
    assert (
        shadow_verdict(five(pair(0, shadow=end(denied=True))), rule()).why == "denied"
    )


def test_a_limit_of_the_candidates_own_is_said() -> None:
    own = pair(0, shadow=end("limit", "max_steps"))
    assert shadow_verdict(five(own), rule()).why == "limit"


def test_the_shadow_budget_and_a_shared_limit_are_not_the_candidates() -> None:
    budget = pair(0, shadow=end("limit", SHADOW_BUDGET))
    shared = pair(1, shadow=end("limit", "max_steps"), real=end("limit", "max_steps"))
    assert shadow_verdict(five(budget, shared), rule()).why is None


def test_rehearsals_dearer_than_the_rule_allows_cost_too_much() -> None:
    # Five pairs at 100 real: 625 in all is the rule's 1,250 thousandths.
    at_most = five(pair(0, shadow=end(micro=225)))
    assert shadow_verdict(at_most, rule()).why is None
    over = five(pair(0, shadow=end(micro=226)))
    assert shadow_verdict(over, rule()).why == "cost"
