"""The `loop` commands: the failure cases, a candidate's way, and going back.

Each command writes at most one row of the rollout ledger, but `try`,
which may add `gate_passed` after the bench's rows. Only `propose` calls
a model, and only `try` runs the bench. Each first does the writes into
your folder that the last row making a config active still owes.
"""

import argparse
import json
from collections.abc import Sequence

from lamplighter.app.bench_cases import FoundCase
from lamplighter.app.candidate_screen import candidate_screen, how_far
from lamplighter.app.loop_draft import try_draft
from lamplighter.app.loop_parts import Known, LoopParts, read_known, write_folder
from lamplighter.app.loop_promote import promote
from lamplighter.app.loop_propose import propose, show_request
from lamplighter.app.loop_revert import revert
from lamplighter.app.loop_try import (
    SHOWN,
    candidate_type,
    named_candidate,
    try_candidate,
)
from lamplighter.core import PROPOSED_SURFACES, kept_from_proposer, packet
from lamplighter.ports import (
    Approval,
    CandidateRow,
    Failure,
    MoveRow,
    SourceBody,
    SourceRow,
    TagBody,
    TagRow,
    WithdrawnMove,
    rollout_state,
    utc_text,
)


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
    proposal = parts.add_parser(
        "propose", help="ask a model for one change, made from a type's cases"
    )
    proposal.add_argument("type")
    proposal.add_argument("--surface", required=True, choices=PROPOSED_SURFACES)
    proposal.add_argument("--target", required=True)
    request = parts.add_parser(
        "request", help="print the request propose would send, and send nothing"
    )
    request.add_argument("type")
    request.add_argument("--surface", required=True, choices=PROPOSED_SURFACES)
    request.add_argument("--target", required=True)
    attempt = parts.add_parser(
        "try", help="put a candidate, or your draft, through the gate"
    )
    attempt.add_argument("candidate", nargs="?")
    attempt.add_argument(
        "--draft", action="store_true", help="make your draft a candidate first"
    )
    attempt.add_argument(
        "--type", dest="failure_type", help="the failure type your draft is for"
    )
    attempt.add_argument("--reason", help="why your draft should do better")
    parts.add_parser("withdraw", help="take the candidate in rollout off your jobs")
    back = parts.add_parser(
        "revert", help="make the config in use before this one active again"
    )
    back.add_argument("--to", dest="config_id", metavar="ID")
    retype = parts.add_parser("retype", help="give an agent's skill a failure type")
    retype.add_argument("candidate")
    retype.add_argument("type")
    parts.add_parser("list", help="list every candidate and how far it got")
    shown = parts.add_parser("show", help="print a candidate's change and how it did")
    shown.add_argument("candidate")
    promotion = parts.add_parser(
        "promote", help="put a candidate in use, after its screen and your yes"
    )
    promotion.add_argument("candidate")
    how = promotion.add_mutually_exclusive_group()
    how.add_argument(
        "--override",
        action="store_true",
        help="promote it at any stage, or not in rollout, with --reason",
    )
    how.add_argument(
        "--unmeasured",
        action="store_true",
        help="promote an agent's skill that has no bench tasks of its kind",
    )
    promotion.add_argument("--reason", help="why you promote it with --override")


async def loop_command(args: argparse.Namespace, parts: LoopParts) -> int:
    """Run the part of `loop` the command line names, and give its exit code."""
    failed = await write_folder(parts)
    if failed is not None:
        return parts.refuse(failed.message)
    if args.action in _CANDIDATE_ACTIONS:
        return await _candidate_action(args, parts)
    match args.action:
        case "failures":
            return await list_failures(parts, args.type, args.untagged, args.config_id)
        case "case":
            return await show_case(parts, args.case)
        case "tag":
            return await tag_case(parts, args.case, args.type)
        case "source":
            return await record_source(parts, args.task, args.cases)
        case "request":
            return await show_request(parts, args.type, args.surface, args.target)
        case _:
            return await brief_type(parts, args.type)


# The parts that make or move a candidate, or the config in use.
_CANDIDATE_ACTIONS = (
    "propose",
    "retype",
    "try",
    "list",
    "show",
    "promote",
    "withdraw",
    "revert",
)


async def _candidate_action(args: argparse.Namespace, parts: LoopParts) -> int:
    match args.action:
        case "propose":
            return await propose(parts, args.type, args.surface, args.target)
        case "retype":
            return await retype_candidate(parts, args.candidate, args.type)
        case "try":
            return await _try(parts, args)
        case "list":
            return await list_candidates(parts)
        case "show":
            return await show_candidate(parts, args.candidate)
        case "promote":
            return await _promote(parts, args)
        case "withdraw":
            return await withdraw(parts)
        case "revert":
            return await revert(parts, args.config_id)
        case _:
            # The parser lets in only the actions above.
            raise AssertionError(args.action)


