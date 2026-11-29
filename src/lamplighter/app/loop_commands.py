"""The `loop` commands about failure cases: list them, read one, tag them, and brief.

Each command reads the two ledgers and the bench's trials, and writes at
most one row of the rollout ledger. None calls a model.
"""

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.app.bench_cases import FoundCase, bench_cases
from lamplighter.app.bench_parts import task_view
from lamplighter.core import kept_from_proposer, packet
from lamplighter.ports import (
    BenchJobs,
    Clock,
    ExperimentLedger,
    Failure,
    IdSource,
    RolloutLedger,
    RolloutRow,
    SourceBody,
    SourceRow,
    TagBody,
    TagRow,
    utc_text,
)


@dataclass(frozen=True, slots=True)
class LoopParts:
    """What the `loop` commands use.

    `bench_ledger` and `jobs` are the bench's, where the trials of its
    run sets are. `root` is the checkout, whose task set says which tasks
    are held out. `revision` is the code's revision, saved on each row.
    """

    rollout: RolloutLedger
    bench_ledger: ExperimentLedger
    jobs: BenchJobs
    root: Path
    clock: Clock
    ids: IdSource
    revision: str
    out: TextIO
    errors: TextIO

    def refuse(self, message: str) -> int:
        """Print why the command stops, and give its exit code."""
        print(message, file=self.errors)
        return 1


@dataclass(frozen=True, slots=True)
class _Known:
    rows: Sequence[RolloutRow]
    cases: list[FoundCase]
    tasks: frozenset[str]


def add_loop_parts(loop: argparse.ArgumentParser) -> None:
    """Add the parts of `loop` to its parser."""
    parts = loop.add_subparsers(dest="action", required=True)
    failures = parts.add_parser("failures", help="list the failure cases")
    failures.add_argument("--type")
    failures.add_argument("--untagged", action="store_true")
    failures.add_argument("--config", dest="config_id", metavar="ID")
    case = parts.add_parser(
        "case", help="print a case's packet, what the proposer is shown of it"
    )
    case.add_argument("case")
    tag = parts.add_parser("tag", help="give a case a failure type")
    tag.add_argument("case")
    tag.add_argument("type")
    source = parts.add_parser("source", help="record the cases a task was made from")
    source.add_argument("task")
    source.add_argument("cases", nargs="+")
    brief = parts.add_parser("brief", help="print a type's cases, to write tasks from")
    brief.add_argument("type")


async def loop_command(args: argparse.Namespace, parts: LoopParts) -> int:
    """Run the part of `loop` the command line names, and give its exit code."""
    match args.action:
        case "failures":
            return await list_failures(parts, args.type, args.untagged, args.config_id)
        case "case":
            return await show_case(parts, args.case)
        case "tag":
            return await tag_case(parts, args.case, args.type)
        case "source":
            return await record_source(parts, args.task, args.cases)
        case _:
            return await brief_type(parts, args.type)


async def list_failures(
    parts: LoopParts, failure_type: str | None, untagged: bool, config: str | None
) -> int:
    """Print one line per case, newest first: id, source, date, config, type, marks.

    `config` keeps the cases whose config's whole id starts with it, so
    the start a line shows, or more of the id, or all of it, is enough.
    """
    known = await _known(parts)
    if isinstance(known, str):
        return parts.refuse(known)
    for found in known.cases:
        case = found.case
        if failure_type is not None and case.failure_type != failure_type:
            continue
        if untagged and case.failure_type is not None:
            continue
        if config is not None and not found.config_id.startswith(config):
            continue
        marks = [
            mark
            for mark, on in (
                ("private", case.private),
                ("from outside", case.from_outside),
                ("held-out source", case.held_out_source),
            )
            if on
        ]
        line = [case.case, case.source, case.when, case.config, case.failure_type]
        print(
            "  ".join([*(word or "untagged" for word in line), *marks]), file=parts.out
        )
    return 0


