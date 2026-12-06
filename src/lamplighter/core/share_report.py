"""The share's judgement: when the candidate stops by itself, and its report."""

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from lamplighter.core.exact_test import fisher_p_worse, millionths_up
from lamplighter.core.rollout_rule import RolloutRule
from lamplighter.core.stage_verdict import StageVerdict
from lamplighter.ports import CheckOutcome, JsonObject, ReportWhy, Surface


@dataclass(frozen=True, slots=True)
class Checked:
    """The verdict of an occurrence's last attempt, and the hash of the check."""

    check_hash: str
    outcome: CheckOutcome


@dataclass(frozen=True, slots=True)
class ShareRun:
    """One job occurrence settled since the share move.

    `session_id` is its session's. `on_candidate` says its session's
    first run took the candidate.
    `checked` is its last attempt's verdict, None when it was not
    checked. `micro_dollars` is the cost of every run of its chain.
    `denied` says a policy step stopped an action of it at a wall.
    """

    session_id: str
    job_id: str
    on_candidate: bool
    checked: Checked | None
    micro_dollars: int
    denied: bool


@dataclass(frozen=True, slots=True)
class Withdraw:
    """The share stops by itself: a run met a wall, or the tripwire."""

    why: Literal["denied", "tripwire"]


def share_status(
    settled: Sequence[ShareRun], rule: RolloutRule
) -> Withdraw | StageVerdict | None:
    """Say what the share comes to, after the occurrences settled so far.

    `settled` is in the order of settling. In this order: a candidate's
    occurrence stopped at a wall withdraws it; so do too many fails among
    its first checked occurrences; and with enough of them checked, the
    share report is due. Otherwise nothing yet. It is asked only while
    the rollout has no share report, which is written once.
    """
    mine = [one for one in settled if one.on_candidate]
    if any(one.denied for one in mine):
        return Withdraw("denied")
    checked = [one.checked for one in mine if one.checked is not None]
    first = checked[: rule.share_tripwire_runs]
    if sum(one.outcome != "pass" for one in first) >= rule.share_tripwire_fails:
        return Withdraw("tripwire")
    if len(checked) >= rule.share_checked_runs:
        return share_verdict(settled, rule)
    return None


def share_verdict(settled: Sequence[ShareRun], rule: RolloutRule) -> StageVerdict:
    """Give the share report's finding over the checked occurrences of both sides.

    Only occurrences whose job and check appear on both sides are read,
    so the two sides answer the same checks. Within limits when each side
    has enough of them, the exact test does not find the candidate worse
    at the rule's level, and its cost for each passed occurrence is at
    most the rule's share of the active side's. An active side with no
    pass lets any cost through, and a candidate with no pass beside one
    that has some is too dear unless it cost nothing. `why` is the first
    that fails.

    It is also the report of a share that ran out of days: with fewer than
    the rule's checked runs on the candidate's side, it says too few runs.
    """
    candidate, live = _matched(settled)
    passes = sum(one.checked.outcome == "pass" for one in candidate)
    live_passes = sum(one.checked.outcome == "pass" for one in live)
    chance = fisher_p_worse(passes, len(candidate), live_passes, len(live))
    cost = sum(one.micro_dollars for one in candidate)
    live_cost = sum(one.micro_dollars for one in live)
    numbers: JsonObject = {
        "p_worse_millionths": millionths_up(chance),
        "candidate_passes": passes,
        "candidate_checked": len(candidate),
        "candidate_micro_dollars": cost,
        "live_passes": live_passes,
        "live_checked": len(live),
        "live_micro_dollars": live_cost,
    }
    sides = (
        _Side(len(candidate), passes, cost),
        _Side(len(live), live_passes, live_cost),
    )
    runs = tuple(one.session_id for one in (*candidate, *live))
    return StageVerdict(why=_why(chance, sides, rule), runs=runs, numbers=numbers)


def promotes_by_wait(
    rule: RolloutRule, streak: int, from_outside: bool, surface: Surface
) -> bool:
    """Say whether a share report within limits lets the wait promote the candidate.

    Only once `streak`, the promotions in a row since the last override,
    withdrawal or revert, is at least the rule's, and never for a
    candidate from outside text or a change to a tool's description.
    """
    return (
        streak >= rule.promotions_before_wait
        and not from_outside
        and surface != "tool_description"
    )


@dataclass(frozen=True, slots=True)
class _CheckedRun:
    # A checked occurrence, with what its check answers: its job's check.
    session_id: str
    job_id: str
    on_candidate: bool
    checked: Checked
    micro_dollars: int

    @property
    def answers(self) -> tuple[str, str]:
        return (self.job_id, self.checked.check_hash)


def _matched(
    settled: Sequence[ShareRun],
) -> tuple[list[_CheckedRun], list[_CheckedRun]]:
    checked = [
        _CheckedRun(
            one.session_id,
            one.job_id,
            one.on_candidate,
            one.checked,
            one.micro_dollars,
        )
        for one in settled
        if one.checked is not None
    ]
    sides = [
        {one.answers for one in checked if one.on_candidate == mine}
        for mine in (True, False)
    ]
    both = sides[0] & sides[1]
    kept = [one for one in checked if one.answers in both]
    return (
        [one for one in kept if one.on_candidate],
        [one for one in kept if not one.on_candidate],
    )


@dataclass(frozen=True, slots=True)
class _Side:
    # One side's checked occurrences, their passes and their cost.
    runs: int
    passes: int
    micro_dollars: int


def _why(
    chance: Fraction, sides: tuple[_Side, _Side], rule: RolloutRule
) -> ReportWhy | None:
    mine, live = sides
    if min(mine.runs, live.runs) < rule.share_checked_runs:
        return "too_few_runs"
    if chance * 1000 <= rule.share_alpha_permille:
        return "worse"
    # Per pass, because per occurrence a live config whose runs stop early
    # looks cheap, and a fix that makes them finish would be withdrawn for
    # its cost. Compared without dividing: cost / passes over the rule's
    # thousandths of live cost / live passes. A live side with no pass
    # lets any cost through.
    if (
        mine.micro_dollars * live.passes * 1000
        > rule.share_cost_per_pass_permille * live.micro_dollars * mine.passes
    ):
        return "cost"
    return None
