"""Carries out a run's check, and gives the verdict of a run that ended before it.

The check runs after the run's last action and before its reply is final,
so the end of the run can carry the verdict in the reply's footer. A
cancelled turn saves no verdict: the next pass runs the check again.
"""

from dataclasses import replace

from lamplighter.core.claim_check import claim_check
from lamplighter.core.event_types import CHECK_VERDICT
from lamplighter.core.harness_texts import (
    CHECK_NOT_RUN,
    FAIL_BEFORE_YOUR_YES,
    FAIL_NOT_COUNTED,
)
from lamplighter.core.job_run_tools import LOOKS_NOTHING_UP
from lamplighter.core.next_move import RunCheck
from lamplighter.core.run_changes import changes_to_judge
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_end_words import why_it_ended
from lamplighter.core.run_events import in_run, open_run_id
from lamplighter.core.run_spec import CLAIMS_REF
from lamplighter.core.run_view import RunReason, RunView
from lamplighter.ports import (
    MOST_EVIDENCE,
    CheckRef,
    CheckVerdict,
    Evidence,
    Failure,
    JobResult,
    JsonObject,
    TestsOnTree,
    to_plain,
    utc_text,
    verdict_problems,
)


async def run_check(
    session_id: str, view: RunView, move: RunCheck, deps: Deps
) -> Failure | None:
    """Judge the run's result by the check it saved at its start: `check_verdict`.

    So a run is judged by its own check, whatever process carries it on.
    No change can be added to a run whose last reply is whole, so a kill
    before the verdict is saved runs the check again at the next pass, on
    the same changes. A cancelled turn saves no verdict, since the check
    lets the cancellation through.
    """
    effects = await deps.ledger.effects_of(session_id)
    if isinstance(effects, Failure):
        return effects
    result = JobResult(
        session_id=session_id,
        run_id=open_run_id(view),
        reply=move.end.text,
        changes=changes_to_judge(view, effects),
        reads=tuple(each for each in view.reads if each.tool not in LOOKS_NOTHING_UP),
        job_id=view.stamp.job_id if view.stamp is not None else None,
        attempt=view.attempt,
    )
    verdict = _counted(await _verdict(view.check, result, deps), view)
    cause = view.last_reply.event_id if view.last_reply is not None else None
    event = in_run(
        view,
        utc_text(deps.clock.now()),
        CHECK_VERDICT,
        verdict_payload(verdict, view.attempt, None),
        cause=cause,
    )
    appended = await deps.log.append(session_id, (event,), view.last_seq)
    return appended if isinstance(appended, Failure) else None


async def _verdict(ref: CheckRef, result: JobResult, deps: Deps) -> CheckVerdict:
    if ref == CLAIMS_REF:
        return claim_check(result)
    if deps.check is None:
        # Only a job's brief starts a run with its own check, and every
        # caller that can carry a job's session on gives one.
        raise ValueError(f"no check runs {ref.name} for this caller")
    return await deps.check.run(ref, result)


def _counted(verdict: CheckVerdict, view: RunView) -> CheckVerdict:
    # A check that fails good work would have each good run repaired, and a
    # repair can do twice what the run did well once. Its pass still counts:
    # work that satisfies a strict check satisfies a fair one. One that fails a
    # run which put a change aside may only miss that change, and a repair
    # would put the same change aside again.
    if verdict.outcome != "fail":
        return verdict
    if view.put_aside:
        note = FAIL_BEFORE_YOUR_YES
    elif verdict.measured == "too_strict":
        note = FAIL_NOT_COUNTED
    else:
        return verdict
    why = Evidence("note", note)
    return replace(
        verdict,
        outcome="unknown",
        evidence=(why, *verdict.evidence[: MOST_EVIDENCE - 1]),
    )


def not_run_verdict(check: CheckRef, reason: RunReason, detail: str) -> CheckVerdict:
    """Give the verdict of a run that ended before its check could run: unknown.

    It names the run's own check. Unknown is kept apart from a fail, so a
    run cut short by a limit or a stop is never counted as wrong, and
    never as right.
    """
    why = why_it_ended(reason, detail)
    return CheckVerdict(
        outcome="unknown",
        strength="necessary_only",
        measured="none",
        evidence=(Evidence("note", f"{CHECK_NOT_RUN}: the run ended because {why}."),),
        check_id=check.name,
        check_hash=check.hash,
        tainted=False,
    )


def verdict_payload(
    verdict: CheckVerdict, attempt: int, tests: TestsOnTree | None
) -> JsonObject:
    """Give the payload of `check_verdict`: the verdict, the run's attempt, the tests.

    `tests` is what a check of a repository's tests found of the copy's
    saved tree, for the reply's footer, and None for any other check.
    Raises ValueError for a verdict that breaks a rule of the port, which
    only a bug can make.
    """
    problems = verdict_problems(verdict)
    if problems:
        raise ValueError(f"a verdict breaks the rules: {'; '.join(problems)}")
    plain = to_plain(verdict)
    if not isinstance(plain, dict):
        raise ValueError("a verdict is a record")
    return {
        **plain,
        "attempt": attempt,
        "tests": None if tests is None else to_plain(tests),
    }