async def _promote(parts: LoopParts, args: argparse.Namespace) -> int:
    # A reason belongs to an override, and an override needs one.
    if args.override != (args.reason is not None):
        return parts.refuse("Give --override with --reason, and --reason only with it.")
    return await promote(parts, args.candidate, args.reason, args.unmeasured)


async def list_failures(
    parts: LoopParts, failure_type: str | None, untagged: bool, config: str | None
) -> int:
    """Print one line per case, newest first: id, source, date, config, type, marks.

    `config` keeps the cases whose config's whole id starts with it, so
    the start a line shows, or more of the id, or all of it, is enough.
    """
    known = await read_known(parts)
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
                ("kept on this Mac", case.kept_here),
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
    known = await read_known(parts)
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
    known = await read_known(parts)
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


async def retype_candidate(parts: LoopParts, named: str, failure_type: str) -> int:
    """Give an agent's skill a failure type, in one `tag` row that names it.

    The type lets `loop try` put it through the gate. A later tag takes its
    place. Any other candidate was made for its type, and keeps it.
    """
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    found = named_candidate(rows, named)
    if isinstance(found, str):
        return parts.refuse(found)
    shown = found.body.candidate[:SHOWN]
    if found.body.proposer.kind != "agent":
        return parts.refuse(
            f"{shown} was made for the type {found.body.failure_type}. Only an"
            " agent's skill is given a type."
        )
    row = TagRow(
        kind="tag",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="command",
        code_revision=parts.revision,
        body=TagBody(
            case=None, candidate=found.body.candidate, failure_type=failure_type
        ),
    )
    failed = await parts.rollout.append(row)
    if failed is not None:
        return parts.refuse(failed.message)
    print(f"Candidate {shown} is of the type {failure_type}.", file=parts.out)
    return 0


async def record_source(parts: LoopParts, task: str, case_ids: Sequence[str]) -> int:
    """Record the cases a bench task was made from, in one `source` row.

    A case a held-out task was made from is kept from the proposer from
    then on, so the proposer never learns what a held-out task tests.
    """
    known = await read_known(parts)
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
    known = await read_known(parts)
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


async def withdraw(parts: LoopParts) -> int:
    """Take the candidate in rollout off your jobs, in one `withdrawn` row.

    It asks nothing, since it only takes a candidate out of use. The
    ledger refuses it when the rollout ended since the rows were read.
    """
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    rollout = rollout_state(rows).rollout
    if rollout is None:
        return parts.refuse("No candidate is in rollout.")
    row = MoveRow(
        kind="move",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="command",
        code_revision=parts.revision,
        body=WithdrawnMove(
            stage="withdrawn",
            candidate=rollout.candidate,
            approved_by=Approval(kind="you", rule=None),
            why="you",
        ),
    )
    failed = await parts.rollout.append(row)
    if failed is not None:
        return parts.refuse(failed.message)
    print(
        f"Candidate {rollout.candidate[:SHOWN]} was taken off your jobs, at"
        f" {rollout.stage}.",
        file=parts.out,
    )
    return 0


async def list_candidates(parts: LoopParts) -> int:
    """Print one line per candidate, oldest first: id, type, surface, target, by whom.

    Each line ends with how far it got. A candidate's type is its latest
    tag's, when it was given one, or its own.
    """
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    for row in rows:
        if not isinstance(row, CandidateRow):
            continue
        body = row.body
        failure_type = candidate_type(rows, row) or "untyped"
        print(
            "  ".join(
                [
                    body.candidate[:SHOWN],
                    failure_type,
                    body.surface,
                    body.target,
                    body.proposer.kind,
                    how_far(rows, body.candidate),
                ]
            ),
            file=parts.out,
        )
    return 0


async def show_candidate(parts: LoopParts, named: str) -> int:
    """Print a candidate's screen: what `loop promote` shows before it asks."""
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    found = named_candidate(rows, named)
    if isinstance(found, str):
        return parts.refuse(found)
    screen = await candidate_screen(parts, rows, found)
    if isinstance(screen, Failure):
        return parts.refuse(screen.message)
    print(screen, end="", file=parts.out)
    return 0


def _case(known: Known, case_id: str) -> FoundCase | None:
    return next((found for found in known.cases if found.case.case == case_id), None)


def _print_packet(parts: LoopParts, found: FoundCase) -> None:
    made = packet(found.case, found.events, found.check_output, found.rules)
    print(json.dumps(made, indent=2, ensure_ascii=False), file=parts.out)


async def _try(parts: LoopParts, args: argparse.Namespace) -> int:
    # Either a candidate by its id, or your draft with what it is for.
    drafted = (args.failure_type, args.reason)
    if args.draft and args.candidate is None and None not in drafted:
        return await try_draft(parts, args.failure_type, args.reason)
    if not args.draft and args.candidate is not None and drafted == (None, None):
        return await try_candidate(parts, args.candidate)
    return parts.refuse(
        "Give a candidate's id, or --draft with --type and --reason, and not both."
    )
