"""The check of a coding job's run: save the copy, run its tests, keep both at once."""

from lamplighter.core.check_step import verdict_payload
from lamplighter.core.event_types import CHECK_VERDICT, WORKSPACE_SAVED
from lamplighter.core.harness_texts import (
    TESTS_STOPPED,
    copy_not_saved,
    tests_not_ended,
)
from lamplighter.core.interruptible import Finished, StopSignal, interruptible
from lamplighter.core.next_move import RunCheck
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.core.save_step import DIFF_TYPE, saved_payload
from lamplighter.ports import (
    BlobHandle,
    CheckVerdict,
    Evidence,
    Failure,
    Snapshot,
    TestRules,
    TestsOnTree,
    check_id_of_tests,
    footer_result,
    rules_hash,
    test_job_of,
    utc_text,
    verdict_before_tests,
    verdict_on_tests,
)

type _Judged = tuple[CheckVerdict, TestsOnTree | None]

# The runner times the tests' command by the rules, but not the export
# and the venv's sync before it, so the whole check gets this much more.
SETUP_SECONDS = 600


async def run_tests_check(
    session_id: str, view: RunView, move: RunCheck, spec: RunSpec, deps: Deps
) -> Failure | None:
    """Save the copy and judge it by the tests, then keep the save and the verdict.

    Both go in one batch, so a kill before it leaves neither, and the next
    pass saves and runs the tests again: that costs time and loses
    nothing. Your stop, waiting as the check begins or asked while the
    tests run, ends them, and the verdict is unknown; so is one of a check
    that runs past the rules' seconds and `SETUP_SECONDS`. A cancel of the
    turn ends the tests and goes on, so a cancelled turn saves no verdict,
    as no check's does. A store's failure is returned, and the next pass
    runs the check again.
    """
    handle, rules = spec.workspace, spec.tests
    workspace, runner = deps.workspace, deps.tests
    if handle is None or rules is None or workspace is None or runner is None:
        # Only a coding job's run is judged by its tests, and it works in
        # a copy, with the rules and the parts a job's copy is given.
        raise ValueError("a run judged by its tests works in a copy")
    at = utc_text(deps.clock.now())
    snapshot = await workspace.diff(handle.workspace_id, at)
    # The diff's text is kept before the tests run, so a store that fails
    # here costs no test run when the next pass tries again.
    diff = await _diff_blob(snapshot, deps)
    if isinstance(diff, Failure):
        return diff
    stop = deps.running.signal_for(session_id)
    if move.stop_pending:
        stop = StopSignal(known=lambda: True, wait=stop.wait)
    judged = await _judged(snapshot, handle.workspace_id, rules, spec, deps, stop)
    if isinstance(judged, Failure):
        return judged
    verdict, tests = judged
    saved = in_run(
        view, at, WORKSPACE_SAVED, saved_payload(handle.workspace_id, snapshot, diff)
    )
    payload = verdict_payload(verdict, view.attempt, tests)
    judged_event = in_run(view, at, CHECK_VERDICT, payload)
    appended = await deps.log.append(session_id, (saved, judged_event), view.last_seq)
    return appended if isinstance(appended, Failure) else None


async def _judged(
    snapshot: Snapshot | Failure,
    workspace_id: str,
    rules: TestRules,
    spec: RunSpec,
    deps: Deps,
    stop: StopSignal,
) -> _Judged | Failure:
    workspace, runner = deps.workspace, deps.tests
    if workspace is None or runner is None:
        raise ValueError("a run judged by its tests has a workspace and a runner")
    if isinstance(snapshot, Failure):
        return _unknown(rules, copy_not_saved(snapshot.message)), None
    base = await workspace.base_entries(workspace_id)
    if isinstance(base, Failure):
        return base
    # A change that breaks a rule fails without a test run, so it never
    # costs one.
    before = verdict_before_tests(snapshot, rules, base)
    if before is not None:
        return before, footer_result(snapshot, before, None)
    raced = await interruptible(
        runner.run(test_job_of(workspace_id, snapshot, rules)),
        stop,
        deps.clock,
        allowance_s=rules.seconds + SETUP_SECONDS,
        bound_s=spec.cancel_bound_ms / 1000,
    )
    if not isinstance(raced, Finished) or raced.value.ended == "stopped":
        # Not begun for your stop, or cut short by it or by the time: the
        # runner gives `stopped` for tests it ended at either's cancel, and
        # the stop's flag stays up until the next pass, so it tells the
        # two apart.
        if stop.known():
            return _unknown(rules, TESTS_STOPPED), None
        return _unknown(rules, tests_not_ended(rules.seconds + SETUP_SECONDS)), None
    verdict = verdict_on_tests(snapshot, raced.value, rules, base)
    return verdict, footer_result(snapshot, verdict, raced.value)


async def _diff_blob(
    snapshot: Snapshot | Failure, deps: Deps
) -> BlobHandle | Failure | None:
    # The diff's text is kept in the blob store, as a save's is.
    if isinstance(snapshot, Failure) or not snapshot.diff_text:
        return None
    return await deps.blobs.put(snapshot.diff_text.encode("utf-8"), DIFF_TYPE)


def _unknown(rules: TestRules, why: str) -> CheckVerdict:
    # Unknown is kept apart from a fail: the tests said nothing of the change.
    return CheckVerdict(
        outcome="unknown",
        strength="necessary_only",
        measured="none",
        evidence=(Evidence("note", why),),
        check_id=check_id_of_tests(rules.repo),
        check_hash=rules_hash(rules),
        tainted=False,
    )
