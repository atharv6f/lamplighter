"""A made-up home with repositories to name, and a settings file that names them."""

import dataclasses
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from lamplighter.app.code_settings import CodeSettings
from lamplighter.app.config import read_place
from lamplighter.app.link.wire_repos import RepoParts
from lamplighter.core import Held
from lamplighter.ports.owner_records import Repo
from tests.config_kit import settings_file
from tests.settings_text import GOOD

GIT = shutil.which("git") or "/usr/bin/git"
AUTHOR = "Made Up <made-up@example.com>"


class Home:
    """A made-up home folder: two repositories, a git, and the settings file."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.path = tmp_path / "home"
        monkeypatch.setenv("HOME", str(self.path))
        self.notes = self.repository("notes-app")
        self.shop = self.repository("shop")
        self.git = self._program("git")
        self.settings = settings_file(tmp_path, GOOD + self.code_text())

    def repository(self, name: str) -> Path:
        """Make a folder holding `.git` under `~/code`, and give it."""
        folder = self.path / "code" / name
        (folder / ".git").mkdir(parents=True)
        return folder

    def code_text(self, repos: str = "") -> str:
        """Give a `[code]` table naming `notes-app`, then `repos` after it."""
        return (
            f'\n[code]\ngit = "{self.git_path}"\nauthor = "{AUTHOR}"\n\n'
            "# The repository the notes are written in.\n"
            '[[code.repos]]\nname = "notes-app"\npath = "~/code/notes-app"\n'
            'test_command = ["make", "test"]\nprotected = ["tests"]\n'
            f"{repos}"
        )

    @property
    def git_path(self) -> str:
        """Give where the made-up git is."""
        return str(self.path / "bin" / "git")

    def parts(self) -> RepoParts:
        """Give the parts on the settings file, holding what it says now."""
        return RepoParts(self.settings, Held(self.code()))

    def code(self) -> CodeSettings:
        """Read the `[code]` table as the service reads it."""
        code = read_place(self.settings).code
        assert code is not None
        return code

    def _program(self, name: str) -> str:
        program = self.path / "bin" / name
        program.parent.mkdir(parents=True, exist_ok=True)
        program.write_text("#!/bin/sh\n")
        program.chmod(stat.S_IRWXU)
        return str(program)


def repo(name: str = "shop", **changed: object) -> Repo:
    """Give a repository the owner might save, changed by `changed`."""
    made = Repo(
        name=name,
        path=f"~/code/{name}",
        default_branch="main",
        test_command=("make", "check"),
        test_seconds=900,
    )
    return dataclasses.replace(made, **changed)


def git_repository(folder: Path, branch: str = "trunk") -> Path:
    """Make a real git repository at `folder`, with `branch` checked out."""
    folder.mkdir(parents=True)
    run_git(folder, "init", "-q", "-b", branch)
    return folder


def run_git(folder: Path, *args: str) -> None:
    """Run git in `folder`, as a test sets a repository up."""
    subprocess.run([GIT, "-C", str(folder), *args], check=True, capture_output=True)


def held_code(parts: RepoParts) -> CodeSettings:
    """Give the `[code]` the parts hold now."""
    assert parts.held is not None
    return parts.held.get()
