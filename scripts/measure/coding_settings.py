"""Writes a measurement's own settings with `[code]`, its one repository this checkout.

The store, the tool folders and the copies' folder all lie in one new
folder of your home folder, removed after. The checkout is copied, never
written, by the workspace; a measurement that needs more of it says so.
The home folder is used, not the temporary folder, since a copy's wall
needs its marker under a folder every wall closes to reads.
"""

import os
import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from lamplighter.adapters.remove_tree import remove_tree
from lamplighter.app.config import Config, load_config
from scripts.measure.own_settings import REPO_ROOT, Own, own_settings, replaced_once

REPO = "lamplighter"
# The suite's default run, with no tracebacks and a summary line for each
# failure and error, so the ids of the failed tests are in the tail the
# tests runner keeps. Four at once took 77 minutes on an 18-core Mac, past
# `[code]`'s most of an hour, so it runs one worker a core, and an idle
# worker takes tests queued on a busy one, since a few tests run for minutes.
TEST_COMMAND = (
    "uv",
    "run",
    "--frozen",
    "pytest",
    "-q",
    "-n",
    "auto",
    "--dist",
    "worksteal",
    "-p",
    "no:cacheprovider",
    "--tb=no",
    "-rfE",
)
# The most time `[code]` lets one run of the tests take.
TEST_SECONDS = 3_600
# A coding run's seconds count its model's turns and its tools together, and
# a tests call also exports and syncs before the suite starts, so a run may
# take half an hour past the suite's cap, else the run's own limit would cut
# the suite short before `TEST_SECONDS`.
RUN_SECONDS = TEST_SECONDS + 1_800
# A coding run's limits, in place of the measurement's for any run.
_LONGER_RUNS = (
    ("run_dollars = 1.0", "run_dollars = 3.0"),
    ("run_seconds = 1_200", f"run_seconds = {RUN_SECONDS}"),
    ("run_steps = 40", "run_steps = 80"),
)
REMOTE = "https://github.com/atharv6f/lamplighter.git"
GITHUB = "atharv6f/lamplighter"


def code_table(copies: Path, author: str | None) -> str:
    """Give `[code]`: the copies in `copies`, and this checkout as `lamplighter`.

    `author` is the line a push's commit is made by, or None for a
    measurement that pushes nothing, whose repository then has no remote.
    """
    command = ", ".join(f'"{word}"' for word in TEST_COMMAND)
    lines = ["", "[code]", f'dir = "{copies}"']
    if author is not None:
        lines.append(f'author = "{author}"')
    lines += [
        "",
        "[[code.repos]]",
        f'name = "{REPO}"',
        f'path = "{REPO_ROOT.resolve()}"',
        'default_branch = "main"',
        f"test_command = [{command}]",
        f"test_seconds = {TEST_SECONDS}",
        'env = "uv"',
        "loopback = true",
        'record = ["src"]',
    ]
    if author is not None:
        lines += [f'remote = "{REMOTE}"', f'github = "{GITHUB}"']
    return "\n".join(lines) + "\n"


@contextmanager
def measure_folder(name: str) -> Generator[Own]:
    """Make the measurement's folder, its settings and copies' folder; remove it after.

    The folder is made first and alone, so a name already taken stops the
    measurement before anything of another's could be removed.
    """
    home = Path(os.path.realpath(Path.home()))
    root = home / f"lamplighter-{name}-{os.getpid()}"
    root.mkdir()
    try:
        own = own_settings(root)
        (root / "copies").mkdir(mode=0o700)
        yield own
    finally:
        # A copy left behind holds locked files, which a plain removal stops at.
        if not remove_tree(str(root)):
            print(f"The folder {root} could not be removed.", file=sys.stderr)


def with_longer_runs(text: str) -> str:
    """Give the measurement's settings `text` with a coding run's limits."""
    for line, new in _LONGER_RUNS:
        text = replaced_once(text, f"\n{line}\n", f"\n{new}\n")
    return text


@contextmanager
def coding_settings(name: str, author: str | None) -> Generator[tuple[Own, Config]]:
    """Make the folder, write the settings with `[code]`, and give them read."""
    with measure_folder(name) as own:
        text = own.settings.read_text()
        table = code_table(own.root / "copies", author)
        own.settings.write_text(with_longer_runs(text) + table)
        yield own, load_config(own.settings)


def checkout_problem() -> str | None:
    """Say why this checkout cannot be the measured repository, or None.

    Copies are made from its `main`, so uncommitted work would not be
    measured, and a checkout off `main` would measure another revision.
    """

    def git(*words: str) -> str:
        line = ["git", "-C", str(REPO_ROOT), *words]
        return subprocess.run(line, capture_output=True, text=True, check=True).stdout

    if git("status", "--porcelain").strip():
        return "the checkout has uncommitted changes"
    if git("rev-parse", "HEAD") != git("rev-parse", "main"):
        return "the checkout is not at its main branch"
    return None
