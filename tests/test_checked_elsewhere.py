"""What else checks a pull request, and the mark left on its commit."""

import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from scripts.checked_elsewhere import BY_NEXT, BY_STACK, main, stacked_on

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "checked_elsewhere.py"
WORKFLOW = ROOT / ".github" / "workflows" / "checks.yml"


def pull(number: int, base: str) -> dict[str, object]:
    return {"number": number, "base": {"ref": base}}


class GitHub:
    """A made-up GitHub: answers the list of pull requests and takes the mark."""

    def __init__(self, pulls: str | None, takes_the_mark: bool = True) -> None:
        self.pulls = pulls
        self.takes_the_mark = takes_the_mark
        self.asked: list[Sequence[str]] = []

    def ask(self, arguments: Sequence[str]) -> str | None:
        self.asked.append(arguments)
        if arguments[1] == "GET":
            return self.pulls
        return "{}" if self.takes_the_mark else None


def printed(
    capsys: pytest.CaptureFixture[str],
    github: GitHub,
    base: str = "main",
    branch: str = "lower",
) -> list[str]:
    assert main(["made/up", base, branch, "abc123"], github.ask) == 0
    return capsys.readouterr().out.splitlines()


def test_the_open_pull_requests_based_on_the_branch_are_asked_for() -> None:
    github = GitHub(json.dumps([pull(15, "lower"), pull(12, "lower")]))
    assert stacked_on("made/up", "lower", github.ask) == [12, 15]
    assert github.asked == [
        ["-X", "GET", "repos/made/up/pulls"]
        + ["-f", "state=open", "-f", "base=lower", "-f", "per_page=100"]
    ]


def test_a_pull_request_based_on_another_branch_is_not_stacked_on_this_one() -> None:
    # As if GitHub had not read the base asked for and listed them all.
    github = GitHub(json.dumps([pull(12, "main"), pull(15, "lower-too")]))
    assert stacked_on("made/up", "lower", github.ask) == []


def test_those_stacked_above_are_named_once_the_commit_is_marked(
    capsys: pytest.CaptureFixture[str],
) -> None:
    github = GitHub(json.dumps([pull(12, "lower"), pull(15, "lower")]))
    lines = printed(capsys, github)
    assert lines[-1] == "by=#12 #15"
    assert lines[0].startswith("::notice::") and "#12 #15" in lines[0]
    assert github.asked[1] == [
        "-X",
        "POST",
        "repos/made/up/statuses/abc123",
        "-f",
        "state=pending",
        "-f",
        "context=checked by",
        "-f",
        "description=The pull requests stacked on this one. "
        "Run this run again to check it alone.",
        "-f",
        "target_url=https://github.com/made/up/pulls?q=is%3Apr%20is%3Aopen%20base%3Alower",
    ]


def test_with_none_stacked_above_none_is_named_and_no_mark_is_left(
    capsys: pytest.CaptureFixture[str],
) -> None:
    github = GitHub("[]")
    assert printed(capsys, github) == ["by="]
    assert len(github.asked) == 1


def test_with_no_answer_from_github_none_is_named(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The pull request then runs its own jobs.
    github = GitHub(None)
    assert printed(capsys, github) == ["by="]


def test_a_refused_mark_names_none_so_the_commit_is_checked_here(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Without the mark the commit would read as passed with no job run.
    github = GitHub(json.dumps([pull(12, "lower")]), takes_the_mark=False)
    assert printed(capsys, github) == ["by="]


def test_one_into_next_is_checked_by_the_run_on_next(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Whatever is stacked on it: the push to `next` runs every job.
    github = GitHub(json.dumps([pull(12, "lower")]))
    assert printed(capsys, github, base="next")[-1] == "by=next"
    assert [arguments[2] for arguments in github.asked] == [
        "repos/made/up/statuses/abc123"
    ]
    assert "state=pending" in github.asked[0]
    assert (
        "target_url=https://github.com/made/up/actions?query=branch%3Anext"
        in github.asked[0]
    )


def test_one_into_next_whose_mark_is_refused_runs_its_own_jobs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    github = GitHub("[]", takes_the_mark=False)
    assert printed(capsys, github, base="next") == ["by="]


def test_one_from_next_runs_its_own_jobs_whatever_waits_to_join_next(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Those into `next` have it as their base, as a stack's upper ones have
    # the lower one, but they hold work that is not in it.
    github = GitHub(json.dumps([pull(12, "next")]))
    assert printed(capsys, github, branch="next") == ["by="]
    assert github.asked == []


def test_every_mark_fits_in_what_github_takes() -> None:
    # GitHub refuses a status whose description is over 140 characters.
    assert max(len(BY_NEXT), len(BY_STACK)) <= 140


# A `gh` that answers as GitHub would with one pull request stacked on the
# branch, and takes the mark.
_GH = """#!/bin/sh
case "$3" in
  GET) echo '[{"number": 12, "base": {"ref": "lower"}}]' ;;
  POST) echo "$4" >> "$MARKS"; echo '{}' ;;
esac
"""

# A `gh` that fails as when GitHub cannot be reached.
_NO_GH = """#!/bin/sh
echo "made-up: no route to GitHub" >&2
exit 1
"""


def run_with_gh(tmp_path: Path, gh: str) -> tuple[str, str]:
    """Run the script as CI does, with this `gh` first on the path."""
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "gh").write_text(gh)
    (tools / "gh").chmod(0o755)
    output = tmp_path / "output"
    output.write_text("")
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "made/up", "main", "lower", "abc123"],
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
            "GITHUB_OUTPUT": str(output),
            "MARKS": str(tmp_path / "marks"),
        },
    )
    return done.stdout, output.read_text()


def test_the_script_asks_through_gh_and_writes_its_answer_for_the_workflow(
    tmp_path: Path,
) -> None:
    said, output = run_with_gh(tmp_path, _GH)
    assert output == "by=#12\n"
    assert said.endswith(output)
    assert (tmp_path / "marks").read_text() == "repos/made/up/statuses/abc123\n"


def test_a_gh_that_fails_is_said_and_names_none(tmp_path: Path) -> None:
    said, output = run_with_gh(tmp_path, _NO_GH)
    assert output == "by=\n"
    assert "::warning::" in said and "no route to GitHub" in said


def test_the_workflow_asks_only_on_the_first_run_of_a_pull_request_of_this_repo() -> (
    None
):
    # A run asked for again checks the pull request alone. A fork's branch
    # may share a name with a branch here that has one stacked on it.
    workflow = WORKFLOW.read_text(encoding="utf-8")
    asked = workflow.split("      - id: elsewhere\n")[1].split("      - ")[0]
    assert "github.event_name == 'pull_request' && github.run_attempt == 1\n" in asked
    assert (
        "&& github.event.pull_request.head.repo.full_name == github.repository\n"
        in asked
    )
    assert "scripts/checked_elsewhere.py\n" in asked
    assert '"$GITHUB_REPOSITORY" "$BASE" "$BRANCH" "$COMMIT"\n' in asked
    assert "BASE: ${{ github.event.pull_request.base.ref }}\n" in asked


def test_a_run_asked_for_again_sets_the_same_status_to_passed() -> None:
    workflow = WORKFLOW.read_text(encoding="utf-8")
    again = workflow.split("github.run_attempt > 1\n")[1].split("      - ")[0]
    assert '-f state=success -f context="checked by"\n' in again
    assert "statuses/$COMMIT" in again
