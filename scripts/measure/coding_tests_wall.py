"""Runs lamplighter's own tests in a copy's tests wall, without and with the recorder.

    uv run python -m scripts.measure.coding_tests_wall

It calls no model and touches nothing of yours: the copy and every other
folder it uses lie in a new folder of your home folder, removed after.
The repository is this checkout, which must be clean and at `main`. The
suite runs three times, about ten minutes each with four at once: here,
outside any wall, as you would run it; then in the tests wall on a copy of
`main` with loopback, with no recorder; then again recording `src`.

Rule: each run in the wall ends with an exit code and pytest's counts, and
fails no test that passed outside, so a failure in the wall is one this
Mac has anyway. The recorder adds under 25% to the time of the run
without it. A stop with
Ctrl-C ends the run at work and starts no further one.
"""

import asyncio
import dataclasses
import subprocess
import sys
import time

from lamplighter.adapters import SystemClock
from lamplighter.app.code_settings import rules_of_repo
from lamplighter.app.main import code_workspace, tests_runner
from lamplighter.ports import Failure, TestJob, TestReport, WorkspaceRequest, utc_text
from scripts.measure.coding_settings import (
    REPO,
    TEST_COMMAND,
    checkout_problem,
    coding_settings,
)
from scripts.measure.own_settings import REPO_ROOT
from scripts.measure.verdict import judged

WORKSPACE_ID = "measure-tests-wall"
RECORDED = ("src",)
MOST_RECORDER_PERMILLE = 1250
_FAILED_PREFIXES = ("FAILED tests/", "ERROR tests/")


def failed_ids(output: str) -> frozenset[str]:
    """Give the ids of the tests pytest's short summary names as failed or in error."""
    ids: set[str] = set()
    for line in output.splitlines():
        line = line.strip()
        if line.startswith(_FAILED_PREFIXES):
            ids.add(line.split(" ", 1)[1].split(" - ", 1)[0])
    return frozenset(ids)


def last_line(output: str) -> str:
    """Give the output's last line that is not empty: pytest's counts."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1] if lines else "(no output)"


def outside_run() -> tuple[str, float]:
    """Run the suite in this checkout, outside any wall: its output and seconds."""
    begun = time.monotonic()
    ran = subprocess.run(
        list(TEST_COMMAND), cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    return ran.stdout + ran.stderr, time.monotonic() - begun


async def wall_runs() -> list[tuple[tuple[str, ...], TestReport]] | str:
    """Copy `main`, save it, and run the suite on the save in the wall, twice.

    Gives each run's recorded folders and report, or why there was none.
    The runner gives a stop as a report that ended `stopped`, not as an
    error, so a stop ends the loop here: no further run starts after it.
    """
    with coding_settings("tests-wall", None) as (_own, config):
        code = config.code
        assert code is not None, "the settings were written with [code]"
        (repo,) = code.repos
        clock = SystemClock()
        workspace = code_workspace(config, code, clock)
        runner = tests_runner(config, code, clock, workspace)
        request = WorkspaceRequest(REPO, None, None, "code", None, False, False, None)
        handle = await workspace.create(WORKSPACE_ID, request, utc_text(clock.now()))
        if isinstance(handle, Failure):
            return f"the copy could not be made: {handle.message}"
        try:
            saved = await workspace.diff(WORKSPACE_ID, utc_text(clock.now()))
            if isinstance(saved, Failure) or saved.commit is None:
                return f"the copy could not be saved: {saved}"
            rules = rules_of_repo(repo, code)
            reports: list[tuple[tuple[str, ...], TestReport]] = []
            for record in ((), RECORDED):
                asked = dataclasses.replace(rules, record=record)
                report = await runner.run(
                    TestJob(WORKSPACE_ID, saved.commit, asked, ())
                )
                reports.append((record, report))
                if report.ended == "stopped":
                    break
            return reports
        finally:
            await workspace.end_processes(WORKSPACE_ID)
            await workspace.discard(WORKSPACE_ID)


def judged_wall_run(
    record: tuple[str, ...], report: TestReport, outside: frozenset[str]
) -> int:
    """Judge one run in the wall against the failures outside it."""
    new = sorted(failed_ids(report.output_tail) - outside)
    saw = (
        f"recording {list(record)}: ended {report.ended}, exit {report.exit_code},"
        f" {report.ms / 1000:.0f} s; {last_line(report.output_tail)};"
        f" failed only in the wall: {new or 'none'}"
    )
    # A run that stopped before its summary names no failure at all, so
    # it must also have got as far as pytest's counts.
    counts = last_line(report.output_tail)
    held = report.ended == "exited" and " passed" in counts and not new
    return judged(
        "The suite in the wall",
        saw,
        "no test fails in the wall that passed outside",
        held,
    )


def judged_recorder(reports: list[tuple[tuple[str, ...], TestReport]]) -> int:
    """Judge the time the recorder adds, from the two runs' times."""
    if len(reports) != 2:
        return judged(
            "The recorder's time", "the second run did not happen", "under 25%", False
        )
    plain, recorded = reports[0][1].ms, reports[1][1].ms
    permille = recorded * 1000 // max(plain, 1)
    added = permille / 10 - 100
    saw = f"{plain / 1000:.0f} s without, {recorded / 1000:.0f} s with: {added:+.1f}%"
    return judged(
        "The recorder's time",
        saw,
        "it adds under 25%",
        permille < MOST_RECORDER_PERMILLE,
    )


def main() -> int:
    """Run the suite outside, then twice in the wall, and judge each run."""
    problem = checkout_problem()
    if problem is not None:
        print(f"Not measured: {problem}.", file=sys.stderr)
        return 1
    output, seconds = outside_run()
    outside = failed_ids(output)
    print(f"Outside the wall: {last_line(output)}, {seconds:.0f} s.")
    for test in sorted(outside):
        print(f"  failed outside: {test}")
    reports = asyncio.run(wall_runs())
    if isinstance(reports, str):
        return judged(
            "The suite in the wall", reports, "the copy is made and saved", False
        )
    failed = sum(judged_wall_run(record, report, outside) for record, report in reports)
    return 1 if failed + judged_recorder(reports) else 0


if __name__ == "__main__":
    sys.exit(main())
