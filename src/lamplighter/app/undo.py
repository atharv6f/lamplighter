"""The `undo` command: shows what undoing a run would put back, and does it at your yes.

It runs alone with the store's lock, as `chat` does, so no run, repair
or message of the session starts while it works.
"""

import argparse
import asyncio
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.app.chat import LOCK_HELD, Stores
from lamplighter.app.single_instance import lock_store
from lamplighter.core import (
    UndoDeps,
    UndoPlan,
    UndoScope,
    cut_off_finished,
    plan_text,
    undo_offered,
    undone_at_yes,
)
from lamplighter.ports import BlobStore, Clock, Failure, Undoer, is_id

YES = "yes"
NOTHING_UNDONE = "Nothing was undone."
# Every path of an item is listed up to this many, unless you ask for all.
MOST_PATHS_SHOWN = 50


@dataclass(frozen=True)
class UndoParts:
    """What the command is built from beside the settings. A test gives its own.

    The store and the undoer are given as functions, because the store is
    opened only once its folder is locked, and the undoer reads its copies
    from the store's blobs. The undoer is refused when the work folder
    cannot be opened. `ask` reads the line you type.
    """

    store_dir: Path
    open_stores: Callable[[Path], Stores | Failure]
    undoer: Callable[[BlobStore], Undoer | Failure]
    clock: Clock
    ask: Callable[[], str]
    out: TextIO
    errors: TextIO


def add_undo_parts(undo: argparse.ArgumentParser) -> None:
    """Add the arguments of `lamplighter undo`."""
    undo.add_argument("session", help="the session id")
    undo.add_argument("run", nargs="?", type=int, help="the run's number, from 1")
    undo.add_argument(
        "--and-later", action="store_true", help="that run and every run after it"
    )
    undo.add_argument("--effect", type=int, help="one effect id, in place of a run")
    undo.add_argument(
        "--all", action="store_true", help="list every path, not only the first 50"
    )


def undo_command(args: argparse.Namespace, parts: UndoParts) -> int:
    """Run `lamplighter undo` with the store's lock, and give the exit code."""
    scope = _scope(args)
    if isinstance(scope, str):
        return _refused(scope, parts)
    if not is_id(args.session):
        return _refused(f"The session id {args.session!r} breaks the id rule.", parts)
    held = lock_store(parts.store_dir)
    if held is None:
        return _refused(LOCK_HELD, parts)
    try:
        stores = parts.open_stores(parts.store_dir)
        if isinstance(stores, Failure):
            return _refused(stores.message, parts)
        try:
            undoer = parts.undoer(stores.blobs)
            if isinstance(undoer, Failure):
                return _refused(undoer.message, parts)
            deps = UndoDeps(
                stores.log, stores.ledger, stores.blobs, parts.clock, undoer
            )
            most = None if args.all else MOST_PATHS_SHOWN
            return asyncio.run(_undo(args.session, scope, most, deps, parts))
        finally:
            stores.close()
    finally:
        os.close(held)


def _scope(args: argparse.Namespace) -> UndoScope | str:
    """Read the scope you named, or say why the arguments do not name one."""
    if args.effect is not None:
        if args.run is not None or args.and_later:
            return "Name a run or an effect, not both."
        return UndoScope(run=None, and_later=False, effect_id=args.effect)
    if args.run is None:
        return "Name the run to undo, as the footer of its reply does."
    return UndoScope(run=args.run, and_later=args.and_later, effect_id=None)


async def _undo(
    session_id: str,
    scope: UndoScope,
    most_paths: int | None,
    deps: UndoDeps,
    parts: UndoParts,
) -> int:
    cut_off = await cut_off_finished(session_id, deps)
    if isinstance(cut_off, Failure):
        return _refused(cut_off.message, parts)
    if cut_off is not None:
        # You said yes to that undo already, so it is finished alone.
        print(cut_off, file=parts.out)
        return 0
    plan = await undo_offered(session_id, scope, deps)
    while True:
        if isinstance(plan, Failure):
            return _refused(plan.message, parts)
        print(plan_text(plan, most_paths), file=parts.out)
        if not _will_undo(plan):
            return 0
        if parts.ask().strip() != YES:
            print(NOTHING_UNDONE, file=parts.out)
            return 0
        ended = await undone_at_yes(session_id, plan, deps)
        if isinstance(ended, str):
            print(ended, file=parts.out)
            return 0
        # The folder changed since the plan was shown: show the new one.
        plan = ended


def _will_undo(plan: UndoPlan) -> bool:
    return any(item.heading == "will_undo" for item in plan.items)


def _refused(message: str, parts: UndoParts) -> int:
    print(message, file=parts.errors)
    return 1
