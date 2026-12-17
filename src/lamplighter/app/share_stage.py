"""The share stage at each tick: stop by itself, report, then wait or promote."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Literal

from lamplighter.app.rollout_notices import (
    promoted_by_wait_notice,
    ready_notice,
    wait_notice,
    withdrawn_notice,
)
from lamplighter.app.rollout_parts import (
    RolloutParts,
    append_move,
    append_notice,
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
    EventLog,
    Failure,
    JobLedger,
    NoticeBody,
    NoticeRow,
    PromotedMove,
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

    Before the share report, the occurrences settled since the share move
    say whether the candidate stops by itself, at a wall or by the
    tripwire, or whether the share report is due, or is due as too few
    runs once the stage has run out of days. Straight after it, a report
    within limits with no wait tells you the candidate is ready. Once it
    is written, at this tick or a later one: a report not within limits
    withdraws the candidate, and one with the wait sends the wait's notice
    until Telegram takes it, then promotes the candidate once the wait has
    run out. The wait runs only while the settings switch it on.
    `rollout` is the one in share, from `rows`, and `streak` the
    promotions in a row the rows count.
    """
    if rollout.share_report is not None:
        return await _report_written(parts, rollout, rollout.share_report, rule)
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
    waits = parts.waits() and _waits(rows, rollout, streak, rule)
    body = _report_body(rollout, status, rule, waits)
    report = await append_report(parts, body)
    if report is None or isinstance(report, Failure):
        return report
    return await _after_report(parts, rollout, report, rule)


async def _settled(parts: RolloutParts, rollout: Rollout) -> list[ShareRun] | Failure:
    # One that ends at this very instant is read at the next tick.
    now = utc_text(parts.clock.now())
    return await settled_share_runs(parts.jobs, parts.log, rollout, now)


async def settled_share_runs(
    jobs: JobLedger, log: EventLog, rollout: Rollout, end: str
) -> list[ShareRun] | Failure:
    """Read each occurrence settled from the share move until before `end`.

    They come in the order of settling, each as the share reads it.
    `rollout` is the one in share.
    """
    rows = await jobs.ended_between(rollout.stage_since, end)
    if isinstance(rows, Failure):
        return rows
    found: list[ShareRun] = []
    for row in rows:
        if row.session_id is None:
            continue
        events = await log.read(row.session_id, 0)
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
    if report.body.why is None and not report.body.wait:
        await parts.tell(ready_notice(rollout.candidate, parts.instance))
        return None
    return await _report_written(parts, rollout, report, rule)


async def _report_written(
    parts: RolloutParts, rollout: Rollout, report: ReportRow, rule: RolloutRule
) -> Failure | None:
    # What a share report brings at each tick until the candidate leaves
    # share. `rollout.notice` is read only with the wait, and a report
    # just appended has none.
    body = report.body
    if body.why is not None:
        return await _withdraw(parts, rollout, body.why, "share_report", rule)
    if not body.wait or not parts.waits():
        # A wait switched off since the report stops: nothing goes in use
        # without your yes.
        return None
    if rollout.notice is None:
        return await _tell_the_wait(parts, rollout, report, rule)
    return await _promote_by_wait(parts, rollout, report, rollout.notice)


async def _tell_the_wait(
    parts: RolloutParts, rollout: Rollout, report: ReportRow, rule: RolloutRule
) -> Failure | None:
    # The wait starts only from a notice Telegram took, so a send that
    # fails, or a kill before the row, sends it again at the next tick:
    # you may get it twice, and never a promotion you were not told of.
    promote_after = _wait_ends(parts.clock.now(), rule)
    promote_at = promote_after.astimezone(parts.zone())
    notice = wait_notice(rollout.candidate, promote_at, parts.instance)
    if await parts.tell(notice) is not None:
        return None
    body = NoticeBody(
        candidate=rollout.candidate,
        report=report.row_id,
        promote_after=utc_text(promote_after),
    )
    return await append_notice(parts, body)


def _wait_ends(now: datetime, rule: RolloutRule) -> datetime:
    # Rounded up to the minute, so the time the notice names is the row's
    # own, and the wait is never shorter than the rule's hours from the
    # send.
    ends = now + timedelta(hours=rule.promotion_wait_hours)
    whole = ends.replace(second=0, microsecond=0)
    return whole if whole == ends else whole + timedelta(minutes=1)


async def _promote_by_wait(
    parts: RolloutParts, rollout: Rollout, report: ReportRow, notice: NoticeRow
) -> Failure | None:
    # Times in the saved form sort as text in time order. The ledger checks
    # the rest of the wait's rule: the streak, outside text and the surface.
    if utc_text(parts.clock.now()) < notice.body.promote_after:
        return None
    promoted = PromotedMove(
        stage="promoted",
        candidate=rollout.candidate,
        approved_by=Approval(kind="wait", rule=None),
        report=report.row_id,
    )
    return await append_move(
        parts, promoted, promoted_by_wait_notice(rollout.candidate)
    )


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
