"""The service's notices of the rollout's moves, sent to Telegram."""

from fractions import Fraction

from lamplighter.core import RolloutRule
from lamplighter.ports import ReportWhy

# How many hex characters of a config id a notice shows.
SHOWN = 8


def shadow_notice(candidate: str) -> str:
    """Tell you a candidate passed the gate and rehearses beside your jobs."""
    return (
        f"Candidate {candidate[:SHOWN]} passed the gate. It is rehearsing beside"
        " your next jobs and doing nothing."
    )


def share_notice(candidate: str, share_permille: int) -> str:
    """Tell you a candidate now runs its share of your jobs."""
    share = Fraction(share_permille, 1000)
    return (
        f"Candidate {candidate[:SHOWN]} now runs {share.numerator} in"
        f" {share.denominator} of your jobs."
    )


def code_changed_notice(candidate: str) -> str:
    """Tell you a candidate was taken off your jobs because the code changed."""
    shown = candidate[:SHOWN]
    return (
        f"Candidate {shown} was taken off your jobs: the code changed since its"
        f" gate. Nothing else changed. lamplighter loop try {shown} runs the gate"
        " on the new code."
    )


def withdrawn_notice(candidate: str, why: ReportWhy, rule: RolloutRule) -> str:
    """Tell you the shadow report took a candidate off your jobs, and why."""
    return (
        f"Candidate {candidate[:SHOWN]} was taken off your jobs:"
        f" {_why_words(why, rule)}. Nothing else changed."
    )


def _why_words(why: ReportWhy, rule: RolloutRule) -> str:
    # The numbers come from the rule file, so the words change with it.
    cost_permille = rule.shadow_cost_permille
    match why:
        case "failed":
            return "a rehearsal run failed"
        case "denied":
            return "a run tried something the safety rules block"
        case "limit":
            return "a rehearsal run hit a limit its real run did not"
        case "cost":
            return f"it cost more than {cost_permille / 1000:g} times as much"
        case "worse":
            return "its checks passed less often than the config in use"
        case "too_few_runs":
            return f"it did not get enough runs in {rule.stage_max_days} days"
