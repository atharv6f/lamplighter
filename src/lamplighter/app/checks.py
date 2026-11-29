"""The `checks` command: list the checks, show one, add one, and plant one.

Each part gives the exit code: 0 when it did its job, 1 when it refused.
"""

import argparse
import os
from pathlib import Path

from lamplighter.adapters import shown
from lamplighter.adapters.script_check import (
    labels_of,
    measured_counts,
    measured_path,
    read_script,
    script_path,
)
from lamplighter.app.check_adding import add_check, plant_from
from lamplighter.app.check_parts import CheckParts
from lamplighter.app.check_plant import HASH_CHARS, counts_text, plant_check
from lamplighter.ports import is_check_name

_SUFFIX = ".sh"


def add_checks_parts(checks: argparse.ArgumentParser) -> None:
    """Add the actions of `lamplighter checks` to its parser."""
    actions = checks.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="list the checks and what their cases measured")
    show = actions.add_parser("show", help="print one check's script")
    show.add_argument("name")
    add = actions.add_parser("add", help="add a check from a file in the work folder")
    add.add_argument("name")
    add.add_argument("file", help="the script, a path in the work folder")
    plant = actions.add_parser("plant", help="run one check's planted cases")
    plant.add_argument("name")
    plant.add_argument(
        "--from",
        dest="source",
        metavar="FOLDER",
        help="first add the cases of this folder in the work folder",
    )


async def checks_command(parts: CheckParts, args: argparse.Namespace) -> int:
    """Run the action of `lamplighter checks` the arguments name."""
    if args.action == "list":
        return list_checks(parts)
    if not is_check_name(args.name):
        return parts.refuse(
            f"{shown(args.name)} is not a check's name: 1 to 40 of a-z, 0-9 and -."
        )
    if args.action == "show":
        return show_check(parts, args.name)
    if args.action == "add":
        return await add_check(parts, args.name, args.file)
    if args.source is not None:
        return await plant_from(parts, args.name, args.source)
    return await plant_check(parts, args.name)


def list_checks(parts: CheckParts) -> int:
    """Print each check in name order: its hash, its label and what it measured."""
    try:
        files = sorted(os.listdir(parts.checks_dir))
    except FileNotFoundError:
        files = []
    except OSError as error:
        return parts.refuse(f"{parts.checks_dir} could not be read: {error.strerror}.")
    names = [file.removesuffix(_SUFFIX) for file in files if file.endswith(_SUFFIX)]
    if not names:
        print(f"No checks in {parts.checks_dir}.", file=parts.out)
    for name in names:
        print(_check_line(parts.checks_dir, name), file=parts.out)
    return 0


def show_check(parts: CheckParts, name: str) -> int:
    """Print the check's script, each control character as an escape."""
    script = read_script(parts.checks_dir, name)
    if isinstance(script, str):
        return parts.refuse(script)
    print(shown(script.text), file=parts.out)
    return 0


def _check_line(checks_dir: Path, name: str) -> str:
    if not is_check_name(name):
        return (
            f"{shown(str(script_path(checks_dir, name)))} is left out: a check's"
            " name is 1 to 40 of a-z, 0-9 and -."
        )
    script = read_script(checks_dir, name)
    if isinstance(script, str):
        return script
    label = labels_of(script.text).strength
    counts = measured_counts(measured_path(checks_dir, name), script.hash)
    measured = "not measured" if counts is None else counts_text(counts)
    return f"{name} (hash {script.hash[:HASH_CHARS]}, labelled {label}): {measured}"
