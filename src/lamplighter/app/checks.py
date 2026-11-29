"""The `checks` command: list the checks, show one, and run its planted cases.

Each part gives the exit code: 0 when it did its job, 1 when it refused.
"""

import argparse
import os
import shutil
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.adapters import shown
from lamplighter.adapters.script_check import (
    Counts,
    Script,
    labels_of,
    measured_counts,
    measured_path,
    read_script,
    remove_folder,
    script_path,
    script_ran,
    write_measured,
)
from lamplighter.app.code_revision import code_revision
from lamplighter.app.planted_cases import Case, planted_folder, read_cases
from lamplighter.app.single_instance import lock_store
from lamplighter.core import wilson_text
from lamplighter.ports import (
    LEAST_RIGHT_CASES,
    LEAST_WRONG_CASES,
    Check,
    CheckRef,
    Clock,
    ExperimentLedger,
    IdSource,
    PlantedBody,
    PlantedCase,
    PlantedRow,
    Strength,
    is_check_name,
    utc_text,
)

STOP_THE_SERVICE = "Stop the service first: lamplighter service stop service."
_SUFFIX = ".sh"
_HASH_CHARS = 12


@dataclass(frozen=True, slots=True)
class CheckParts:
    """What the checks command is built from. A test gives its own.

    `checks_dir` is the store's checks folder, and `scratch_dir` the root
    under which each planted case's work folder is copied. `check_in`
    gives a check whose commands run in the work folder it is given.
    `root` is the checkout, whose commit a ledger row names.
    """

    checks_dir: Path
    store_dir: Path
    scratch_dir: Path
    check_in: Callable[[str], Check]
    ledger: ExperimentLedger
    clock: Clock
    ids: IdSource
    root: Path
    out: TextIO
    errors: TextIO

    def refuse(self, message: str) -> int:
        """Print why the command stops, and give its exit code."""
        print(message, file=self.errors)
        return 1


def add_checks_parts(checks: argparse.ArgumentParser) -> None:
    """Add the actions of `lamplighter checks` to its parser."""
    actions = checks.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="list the checks and what their cases measured")
    show = actions.add_parser("show", help="print one check's script")
    show.add_argument("name")
    plant = actions.add_parser("plant", help="run one check's planted cases")
    plant.add_argument("name")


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


async def plant_check(parts: CheckParts, name: str) -> int:
    """Run every planted case of the check, then add a ledger row and its counts.

    It holds the store's lock while it runs, as it writes in the store.
    """
    script = read_script(parts.checks_dir, name)
    if isinstance(script, str):
        return parts.refuse(script)
    cases = read_cases(planted_folder(parts.checks_dir, name))
    if isinstance(cases, str):
        return parts.refuse(cases)
    wrong = sum(case.expect == "wrong" for case in cases)
    if wrong < LEAST_WRONG_CASES or len(cases) - wrong < LEAST_RIGHT_CASES:
        return parts.refuse(
            f"A check needs at least {LEAST_WRONG_CASES} wrong cases and"
            f" {LEAST_RIGHT_CASES} right ones. {name} has {wrong}"
            f" and {len(cases) - wrong}."
        )
    held = lock_store(parts.store_dir)
    if held is None:
        return parts.refuse(STOP_THE_SERVICE)
    try:
        return await _planted(parts, name, script, cases)
    finally:
        os.close(held)


async def _planted(
    parts: CheckParts, name: str, script: Script, cases: tuple[Case, ...]
) -> int:
    ref = CheckRef(name=name, hash=script.hash)
    ran: list[PlantedCase] = []
    for case in cases:
        outcome = await _run_case(parts, ref, case)
        if isinstance(outcome, str):
            return parts.refuse(outcome)
        ran.append(outcome)
    body = _body(ref, labels_of(script.text).strength, tuple(ran))
    row = PlantedRow(
        kind="planted",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        experiment="",
        config_ids=(),
        code_revision=code_revision(parts.root),
        body=body,
    )
    failed = await parts.ledger.append(row)
    if failed is not None:
        return parts.refuse(failed.message)
    try:
        write_measured(measured_path(parts.checks_dir, name), body, row.row_id)
    except OSError as error:
        return parts.refuse(
            f"The ledger has row {row.row_id}, but the measured file could not"
            f" be written: {error.strerror}. Plant the check again."
        )
    counts = Counts(body.wrong, body.caught, body.right, body.passed)
    line = f"{name} (hash {script.hash[:_HASH_CHARS]}): {_counts_text(counts)}"
    print(line, file=parts.out)
    missed = [case.case for case in ran if not _right_answer(case)]
    if missed:
        print(f"Missed: {', '.join(missed)}", file=parts.out)
    return 0


async def _run_case(parts: CheckParts, ref: CheckRef, case: Case) -> PlantedCase | str:
    """Run the check on a copy of the case's work folder, removed after.

    Gives why the case was not judged when the check's script did not run.
    """
    copy = parts.scratch_dir / parts.ids.new_id()
    try:
        parts.scratch_dir.mkdir(mode=stat.S_IRWXU, parents=True, exist_ok=True)
        # A link is copied as a link, so nothing outside the case comes in.
        shutil.copytree(case.work, copy, symlinks=True)
    except OSError as error:
        remove_folder(copy, "A planted case's copy")
        return f"The case {case.name} could not be copied: {error}."
    try:
        verdict = await parts.check_in(str(copy)).run(ref, case.result)
    finally:
        remove_folder(copy, "A planted case's copy")
    # Unknown is a miss only for a script that ran: counts of a check that
    # never ran would say nothing of these bytes.
    if not script_ran(verdict):
        return f"The case {case.name} was not judged: {verdict.evidence[0].text}"
    return PlantedCase(case=case.name, expect=case.expect, outcome=verdict.outcome)


def _body(
    ref: CheckRef, label: Strength, cases: tuple[PlantedCase, ...]
) -> PlantedBody:
    wrong = [case for case in cases if case.expect == "wrong"]
    right = [case for case in cases if case.expect == "right"]
    return PlantedBody(
        check=ref.name,
        check_hash=ref.hash,
        label=label,
        cases=cases,
        wrong=len(wrong),
        caught=sum(_right_answer(case) for case in wrong),
        right=len(right),
        passed=sum(_right_answer(case) for case in right),
    )


def _right_answer(case: PlantedCase) -> bool:
    """Say whether the check failed a wrong case or passed a right one."""
    return case.outcome == ("fail" if case.expect == "wrong" else "pass")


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
    measured = "not measured" if counts is None else _counts_text(counts)
    return f"{name} (hash {script.hash[:_HASH_CHARS]}, labelled {label}): {measured}"


def _counts_text(counts: Counts) -> str:
    return (
        f"caught {counts.caught} of {counts.wrong} wrong cases,"
        f" {wilson_text(counts.caught, counts.wrong)}; passed {counts.passed}"
        f" of {counts.right} right cases."
    )
