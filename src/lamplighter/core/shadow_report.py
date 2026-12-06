"""The shadow report: did the rehearsals fail, hit a wall, or cost too much."""

from collections.abc import Sequence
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
class _Pair:
    # A counted rehearsal whose shadow and real sessions have both ended.

    shadow_session: str
    real_session: str
    shadow: RunEnd
    real: RunEnd
    skipped: int


@dataclass(frozen=True, slots=True)
class Rehearsal:
    """A shadow session and the real session of its occurrence, as they stand.

    `shadow` and `real` are how each session's last run ended, None while
    it is open. `replied` says the shadow run got at least one model
    reply. `skipped` counts its actions recorded and not done.
    """

    shadow_session: str
    real_session: str
    shadow: RunEnd | None
    real: RunEnd | None
    replied: bool
    skipped: int


def shadow_room(rehearsals: Sequence[Rehearsal], rule: RolloutRule) -> int:
    """Say how many more shadow sessions may be put.

    The counted rehearsals and the open ones are kept within the rule's
    count, so a busy day puts no more than the report needs.
    """
    taken = sum(1 for one in rehearsals if one.replied or one.shadow is None)
    return max(0, rule.shadow_runs - taken)


def shadow_report(
    rehearsals: Sequence[Rehearsal], rule: RolloutRule
) -> StageVerdict | None:
    """Give the shadow report once it is due, or None while it is not.

    A rehearsal counts once it got a model reply; one that ended before
    any, as the shadow budget ends one, counts for nothing and its pair
    is dropped, so a busy day cannot pass the stage with no rehearsal.
    The report is due when the rule's count of counted rehearsals, the
    first ones, have ended with their real runs. Within limits when no
    shadow run failed, none was stopped at a wall, none hit a limit but
    the shadow budget unless its real run hit one too, and the shadow
    runs cost at most the rule's share of the real ones, over the pairs
    whose real run ended done. `why` is the first of those that does not
    hold.
    """
    first = _ended(rehearsals)[: rule.shadow_runs]
    if len(first) < rule.shadow_runs:
        return None
    return _verdict(first, _why(first, rule))


def shadow_ran_out(rehearsals: Sequence[Rehearsal]) -> StageVerdict:
    """Give the report of a shadow that ran out of days: too few runs."""
    return _verdict(_ended(rehearsals), "too_few_runs")


def _ended(rehearsals: Sequence[Rehearsal]) -> list[_Pair]:
    # The counted rehearsals that ended with their real runs, in order,
    # until the first that has not.
    pairs: list[_Pair] = []
    for one in rehearsals:
        if not one.replied:
            continue
        if one.shadow is None or one.real is None:
            break
        pairs.append(
            _Pair(
                one.shadow_session, one.real_session, one.shadow, one.real, one.skipped
            )
        )
    return pairs


def _verdict(pairs: Sequence[_Pair], why: ReportWhy | None) -> StageVerdict:
    numbers: JsonObject = {
        "pairs": [_pair_numbers(pair) for pair in pairs],
        "shadow_skipped": sum(pair.skipped for pair in pairs),
    }
    runs = tuple(
        session
        for pair in pairs
        for session in (pair.shadow_session, pair.real_session)
    )
    return StageVerdict(why=why, runs=runs, numbers=numbers)


def _why(pairs: Sequence[_Pair], rule: RolloutRule) -> ReportWhy | None:
    if any(pair.shadow.reason == "failed" for pair in pairs):
        return "failed"
    if any(pair.shadow.denied for pair in pairs):
        return "denied"
    if any(_own_limit(pair) for pair in pairs):
        return "limit"
    # A real run that failed or hit a limit stopped early and cheaply, so
    # it says nothing of what doing the job costs. With no real run done,
    # nothing is compared.
    finished = [pair for pair in pairs if pair.real.reason == "done"]
    shadow_cost = sum(pair.shadow.micro_dollars for pair in finished)
    real_cost = sum(pair.real.micro_dollars for pair in finished)
    if shadow_cost * 1000 > rule.shadow_cost_permille * real_cost:
        return "cost"
    return None


def _own_limit(pair: _Pair) -> bool:
    # A limit the real run hit too is the job's, not the candidate's.
    return (
        pair.shadow.reason == "limit"
        and pair.shadow.detail != SHADOW_BUDGET
        and pair.real.reason != "limit"
    )


def _pair_numbers(pair: _Pair) -> JsonObject:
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
