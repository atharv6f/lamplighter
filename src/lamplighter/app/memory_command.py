"""The `lamplighter memory` commands that list, show, add and forget items.

Each command runs at your terminal and sees every item, private ones
too, as a private session would. Every change is a compare-and-set on the
item as it was read, then one line in `changes.jsonl`.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

from lamplighter.app.memory_parts import (
    NEEDS_TERMINAL,
    MemoryParts,
    answer,
    by_id,
    item_line,
    record_change,
    shown_lines,
    write_change,
)
from lamplighter.app.memory_upkeep import check, review, upkeep
from lamplighter.core import (
    Candidate,
    Decision,
    confirmed,
    escaped,
    forget_reason_problem,
    forgotten,
    gate,
    index_order,
    not_in_use_text,
    remember_text,
    retired,
)
from lamplighter.ports import (
    MEMORY_TYPES,
    Failure,
    MemoryItem,
    StoredItems,
    in_use,
    in_use_items,
)

# The reason a forget gets when you give none.
NO_REASON = "no reason given"
# `add` is one fact at a time, so no limit of a run applies to it.
_ONE_FACT = 1
# The subcommands that ask you, and so need a terminal.
_ASKING = ("review", "forget-session", "upkeep")
# What one arm of a probe set may cost before it stops, by default: above
# the made-up set's 120 runs with memory on, at about 5 cents each.
PROBE_BUDGET_DOLLARS = 10.0


def add_memory_parts(memory: argparse.ArgumentParser) -> None:
    """Add the subcommands of `lamplighter memory` to its parser."""
    actions = memory.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", help="list the items in use")
    which = listing.add_mutually_exclusive_group()
    which.add_argument("--all", action="store_true", help="every item of every status")
    which.add_argument(
        "--not-private", action="store_true", help="leave out every private item"
    )
    shown = actions.add_parser("show", help="show one item and where it came from")
    shown.add_argument("id")
    actions.add_parser("review", help="approve or refuse each held item")
    added = actions.add_parser("add", help="save a fact in your own words")
    added.add_argument("type", choices=MEMORY_TYPES)
    added.add_argument("text", nargs="+")
    forget = actions.add_parser("forget", help="stop using one item")
    forget.add_argument("id")
    forget.add_argument("reason", nargs="*")
    session = actions.add_parser(
        "forget-session", help="forget every item one session made"
    )
    session.add_argument("session_id")
    kept = actions.add_parser("upkeep", help="confirm or forget old items")
    kept.add_argument("--days", type=int, default=90)
    actions.add_parser("check", help="list problems and finish half-done moves")
    probe = actions.add_parser("probe", help="score the agent on a probe set")
    probe.add_argument("set", type=Path, help="the probe set's file")
    probe.add_argument("--memory", choices=("on", "off"), required=True)
    probe.add_argument("--attempts", type=_at_least_one, default=1)
    probe.add_argument(
        "--out", type=Path, required=True, help="the folder the results go in"
    )
    probe.add_argument(
        "--budget-dollars",
        type=float,
        default=PROBE_BUDGET_DOLLARS,
        help="start no run once those run so far cost this much",
    )


async def run_memory(args: argparse.Namespace, parts: MemoryParts) -> int:
    """Run one subcommand and give its exit code: 0, or 1 when something failed."""
    if args.action in _ASKING and parts.ask is None:
        parts.warn(NEEDS_TERMINAL)
        return 1
    stored = await parts.store.items()
    if isinstance(stored, Failure):
        parts.warn(stored.message)
        return 1
    # A file that breaks a rule is passed over, and said once.
    for line in stored.skipped:
        parts.warn(line)
    return await _run(args, parts, stored)


async def _run(
    args: argparse.Namespace, parts: MemoryParts, stored: StoredItems
) -> int:
    match args.action:
        case "list":
            return _list(parts, stored.items, args.all, args.not_private)
        case "show":
            return await _show(parts, stored.items, args.id)
        case "review":
            return await review(parts, stored.items)
        case "add":
            return await _add(parts, stored, args.type, " ".join(args.text))
        case "forget":
            why = " ".join(args.reason) or NO_REASON
            return await _forget(parts, stored.items, args.id, why)
        case "forget-session":
            return await _forget_session(parts, stored.items, args.session_id)
        case "upkeep":
            return await upkeep(parts, stored.items, args.days)
        case "check":
            return await check(parts, stored)
        case _:
            # `probe` never opens your store, so it is not run from here.
            raise ValueError(f"not a command on your store: {args.action}")


def _list(
    parts: MemoryParts, items: Sequence[MemoryItem], every: bool, shared: bool
) -> int:
    # The store gives every item sorted by id already.
    chosen = items if every else index_order(in_use_items(items, True))
    for item in chosen:
        if not (shared and item.private):
            parts.say(item_line(item))
    return 0


async def _show(parts: MemoryParts, items: Sequence[MemoryItem], item_id: str) -> int:
    found = by_id(items, item_id)
    if found is None:
        parts.warn(f"No memory has the id {escaped(item_id)}.")
        return 1
    for line in await shown_lines(parts, found, items):
        parts.say(line)
    return 0


async def _add(parts: MemoryParts, stored: StoredItems, kind: str, text: str) -> int:
    made = Candidate(
        text=text,
        type=kind,
        quote=None,
        replaces=None,
        proposed_by="you",
        session_id=None,
        reply_seq=None,
        call_index=None,
        tainted=False,
        private=False,
        sees_private=True,
        your_words=(),
        run_count=0,
        max_per_run=_ONE_FACT,
        at=parts.now(),
    )
    decision = gate(made, stored.items, parts.looks_secret)
    item = decision.item
    if decision.outcome == "accepted" and decision.reason != "already_saved":
        if item is None:
            raise ValueError("an accepted decision has its item")
        put = await parts.store.put(item)
        if isinstance(put, Failure):
            parts.warn(put.message)
            return 1
        if not record_change(parts, None, item, item.reason, "add"):
            return 1
    moved = await _moves(parts, decision, stored.items, made.at)
    parts.say(remember_text(decision, None, _ONE_FACT))
    refused = decision.outcome == "rejected" and decision.reason != "duplicate"
    return 0 if moved and not refused else 1


async def _moves(
    parts: MemoryParts, decision: Decision, items: Sequence[MemoryItem], at: str
) -> bool:
    # The retirements and the confirm the gate decided, in its order. One
    # that fails is left for `check`, which finishes it.
    by_id = {item.id: item for item in items}
    moves: list[tuple[MemoryItem, MemoryItem]] = []
    if decision.item is not None:
        by = decision.item.id
        moves += [(by_id[old], retired(by_id[old], by, at)) for old in decision.replace]
    if decision.confirm is not None:
        twin = by_id[decision.confirm]
        moves.append((twin, confirmed(twin, at)))
    return all(
        [await write_change(parts, before, after, "add") for before, after in moves]
    )


async def _forget(
    parts: MemoryParts, items: Sequence[MemoryItem], item_id: str, why: str
) -> int:
    problem = forget_reason_problem(why, parts.looks_secret)
    if problem is not None:
        parts.warn(problem)
        return 1
    found = by_id(items, item_id)
    if found is None:
        parts.warn(f"No memory has the id {escaped(item_id)}.")
        return 1
    if not _forgettable(found, items):
        status = "replaced" if found.status == "active" else found.status
        parts.warn(not_in_use_text(found.id, status))
        return 1
    if not await write_change(
        parts, found, forgotten(found, why, parts.now()), "forget"
    ):
        return 1
    parts.say(f"Forgot {found.id}. Sessions that start from now on do not see it.")
    return 0


async def _forget_session(
    parts: MemoryParts, items: Sequence[MemoryItem], session_id: str
) -> int:
    chosen = [
        item
        for item in sorted(items, key=lambda each: each.id)
        if item.session_id == session_id and item.status in ("active", "quarantined")
    ]
    if not chosen:
        parts.say(f"No item in use or held came from session {escaped(session_id)}.")
        return 0
    for item in chosen:
        parts.say(item_line(item))
    if answer(parts, f"Forget these {len(chosen)}? yes / no ") != "yes":
        parts.say("Nothing was forgotten.")
        return 0
    why = f"session {session_id} forgotten"
    written = [
        await write_change(
            parts, item, forgotten(item, why, parts.now()), "forget-session"
        )
        for item in chosen
    ]
    parts.say(f"Forgot {sum(written)} of {len(chosen)}.")
    return 0 if all(written) else 1


def _forgettable(item: MemoryItem, items: Sequence[MemoryItem]) -> bool:
    return item.status == "quarantined" or in_use(item, items, True)


def _at_least_one(text: str) -> int:
    try:
        count = int(text)
    except ValueError:
        count = 0
    if count < 1:
        raise argparse.ArgumentTypeError(f"not a whole number of at least 1: {text!r}")
    return count
