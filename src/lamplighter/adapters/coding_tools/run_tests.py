"""The `run_tests` tool: the tests check's verdict on the copy's newest save.

The harness saves the copy right before the call, as the tool's entry
asks, so the newest save is the copy as the agent left it.
"""

import asyncio

from lamplighter.ports import (
    CheckVerdict,
    Failure,
    Snapshot,
    TestJob,
    TestRules,
    TestRunner,
    TestsOnTree,
    ToolResult,
    Workspace,
    footer_result,
    is_python_path,
    verdict_before_tests,
    verdict_on_tests,
)

NOT_SAVED = "The copy has not been saved yet, so there is nothing to test."


async def run_tests(
    workspace: Workspace, runner: TestRunner, workspace_id: str, rules: TestRules
) -> ToolResult | Failure:
    """Judge the newest save: the change's rules first, then the tests.

    A change that breaks a rule fails without a test run. Tests cancelled
    while they run give no value: the runner has ended them and removed
    their folder, and the cancel goes on.
    """
    snapshot = await workspace.newest(workspace_id)
    if isinstance(snapshot, Failure):
        return snapshot
    if snapshot is None:
        return ToolResult(NOT_SAVED, True, "none")
    base = await workspace.base_entries(workspace_id)
    if isinstance(base, Failure):
        return base
    before = verdict_before_tests(snapshot, rules, base)
    if before is not None:
        return _result(before, footer_result(snapshot, before, None))
    report = await runner.run(_job(workspace_id, snapshot, rules))
    if report.ended == "stopped":
        raise asyncio.CancelledError
    verdict = verdict_on_tests(snapshot, report, rules, base)
    return _result(verdict, footer_result(snapshot, verdict, report))


def _job(workspace_id: str, snapshot: Snapshot, rules: TestRules) -> TestJob:
    # A save with no problem always has a commit, as the workspace port says.
    if snapshot.commit is None:
        raise ValueError("a snapshot without a problem has no commit")
    changed = tuple(
        changed.path
        for changed in snapshot.files
        if changed.status != "deleted" and is_python_path(changed.path)
    )
    return TestJob(workspace_id, snapshot.commit, rules, changed)


def _result(verdict: CheckVerdict, tests: TestsOnTree | None) -> ToolResult:
    # The outcome, then each item of evidence on its own line. A fail is
    # an answer the agent works from, not an error of the call.
    lines = [f"Tests: {verdict.outcome}.", *(item.text for item in verdict.evidence)]
    return ToolResult("\n".join(lines), False, "none", tests=tests)
