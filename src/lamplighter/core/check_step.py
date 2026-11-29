"""Carries out a run's check, and gives the verdict of a run that ended before it.

The check runs after the run's last action and before its reply is final,
so the end of the run can carry the verdict in the reply's footer. A
cancelled turn saves no verdict: the next pass runs the check again.
"""

from lamplighter.core.claim_check import claim_check
from lamplighter.core.event_types import CHECK_VERDICT
from lamplighter.core.harness_texts import CHECK_NOT_RUN
from lamplighter.core.next_move import RunCheck
from lamplighter.core.run_changes import changes_of_run
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run, open_run_id
from lamplighter.core.run_view import RunReason, RunView
from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    CheckVerdict,
    Evidence,
    Failure,
    JobResult,
    JsonObject,
    to_plain,
    utc_text,
    verdict_problems,
)


async def run_check(
    session_id: str, view: RunView, move: RunCheck, deps: Deps
) -> Failure | None:
    """Judge the run's changes by the claim check, and append `check_verdict`.

    The claim check is a pure function of the ledger, and no change can be
    added to a run whose last reply is whole. So a kill before the verdict
    is saved runs the check again at the next pass, on the run's rows as
    they then stand.
    """
    effects = await deps.ledger.effects_of(session_id)
    if isinstance(effects, Failure):
        return effects
    result = JobResult(
        session_id=session_id,
        run_id=open_run_id(view),
        reply=move.end.text,
        changes=changes_of_run(view, effects),
        job_id=None,
        attempt=0,
    )
    cause = view.last_reply.event_id if view.last_reply is not None else None
    event = in_run(
        view,
        utc_text(deps.clock.now()),
        CHECK_VERDICT,
        verdict_payload(claim_check(result)),
        cause=cause,
    )
    appended = await deps.log.append(session_id, (event,), view.last_seq)
    return appended if isinstance(appended, Failure) else None


def not_run_verdict(reason: RunReason, detail: str) -> CheckVerdict:
    """Give the verdict of a run that ended before its check could run: unknown.

    Unknown is kept apart from a fail, so a run cut short by a limit or a
    stop is never counted as wrong, and never as right.
    """
    why = f"{reason}, {detail}" if detail else reason
    return CheckVerdict(
        outcome="unknown",
        strength="necessary_only",
        measured="none",
        evidence=(Evidence("note", f"{CHECK_NOT_RUN}: the run ended {why}."),),
        check_id=CLAIMS,
        check_hash=CLAIMS_CHECK_HASH,
        tainted=False,
    )


def verdict_payload(verdict: CheckVerdict) -> JsonObject:
    """Give the payload of `check_verdict`: the verdict's fields and the attempt.

    Raises ValueError for a verdict that breaks a rule of the port, which
    only a bug can make.
    """
    problems = verdict_problems(verdict)
    if problems:
        raise ValueError(f"a verdict breaks the rules: {'; '.join(problems)}")
    plain = to_plain(verdict)
    if not isinstance(plain, dict):
        raise ValueError("a verdict is a record")
    return {**plain, "attempt": 0}
