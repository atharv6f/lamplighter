"""Runs lamplighter's own tests in a copy's tests wall, without and with the recorder.

    uv run python -m scripts.measure.coding_tests_wall

It calls no model and changes nothing of yours: the copy and every other
folder it uses lie in a new folder of your home folder, removed after.
The repository is this checkout, which must be clean and at `main`. The
suite runs three times, each with a worker a core, so a run in the wall can
end within `[code]`'s hour for the tests, and the whole may take up to three
hours: here, outside any wall, as you would run it; then in the tests wall
on a copy of `main` with loopback, with no recorder; then again with the
recorder watching every Python file under `src`, many more than a change
may hold under `[code]`'s cap on files, so its time is an upper bound.

Rule: each run in the wall ends with an exit code and pytest's counts,
passes as many tests as the run outside, and fails no test that passed
outside, so a failure in the wall is one this Mac has anyway. The recorder
watches the files and adds under 25% to the time of the run without it.
A stop with Ctrl-C ends the run at work and starts no further one.
"""

import asyncio
import dataclasses
import re
import subprocess
import sys
import time

from lamplighter.adapters import SystemClock
from lamplighter.app.code_copies import listed_workspace
from lamplighter.app.code_settings import rules_of_repo
from lamplighter.app.main import tests_runner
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
_PASSED = re.compile(r"(\d+) passed")

type Runs = list[tuple[tuple[str, ...], TestReport]]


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


def passed_count(output: str) -> int | None:
    """Give how many tests pytest's counts line says passed, or None with no counts."""
    found = _PASSED.search(last_line(output))
    return None if found is None else int(found.group(1))


def python_files_under_src() -> tuple[str, ...]:
    """Give the Python files `main` holds under `src`, which the recorder watches."""
    line = ["git", "-C", str(REPO_ROOT), "ls-tree", "-r", "--name-only", "main", "src"]
    listed = subprocess.run(line, capture_output=True, text=True, check=True).stdout
    return tuple(path for path in listed.splitlines() if path.endswith(".py"))


def outside_run() -> tuple[str, float]:
    """Run the suite in this checkout, outside any wall: its output and seconds."""
    begun = time.monotonic()
    ran = subprocess.run(
        list(TEST_COMMAND), cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    return ran.stdout + ran.stderr, time.monotonic() - begun


async def wall_runs() -> Runs | str:
    """Copy `main`, save it, and run the suite on the save in the wall, twice.

    Gives each run's recorded folders and report, or why there was none.
    The recorder watches only the job's changed files that lie under
    `record`, so the files under `src` are given as the change. The runner
    gives a stop as a report that ended `stopped`, not as an error, so a
    stop ends the loop here: no further run starts after it.
    """
    with coding_settings("tests-wall", None) as (_own, config):
        code = config.code
        assert code is not None, "the settings were written with [code]"
        (repo,) = code.repos
        clock = SystemClock()
        workspace = listed_workspace(config, code, clock)
        runner = tests_runner(config, code, clock, workspace)
        request = WorkspaceRequest(REPO, None, None, "code", None, False, False, None)
        handle = await workspace.create(WORKSPACE_ID, request, utc_text(clock.now()))
        if isinstance(handle, Failure):
            return f"the copy could not be made: {handle.message}"
        try:
            saved = await workspace.diff(WORKSPACE_ID, utc_text(clock.now()))
            if isinstance(saved, Failure) or saved.commit is None:
                return f"the copy could not be saved: {saved}"
            rules, watched = rules_of_repo(repo, code), python_files_under_src()
            runs: Runs = []
            for record in ((), RECORDED):
                asked = dataclasses.replace(rules, record=record)
                job = TestJob(WORKSPACE_ID, saved.commit, asked, watched)
                report = await runner.run(job)
                runs.append((record, report))
                if report.ended == "stopped":
                    break
            return runs
        finally:
            await workspace.end_processes(WORKSPACE_ID)
            await workspace.discard(WORKSPACE_ID)


def judged_wall_run(
    record: tuple[str, ...], report: TestReport, outside_output: str
) -> int:
    """Judge one run in the wall against the run outside it."""
    new = sorted(failed_ids(report.output_tail) - failed_ids(outside_output))
    passed = passed_count(report.output_tail)
    passed_outside = passed_count(outside_output)
    saw = (
        f"recording {list(record)}: ended {report.ended}, exit {report.exit_code},"
        f" {report.ms / 1000:.0f} s; {last_line(report.output_tail)};"
        f" failed only in the wall: {new or 'none'}"
    )
    # A run that stopped before its summary names no failure at all, and a
    # test the wall skipped fails nothing, so the passed counts must match.
    as_many = (
        passed is not None and passed_outside is not None and passed >= passed_outside
    )
    held = report.ended == "exited" and as_many and not new
    rule = "as many pass as outside, and none fails that passed outside"
    return judged("The suite in the wall", saw, rule, held)


def judged_recorder(runs: Runs) -> int:
    """Judge the recorder: it watched the files, and the time it added."""
    what, rule = "The recorder", "it watches the files and adds under 25%"
    if len(runs) != 2:
        return judged(what, "the run with the recorder did not happen", rule, False)
    plain, recorded = runs[0][1], runs[1][1]
    files = None if recorded.seen is None else len(recorded.seen)
    permille = recorded.ms * 1000 // max(plain.ms, 1)
    saw = f"{plain.ms / 1000:.0f} s without, {recorded.ms / 1000:.0f} s with:"
    saw += f" {permille / 10 - 100:+.1f}%; files seen: {files}"
    exited = plain.ended == "exited" and recorded.ended == "exited"
    held = exited and bool(files) and permille < MOST_RECORDER_PERMILLE
    return judged(what, saw, rule, held)


def main() -> int:
    """Run the suite outside, then twice in the wall, and judge each run."""
    problem = checkout_problem()
    if problem is not None:
        print(f"Not measured: {problem}.", file=sys.stderr)
        return 1
    output, seconds = outside_run()
    print(f"Outside the wall: {last_line(output)}, {seconds:.0f} s.")
    for test in sorted(failed_ids(output)):
        print(f"  failed outside: {test}")
    runs = asyncio.run(wall_runs())
    if isinstance(runs, str):
        rule = "the copy is made and saved"
        return judged("The suite in the wall", runs, rule, False)
    failed = sum(judged_wall_run(record, report, output) for record, report in runs)
    return 1 if failed + judged_recorder(runs) else 0


if __name__ == "__main__":
    sys.exit(main())
