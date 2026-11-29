"""The `screen` commands: the screen's env and its files, kept under its own lock."""

import argparse
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.app.base_add import BaseParts, BaseRequest, add_base
from lamplighter.app.outside_file import add_outside
from lamplighter.app.screen_env import RunUv, make_env
from lamplighter.app.screen_python import RunPython
from lamplighter.app.server_check import check_server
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
    run_python: RunPython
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
    base = actions.add_parser("base", help="add a base the screen is trained from")
    base_steps = base.add_subparsers(dest="step", required=True)
    base_add = base_steps.add_parser("add", help="download, convert and check one")
    base_add.add_argument("name")
    base_add.add_argument("--repo", required=True)
    base_add.add_argument("--revision", required=True)
    check = actions.add_parser(
        "check-server", help="check a screen server's base and adapter, for its script"
    )
    for word in ("port", "weights", "adapter", "concurrency"):
        check.add_argument(word)


def screen_command(args: argparse.Namespace, parts: ScreenParts) -> int:
    """Run one `screen` command, holding the screen's lock, and give its exit code.

    The lock is held for the whole command, so two commands never share
    the training server's port or remove each other's files. A kill lets
    go of it with the process. `check-server` takes no lock: the start
    script runs it while the command that started the script holds it.
    """
    if args.action == "check-server":
        return _printed_failure(
            check_server(
                parts.home, args.port, args.weights, args.adapter, args.concurrency
            ),
            parts.errors,
        )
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
    if args.action == "base":
        return _base_added(args, parts)
    added = add_outside(args.file, parts.home / "outside")
    if isinstance(added, Failure):
        return _printed_failure(added, parts.errors)
    print(added, file=parts.out)
    return 0


def _base_added(args: argparse.Namespace, parts: ScreenParts) -> int:
    base_parts = BaseParts(
        home=parts.home,
        scripts=parts.repo / "models" / "screen",
        user_home=parts.user_home,
        run_python=parts.run_python,
    )
    added = add_base(BaseRequest(args.name, args.repo, args.revision), base_parts)
    if isinstance(added, Failure):
        return _printed_failure(added, parts.errors)
    print(added, file=parts.out)
    return 0


def _printed_failure(failure: Failure | None, errors: TextIO) -> int:
    if failure is None:
        return 0
    print(failure.message, file=errors)
    return 1
