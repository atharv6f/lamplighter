"""The daily report's Loop section: the config in use, the candidate, the limits."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.loop_limits import held_out_counts, month_spend
from lamplighter.core.rollout_rule import RolloutRule
from lamplighter.core.share_report import ShareRun
from lamplighter.ports import (
    LedgerRow,
    MoveRow,
    OverrideRow,
    PromotedMove,
    Rollout,
    RolloutRow,
    last_made_active,
    rollout_state,
)

# How many hex characters of a config id the section shows.
_SHOWN = 8
_MICRO_DOLLARS = 1_000_000


@dataclass(frozen=True, slots=True)
class LoopLimits:
    """What the settings file lets the loop use in a month."""

    month_dollars: int
    held_out_uses_per_month: int


@dataclass(frozen=True, slots=True)
class LoopFacts:
    """What the Loop section is made from, as it stood at the end of its day.

    `rows` and `ledger` are the rollout ledger's and the bench ledger's
    rows written before then. `settled` is the share's occurrences
    settled before then, read only while a candidate is in share with no
    share report. `untagged` counts the failure cases with no type, or
    says why they could not be read. `unmeasured` names the unmeasured
    skills in use, or says why they could not be read.
    `month` is the day's UTC month, as `YYYY-MM`.
    """

    rows: Sequence[RolloutRow]
    ledger: Sequence[LedgerRow]
    settled: Sequence[ShareRun]
    untagged: int | str
    unmeasured: Sequence[str] | str
    month: str
    rule: RolloutRule
    limits: LoopLimits


def loop_lines(facts: LoopFacts) -> list[str]:
    """Give the Loop section, under its title."""
    uses = held_out_counts(facts.ledger, facts.month, facts.rule.refresh_new_tasks)
    spent = month_spend(facts.ledger, facts.rows, facts.month)
    limits = facts.limits
    return [
        "Loop:",
        f"  In use: {_in_use(facts.rows)}",
        f"  Candidate: {_candidate(facts)}",
        f"  Held-out uses: {uses.total} in all, {uses.this_month} this month of"
        f" {limits.held_out_uses_per_month}, {uses.since_refresh} since the last"
        f" refresh of {facts.rule.held_out_uses_per_refresh}.",
        f"  Loop spend this month: ${spent / _MICRO_DOLLARS:,.2f} of"
        f" ${limits.month_dollars}.",
        f"  Failure cases not tagged: {_untagged(facts.untagged)}. Unmeasured"
        f" skills in use: {_unmeasured(facts.unmeasured)}.",
    ]


def _untagged(untagged: int | str) -> str:
    return _not_read(untagged) if isinstance(untagged, str) else str(untagged)


def _unmeasured(unmeasured: Sequence[str] | str) -> str:
    if isinstance(unmeasured, str):
        return _not_read(unmeasured)
    return ", ".join(unmeasured) or "none"


def _not_read(why: str) -> str:
    return f"could not be read: {why.rstrip('.')}"


def _in_use(rows: Sequence[RolloutRow]) -> str:
    state = rollout_state(rows)
    made = last_made_active(rows)
    if state.active is None or made is None:
        return "no config yet."
    since = made.at[:10]
    return f"config {state.active[:_SHOWN]}, since {since} ({_made_by(made)})."


def _made_by(row: OverrideRow | MoveRow) -> str:
    if isinstance(row, OverrideRow):
        if row.body.candidate is None:
            return "made active by config use"
        return "promoted by you, as an override"
    if isinstance(row.body, PromotedMove):
        by = "the wait" if row.body.approved_by.kind == "wait" else "you"
        return f"promoted by {by}"
    return "made active by a revert"


def _candidate(facts: LoopFacts) -> str:
    rollout = rollout_state(facts.rows).rollout
    if rollout is None:
        return "none."
    shown = rollout.candidate[:_SHOWN]
    if rollout.stage == "gate_passed":
        return f"{shown}, past the gate, since {rollout.stage_since[:10]}."
    if rollout.stage == "shadow":
        return f"{shown}, shadow, since {rollout.stage_since[:10]}."
    return f"{shown}, share, {_share(facts, rollout)}"


def _share(facts: LoopFacts, rollout: Rollout) -> str:
    report = rollout.share_report
    if report is None:
        return _counts(facts.settled, facts.rule.share_checked_runs)
    if report.body.why is not None:
        return f"its report was not within limits: {report.body.why}."
    if not report.body.wait:
        return "ready for you to promote."
    if rollout.notice is None:
        return "the wait's notice is not sent yet."
    ends = rollout.notice.body.promote_after
    return f"the wait promotes it after {ends[:10]} {ends[11:16]} UTC."


def _counts(settled: Sequence[ShareRun], needed: int) -> str:
    # Every checked occurrence of each side, as the tripwire and the
    # report's start count them, not only those both sides share.
    sides = [
        [
            one.checked
            for one in settled
            if one.checked is not None and one.on_candidate == mine
        ]
        for mine in (True, False)
    ]
    passed = [sum(one.outcome == "pass" for one in side) for side in sides]
    return (
        f"{len(sides[0])} of {needed} checked jobs, {passed[0]} passed."
        f" Active side {passed[1]} of {len(sides[1])}."
    )
