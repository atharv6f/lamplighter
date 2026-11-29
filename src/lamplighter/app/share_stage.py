"""The share stage at each tick: stop by itself, or write the share report."""

from collections.abc import Sequence
from typing import Literal

from lamplighter.app.rollout_notices import ready_notice, withdrawn_notice
from lamplighter.app.rollout_parts import (
    RolloutParts,
    append_move,
    append_report,
    ran_out,
)
from lamplighter.core import (
    RolloutRule,
    ShareRun,
    StageVerdict,
    Withdraw,
    promotes_by_wait,
    rollout_rule_hash,
    share_run_of,
    share_status,
    share_verdict,
)
from lamplighter.ports import (
    Approval,
    Failure,
    ReportBody,
    ReportRow,
    ReportWhy,
    Rollout,
    RolloutRow,
    WithdrawnMove,
    candidate_row,
    utc_text,
)


async def share_step(
    parts: RolloutParts,
    rows: Sequence[RolloutRow],
    rollout: Rollout,
    streak: int,
    rule: RolloutRule,
) -> Failure | None:
    """Take the share stage's step for the candidate in share, if one is due.

    A share report already written that is not within limits withdraws the
    candidate, as after a kill between the report and its move. Without
    one, the occurrences settled since the share move say whether the
    candidate stops by itself, at a wall or by the tripwire, or whether
    the share report is due, or is due as too few runs once the stage has
    run out of days. A report within limits with no wait tells you the
    candidate is ready. `rollout` is the one in share, from `rows`, and
    `streak` the promotions in a row the rows count.
    """
    if rollout.share_report is not None:
        why = rollout.share_report.body.why
        if why is None:
            return None
        return await _withdraw(parts, rollout, why, "share_report", rule)
    settled = await _settled(parts, rollout)
    if isinstance(settled, Failure):
        return settled
    status = share_status(settled, rule)
    if isinstance(status, Withdraw):
        return await _withdraw(parts, rollout, status.why, "share_watch", rule)
    if status is None and ran_out(parts.clock, rollout, rule):
        status = share_verdict(settled, rule)
    if status is None:
        return None
    body = _report_body(rollout, status, rule, _waits(rows, rollout, streak, rule))
    report = await append_report(parts, body)
    if report is None or isinstance(report, Failure):
        return report
    return await _after_report(parts, rollout, report, rule)


async def _settled(parts: RolloutParts, rollout: Rollout) -> list[ShareRun] | Failure:
    # Every occurrence settled since the share move, in the order of
    # settling. One that ends at this very instant is read at the next tick.
    now = utc_text(parts.clock.now())
    rows = await parts.jobs.ended_between(rollout.stage_since, now)
    if isinstance(rows, Failure):
        return rows
    found: list[ShareRun] = []
    for row in rows:
        if row.session_id is None:
            continue
        events = await parts.log.read(row.session_id, 0)
        if isinstance(events, Failure):
            return events
        run = share_run_of(row, events, rollout.candidate)
        if run is not None:
            found.append(run)
    return found


def _waits(
    rows: Sequence[RolloutRow], rollout: Rollout, streak: int, rule: RolloutRule
) -> bool:
    # Whether a report within limits would let the wait promote.
    made = candidate_row(rows, rollout.candidate)
    if made is None:
        raise ValueError(f"candidate {rollout.candidate} has no candidate row")
    return promotes_by_wait(rule, streak, made.body.from_outside, made.body.surface)


def _report_body(
    rollout: Rollout, verdict: StageVerdict, rule: RolloutRule, waits: bool
) -> ReportBody:
    return ReportBody(
        candidate=rollout.candidate,
        stage="share",
        rule_hash=rollout_rule_hash(rule),
        within_limits=verdict.why is None,
        why=verdict.why,
        runs=verdict.runs,
        numbers=verdict.numbers,
        wait=verdict.why is None and waits,
        streak_needed=rule.promotions_before_wait,
    )


async def _after_report(
    parts: RolloutParts, rollout: Rollout, report: ReportRow, rule: RolloutRule
) -> Failure | None:
    # Told once, just after the report: a kill before the notice loses it,
    # as it loses any move's.
    body = report.body
    if body.why is not None:
        return await _withdraw(parts, rollout, body.why, "share_report", rule)
    if not body.wait:
        await parts.tell(ready_notice(rollout.candidate))
    return None


async def _withdraw(
    parts: RolloutParts,
    rollout: Rollout,
    why: ReportWhy | Literal["tripwire"],
    by_rule: str,
    rule: RolloutRule,
) -> Failure | None:
    # `by_rule` names the rule that took the step: the share report, or the
    # watch over the share's runs that stops it by itself.
    withdrawn = WithdrawnMove(
        stage="withdrawn",
        candidate=rollout.candidate,
        approved_by=Approval(kind="rule", rule=by_rule),
        why=why,
    )
    notice = withdrawn_notice(rollout.candidate, why, "share", rule)
    return await append_move(parts, withdrawn, notice)
