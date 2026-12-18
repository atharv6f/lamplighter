"""The service's notices of the rollout's moves, told on the Mac and the phone."""

from fractions import Fraction
from typing import Literal

from lamplighter.app.config import Instance, command_of
from lamplighter.app.link import Told
from lamplighter.core import RolloutRule
from lamplighter.ports import ReportStage, ReportWhy

# How many hex characters of a config id a notice shows.
SHOWN = 8


def rollout_told(candidate: str, step: str, text: str, needs_you: bool) -> Told:
    """Give a notice of the rollout, told once for the candidate's step.

    The episode is the candidate's id joined with the step, such as its
    stage, so a tick that tells it again saves nothing.
    """
    return Told(
        kind="improvement",
        text=text,
        needs_you=needs_you,
        about={"candidate": candidate},
        episode=f"{candidate} {step}",
    )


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


def code_changed_notice(candidate: str, instance: Instance) -> str:
    """Tell you a candidate was taken off your jobs because the code changed."""
    shown = candidate[:SHOWN]
    return (
        f"Candidate {shown} was taken off your jobs: the code changed since its"
        f" gate. Nothing else changed. {command_of(instance)} loop try {shown}"
        " runs the gate on the new code."
    )


def ready_notice(candidate: str, instance: Instance) -> str:
    """Tell you a candidate's share report is within limits, for you to promote."""
    shown = candidate[:SHOWN]
    command = command_of(instance)
    return (
        f"Candidate {shown} is ready. At the Mac: {command} loop show {shown},"
        f" then {command} loop promote {shown}."
    )


def wait_notice(candidate: str, hours: int, instance: Instance) -> str:
    """Tell you how long the wait is before it promotes a candidate.

    The notice is saved before anyone has seen it, so it names no end
    time: the wait counts from when it is first shown.
    """
    unit = "hour" if hours == 1 else "hours"
    return (
        f"Candidate {candidate[:SHOWN]} will be promoted {hours} {unit} after"
        f" you first see this, unless you type {command_of(instance)} loop"
        " withdraw at the Mac."
    )


def promoted_by_wait_notice(candidate: str) -> str:
    """Tell you the wait made a candidate the config in use."""
    return f"Config {candidate[:SHOWN]} is now in use, promoted by the wait."


def withdrawn_notice(
    candidate: str,
    why: ReportWhy | Literal["tripwire"],
    stage: ReportStage,
    rule: RolloutRule,
) -> str:
    """Tell you a rule of `stage` took a candidate off your jobs, and why."""
    return (
        f"Candidate {candidate[:SHOWN]} was taken off your jobs:"
        f" {_why_words(why, stage, rule)}. Nothing else changed."
    )


def _why_words(
    why: ReportWhy | Literal["tripwire"], stage: ReportStage, rule: RolloutRule
) -> str:
    # The numbers come from the rule file, so the words change with it.
    # Each stage has its own cost limit, and its own yardstick.
    cost = (
        f"its rehearsals cost more than {rule.shadow_cost_permille / 1000:g}"
        " times as much as the real runs that finished"
        if stage == "shadow"
        else f"it cost more than {rule.share_cost_per_pass_permille / 1000:g}"
        " times as much for each run that passed"
    )
    match why:
        case "failed":
            return "a rehearsal run failed"
        case "denied":
            return "a run tried something the safety rules block"
        case "limit":
            return "a rehearsal run hit a limit its real run did not"
        case "cost":
            return cost
        case "tripwire":
            return (
                f"{rule.share_tripwire_fails} of its first"
                f" {rule.share_tripwire_runs} checked jobs failed"
            )
        case "worse":
            return "its checks passed less often than the config in use"
        case "too_few_runs" if stage == "shadow":
            return f"it did not get enough runs in {rule.stage_max_days} days"
        case "too_few_runs":
            # A share report says it too as soon as the candidate has its
            # checked runs, if too few match the config in use's.
            return (
                "it did not get enough checked jobs to compare with the config in use"
            )
