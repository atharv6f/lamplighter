"""The shadow report: did the rehearsals fail, hit a wall, or cost too much."""

from dataclasses import dataclass

from lamplighter.core.rollout_rule import RolloutRule
from lamplighter.core.run_view import RunReason
from lamplighter.core.stage_verdict import StageVerdict
from lamplighter.ports import JsonObject, ReportWhy

# The detail of a shadow run ended because the day's spend reached half of
# the cap. Such an end is the budget's, not the candidate's.
SHADOW_BUDGET = "shadow_budget"


@dataclass(frozen=True, slots=True)
class RunEnd:
    """How a session's last run ended and what it cost.

    `denied` says a policy step stopped one of its actions at a wall: a
    `protected_path` or `private_outward` decision.
    """

    reason: RunReason
    detail: str
    micro_dollars: int
    denied: bool


@dataclass(frozen=True, slots=True)
class ShadowPair:
    """A counted shadow session and the real session of the same occurrence.

    `skipped` counts the shadow run's actions that were recorded and not
    done.
    """

    shadow_session: str
    real_session: str
    shadow: RunEnd
    real: RunEnd
    skipped: int


def shadow_verdict(pairs: tuple[ShadowPair, ...], rule: RolloutRule) -> StageVerdict:
    """Give the shadow report's finding over its pairs, by their last runs.

    Within limits when no shadow run failed, none was stopped at a wall,
    none hit a limit but the shadow budget unless its real run hit one
    too, and the shadow runs cost at most the rule's share of the real
    ones. `why` is the first of those that does not hold.
    """
    numbers: JsonObject = {
        "pairs": [_pair_numbers(pair) for pair in pairs],
        "shadow_skipped": sum(pair.skipped for pair in pairs),
    }
    return StageVerdict(why=_why(pairs, rule), numbers=numbers)


def _why(pairs: tuple[ShadowPair, ...], rule: RolloutRule) -> ReportWhy | None:
    if any(pair.shadow.reason == "failed" for pair in pairs):
        return "failed"
    if any(pair.shadow.denied for pair in pairs):
        return "denied"
    if any(_own_limit(pair) for pair in pairs):
        return "limit"
    shadow_cost = sum(pair.shadow.micro_dollars for pair in pairs)
    real_cost = sum(pair.real.micro_dollars for pair in pairs)
    if shadow_cost * 1000 > rule.shadow_cost_permille * real_cost:
        return "cost"
    return None


def _own_limit(pair: ShadowPair) -> bool:
    # A limit the real run hit too is the job's, not the candidate's.
    return (
        pair.shadow.reason == "limit"
        and pair.shadow.detail != SHADOW_BUDGET
        and pair.real.reason != "limit"
    )


def _pair_numbers(pair: ShadowPair) -> JsonObject:
    return {
        "shadow_session": pair.shadow_session,
        "real_session": pair.real_session,
        "shadow_end": pair.shadow.reason,
        "shadow_detail": pair.shadow.detail,
        "shadow_micro_dollars": pair.shadow.micro_dollars,
        "real_end": pair.real.reason,
        "real_detail": pair.real.detail,
        "real_micro_dollars": pair.real.micro_dollars,
    }
