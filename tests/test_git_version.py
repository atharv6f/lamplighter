"""The git a coding session runs: which versions hold the fix, by series."""

import asyncio
import stat
from pathlib import Path

import pytest

from lamplighter.adapters.git_workspace import git_problem
from lamplighter.adapters.git_workspace.git_version import version_problem


@pytest.mark.parametrize(
    "version",
    [
        "2.50.2",
        "2.50.9",
        "2.51.3",
        "2.52.1",
        "2.53.1",
        "2.54.1",
        "2.55.1",
        "2.56.1",
        "2.56.4",
        "2.57.0",
        "2.60.0",
        "3.0.0",
    ],
)
def test_a_fixed_release_will_do(version: str) -> None:
    assert version_problem(f"git version {version}\n") is None


def test_apples_name_after_a_fixed_release_will_do() -> None:
    assert version_problem("git version 2.50.2 (Apple Git-160)\n") is None


@pytest.mark.parametrize(
    "version",
    ["2.50.1", "2.51.0", "2.51.2", "2.52.0", "2.56.0", "2.49.9", "2.39.5", "1.9.0"],
)
def test_a_release_without_the_fix_is_refused_with_its_version(version: str) -> None:
    problem = version_problem(f"git version {version}\n")
    assert problem is not None
    assert problem.startswith(f"code.git is git {version}, which lacks the fix")


def test_apples_release_without_the_fix_is_refused() -> None:
    problem = version_problem("git version 2.50.1 (Apple Git-155)\n")
    assert problem is not None and "git 2.50.1" in problem


@pytest.mark.parametrize(
    "text",
    [
        "git version 2.57.0.rc1\n",
        "git version 2.57.0-rc1\n",
        "git version 2.57\n",
        "hub version 2.57.0\n",
        "",
        "git version 2.57.0\nand more\n",
    ],
)
def test_anything_but_a_plain_release_is_refused(text: str) -> None:
    problem = version_problem(text)
    assert problem is not None and "not a git version" in problem


def program(folder: Path, body: str) -> str:
    made = folder / "git"
    made.write_text(f"#!/bin/sh\n{body}\n")
    made.chmod(stat.S_IRWXU)
    return str(made)


def asked(git: str) -> str | None:
    return asyncio.run(git_problem(git))


def test_the_program_is_asked_for_its_version(tmp_path: Path) -> None:
    assert asked(program(tmp_path, 'echo "git version 2.57.1"')) is None
    old = program(tmp_path, 'echo "git version 2.51.2"')
    assert "git 2.51.2" in (asked(old) or "")


def test_the_program_is_run_with_its_own_environment(tmp_path: Path) -> None:
    # A PATH of yours could put another program first.
    script = 'echo "git version 2.57.1"; [ "$PATH" = "/usr/bin:/bin" ] || exit 3'
    assert asked(program(tmp_path, script)) is None


def test_a_program_that_fails_or_is_missing_is_refused(tmp_path: Path) -> None:
    assert asked(program(tmp_path, "exit 4")) == "code.git --version ended with 4."
    missing = asked(str(tmp_path / "no-such-git"))
    assert missing is not None
    assert missing.endswith("did not run. Install it with: brew install git")
