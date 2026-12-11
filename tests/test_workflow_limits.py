"""Every job of CI's checks has a time limit of its own.

Runs on main wait in one group while one runs, so a job that hangs on main
would hold back every later run on main until GitHub stops it at six hours.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "checks.yml"

# A job's name sits two spaces in under `jobs:`, and its keys four.
JOB = re.compile(r"^  ([\w-]+):\n((?:(?:    .*)?\n)*)", re.MULTILINE)


def jobs(workflow: str) -> dict[str, str]:
    """Give each job's name with the lines of its body."""
    _, _, body = workflow.partition("\njobs:\n")
    return {match[1]: match[2] for match in JOB.finditer(body)}


def test_the_workflow_has_the_jobs_it_is_known_to_have() -> None:
    # Guards the reading itself: if it found no jobs, the test below would
    # pass on nothing.
    found = jobs(WORKFLOW.read_text(encoding="utf-8"))
    assert {"changes", "lint", "tests", "wall", "simulation"} <= set(found)


def test_every_job_has_a_time_limit() -> None:
    found = jobs(WORKFLOW.read_text(encoding="utf-8"))
    without = [
        name
        for name, body in found.items()
        if not re.search(r"^    timeout-minutes: \d+$", body, re.MULTILINE)
    ]
    assert without == []
