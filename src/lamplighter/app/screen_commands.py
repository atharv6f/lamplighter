"""The `screen` commands: the screen's env and its files, kept under its own lock."""

import argparse
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.app.outside_file import add_outside
from lamplighter.app.screen_env import RunUv, make_env
from lamplighter.app.single_instance import lock_store
from lamplighter.ports import Failure

BUSY = "Another screen command is running."


@dataclass(frozen=True, slots=True)
class ScreenParts:
    """What the `screen` commands work with.

    `home` is the screen's folder, with `~` written out, and `user_home`
    your home folder. `repo` is the checkout, which holds the env's lock.
    `path` is the search path uv is run with.
    """

    home: Path
    user_home: str
    repo: Path
    path: str
    run_uv: RunUv
    out: TextIO
    errors: TextIO


def add_screen_parts(screen: argparse.ArgumentParser) -> None:
    """Add the `screen` commands' words to the parser."""
    actions = screen.add_subparsers(dest="action", required=True)
    actions.add_parser("env", help="make the screen's Python from the lock")
    outside = actions.add_parser("outside", help="keep the outside set's file")
    steps = outside.add_subparsers(dest="step", required=True)
    added = steps.add_parser("add", help="copy the file in, named by its hash")
    added.add_argument("file", type=Path)


def screen_command(args: argparse.Namespace, parts: ScreenParts) -> int:
    """Run one `screen` command, holding the screen's lock, and give its exit code.

    The lock is held for the whole command, so two commands never share
    the training server's port or remove each other's files. A kill lets
    go of it with the process.
    """
    held = lock_store(parts.home)
    if held is None:
        print(BUSY, file=parts.errors)
        return 1
    try:
        return _locked_command(args, parts)
    finally:
        os.close(held)


def _locked_command(args: argparse.Namespace, parts: ScreenParts) -> int:
    if args.action == "env":
        return make_env(
            parts.repo / "models" / "screen",
            parts.home / "env",
            parts.user_home,
            parts.path,
            parts.run_uv,
        )
    added = add_outside(args.file, parts.home / "outside")
    if isinstance(added, Failure):
        print(added.message, file=parts.errors)
        return 1
    print(added, file=parts.out)
    return 0
