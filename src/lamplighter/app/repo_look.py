"""Looks at a folder you chose and says what a repository there would be.

It runs git by the full path the settings give, only to read: optional
locks are off, and nothing of this process's own that points git
elsewhere, such as GIT_DIR, is passed on. Nothing in the folder changes.
"""

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from lamplighter.app.code_settings import REPO_DEFAULTS, is_github, is_remote
from lamplighter.ports.owner_records import Repo

# How long one git command may take. Each reads a few small files.
_GIT_SECONDS = 10
# A repository's name in the settings: small letters, digits and `-`.
_NOT_IN_NAME = re.compile(r"[^a-z0-9-]+")
_MOST_NAME = 40


@dataclass(frozen=True, slots=True)
class Looked:
    """What a look found: the repository, or None, and why it cannot be used."""

    repo: Repo | None
    problem: str | None


def look_at(git: str, folder: Path) -> Looked:
    """Say what a repository at `folder` would be, read with the git at `git`.

    The folder must be the top of a repository. Its default branch is the
    one `origin` names, else the branch checked out, else `main`. Its remote
    is `origin`'s address, kept only when a push may go there, and its name
    on GitHub is read from that address. The test command is left for you.
    """
    if not folder.is_dir():
        return Looked(None, f"{folder} is not a folder.")
    if not (Path(git).is_absolute() and os.access(git, os.X_OK)):
        return Looked(None, f"git is not at {git}, where the settings say it is.")
    top = _git(git, folder, "rev-parse", "--show-toplevel")
    if top is None:
        return Looked(None, f"{folder} is not a git repository.")
    if Path(top).resolve() != folder.resolve():
        return Looked(
            None, f"{folder} is inside the repository at {top}. Choose that folder."
        )
    remote = _git(git, folder, "remote", "get-url", "origin")
    pushable = remote if remote is not None and is_remote(remote) else None
    repo = Repo(
        name=_name(folder),
        path=str(folder),
        default_branch=_default_branch(git, folder),
        remote=pushable,
        github=_github_name(pushable),
        test_command=(),
        test_seconds=REPO_DEFAULTS["test_seconds"],
    )
    return Looked(repo, _problem(remote, pushable))


def _problem(remote: str | None, pushable: str | None) -> str | None:
    if remote is None:
        return "It has no remote named origin, so a copy cannot push or be reviewed."
    if pushable is None:
        return (
            "Its remote origin is not an https address with no user, so a copy"
            " cannot push. Give an https address to push to."
        )
    return None


def _default_branch(git: str, folder: Path) -> str:
    named = _git(git, folder, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if named is not None and named.startswith("origin/"):
        return named.removeprefix("origin/")
    checked_out = _git(git, folder, "symbolic-ref", "--short", "HEAD")
    return checked_out if checked_out else "main"


def _github_name(remote: str | None) -> str | None:
    # Only an address on github.com names a repository there.
    if remote is None:
        return None
    parts = urlsplit(remote)
    if parts.hostname != "github.com":
        return None
    name = parts.path.strip("/").removesuffix(".git")
    return name if is_github(name) else None


def _name(folder: Path) -> str:
    # The folder's own name, written as the settings take a name. One that
    # still does not fit is refused when you save it, with the reason.
    return _NOT_IN_NAME.sub("-", folder.name.lower()).strip("-")[:_MOST_NAME]


def _git(git: str, folder: Path, *args: str) -> str | None:
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        done = subprocess.run(
            [git, "-C", str(folder), *args],
            env=env,
            capture_output=True,
            timeout=_GIT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8", errors="replace").strip()
