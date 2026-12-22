"""Checks that the git a coding session runs holds the fix for a known flaw."""

import re

from lamplighter.adapters.own_process import run_own
from lamplighter.ports import Failure

# The first release of each series with the fix for a recursive clone
# through a gitfile replaced by a link. Each series is its own line of
# fixes, so 2.51.0 to 2.51.2 lack it though they are newer than 2.50.2.
_FIXED = {50: 2, 51: 3, 52: 1, 53: 1, 54: 1, 55: 1, 56: 1}
# The first series that was fixed from its start.
_FIXED_FROM = 57
# Apple's build of git adds its own name after the version.
_VERSION = re.compile(r"git version (\d+)\.(\d+)\.(\d+)(?: \(Apple Git-\d+\))?\n?")
_WANTED = "2.50.2, 2.51.3, 2.52.1, 2.53.1, 2.54.1, 2.55.1, 2.56.1, or any 2.57 or later"
_MOST_SECONDS = 10


def version_problem(text: str) -> str | None:
    """Say what is wrong with the output of `git --version`, or None when it will do.

    Pure. Anything that is not a plain release, such as a release
    candidate, is refused, since only a release is known to hold the fix.
    """
    found = _VERSION.fullmatch(text)
    if found is None:
        return f"code.git gave {text.strip()[:80]!r}, not a git version: use {_WANTED}."
    major, minor, patch = (int(part) for part in found.groups())
    fixed = _FIXED.get(minor)
    if major > 2 or (major == 2 and minor >= _FIXED_FROM):
        return None
    if major == 2 and fixed is not None and patch >= fixed:
        return None
    return (
        f"code.git is git {major}.{minor}.{patch}, which lacks the fix for a"
        f" recursive clone through a gitfile replaced by a link: use {_WANTED}."
    )


async def git_problem(git: str) -> str | None:
    """Run `git --version` and say what is wrong with it, or None when it will do."""
    # Its own environment, so no setting of yours changes what it says.
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
    ran = await run_own(
        [git, "--version"], env, _MOST_SECONDS, "code.git", source="GitWorkspace"
    )
    if isinstance(ran, Failure):
        return (
            f"Working in a repository needs git, and {git} did not run."
            " Install it with: brew install git"
        )
    if ran.code != 0:
        return f"code.git --version ended with {ran.code}."
    return version_problem(ran.out.decode("utf-8", "replace"))