async def show_case(parts: LoopParts, case_id: str) -> int:
    """Print the case's packet, laid out to read, or why the proposer never sees it.

    The proposer is given the same packet in its compact form.
    """
    known = await _known(parts)
    if isinstance(known, str):
        return parts.refuse(known)
    found = _case(known, case_id)
    if found is None:
        return parts.refuse(f"There is no failure case {case_id[:64]!r}.")
    kept = kept_from_proposer(found.case)
    if kept is not None:
        print(f"The proposer never sees this case: it is a {kept}.", file=parts.out)
        return 0
    _print_packet(parts, found)
    return 0


async def tag_case(parts: LoopParts, case_id: str, failure_type: str) -> int:
    """Give a case a failure type, in one `tag` row. A later tag takes its place."""
    known = await _known(parts)
    if isinstance(known, str):
        return parts.refuse(known)
    if _case(known, case_id) is None:
        return parts.refuse(f"There is no failure case {case_id[:64]!r}.")
    row = TagRow(
        kind="tag",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="command",
        code_revision=parts.revision,
        body=TagBody(case=case_id, candidate=None, failure_type=failure_type),
    )
    failed = await parts.rollout.append(row)
    if failed is not None:
        return parts.refuse(failed.message)
    print(f"Case {case_id} is of the type {failure_type}.", file=parts.out)
    return 0


async def record_source(parts: LoopParts, task: str, case_ids: Sequence[str]) -> int:
    """Record the cases a bench task was made from, in one `source` row.

    A case a held-out task was made from is kept from the proposer from
    then on, so the proposer never learns what a held-out task tests.
    """
    known = await _known(parts)
    if isinstance(known, str):
        return parts.refuse(known)
    if task not in known.tasks:
        return parts.refuse(f"There is no bench task named {task[:64]!r}.")
    missing = next((case for case in case_ids if _case(known, case) is None), None)
    if missing is not None:
        return parts.refuse(f"There is no failure case {missing[:64]!r}.")
    row = SourceRow(
        kind="source",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="command",
        code_revision=parts.revision,
        body=SourceBody(task=task, cases=tuple(case_ids)),
    )
    failed = await parts.rollout.append(row)
    if failed is not None:
        return parts.refuse(failed.message)
    print(f"The task {task} was made from {len(case_ids)} cases.", file=parts.out)
    return 0


async def brief_type(parts: LoopParts, failure_type: str) -> int:
    """Print the packets of a type's cases that no task was made from yet.

    A case the proposer may never see is left out, so a task written from
    the brief holds nothing it should not.
    """
    known = await _known(parts)
    if isinstance(known, str):
        return parts.refuse(known)
    sourced = {
        case
        for row in known.rows
        if isinstance(row, SourceRow)
        for case in row.body.cases
    }
    chosen = [
        found
        for found in known.cases
        if found.case.failure_type == failure_type
        and found.case.case not in sourced
        # The same gate as `loop case`. A held-out source is already left
        # out as sourced, but the brief does not lean on how that is counted.
        and kept_from_proposer(found.case) is None
    ]
    if not chosen:
        return parts.refuse(f"No case of the type {failure_type[:64]!r} is left.")
    for found in chosen:
        _print_packet(parts, found)
    return 0


async def _known(parts: LoopParts) -> _Known | str:
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return rows.message
    ledger = await parts.bench_ledger.rows()
    if isinstance(ledger, Failure):
        return ledger.message
    view = task_view(parts.root)
    if isinstance(view, Failure):
        return view.message
    if view.split is None:
        return view.faults[0]
    held_out = [task for task in view.groups if view.side(task) == "held_out"]
    cases = await bench_cases(ledger, parts.jobs, rows, held_out)
    if isinstance(cases, Failure):
        return cases.message
    return _Known(rows, cases, frozenset(view.groups))


def _case(known: _Known, case_id: str) -> FoundCase | None:
    return next((found for found in known.cases if found.case.case == case_id), None)


def _print_packet(parts: LoopParts, found: FoundCase) -> None:
    made = packet(found.case, found.events, found.check_output)
    print(json.dumps(made, indent=2, ensure_ascii=False), file=parts.out)
