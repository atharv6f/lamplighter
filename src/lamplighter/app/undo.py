"""The `undo` command: shows what undoing a run would put back, and does it at your yes.

When the service runs, it holds the store, so the command asks it over
the owner link and it does the undo with no turn of any lane going on.
Otherwise the command runs alone with the store's lock, as `chat` does.
Either way no run, repair or message of the session starts while the
undo works.
"""

import argparse
import asyncio
import contextlib
import os
import signal
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app.chat import LOCK_HELD, Connectors, Stores
from lamplighter.app.folder_handles import undoer_on
from lamplighter.app.link.chat_acts import ChatActs
from lamplighter.app.link.undo_lines import plan_record
from lamplighter.app.link_undo import NOTHING_UNDONE, YES, UndoTalk, undo_over_link
from lamplighter.app.opened_folders import UndoInFolders
from lamplighter.app.own_pages import OwnPagesUndo, UndoWithOwnPages
from lamplighter.app.own_undo import OwnUndo
from lamplighter.app.single_instance import lock_store
from lamplighter.core import (
    UndoDeps,
    UndoPlan,
    UndoScope,
    cut_off_finished,
    plan_hash,
    plan_text,
    undo_offered,
    undone_at_yes,
)
from lamplighter.ports import BlobStore, Clock, Failure, IdSource, Undoer, is_id

# The signals that end the command at once: the terminal closed, or a `kill`.
_ENDINGS = (signal.SIGHUP, signal.SIGTERM)
# Every path of an item is listed up to this many, unless you ask for all.
MOST_PATHS_SHOWN = 50


@dataclass(frozen=True)
class UndoParts:
    """What the command is built from beside the settings. A test gives its own.

    The store and the undoer are given as functions, because the store is
    opened only once its folder is locked, and the undoer reads its copies
    from the store's blobs. The undoer is refused when the work folder
    cannot be opened. It comes as a context, which the command leaves as it
    ends, so the handle it holds on the work folder is closed even when the
    command runs in a process that goes on. `connectors` builds the
    sessions to your connectors that an undo of a connector change calls,
    only when the command runs alone. `ask` reads the line you type.
    `ids` gives the id of each yes sent to the service.
    """

    store_dir: Path
    open_stores: Callable[[Path], Stores | Failure]
    undoer: Callable[[BlobStore], contextlib.AbstractContextManager[Undoer] | Failure]
    connectors: Callable[[], Connectors]
    clock: Clock
    ask: Callable[[], str]
    out: TextIO
    errors: TextIO
    ids: IdSource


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
    """Run `lamplighter undo` through the service or with the store's lock.

    Give the exit code.
    """
    scope = scope_of(args.run, args.and_later, args.effect)
    if isinstance(scope, str):
        return _refused(scope, parts)
    if not is_id(args.session):
        return _refused(f"The session id {args.session!r} breaks the id rule.", parts)
    most = None if args.all else MOST_PATHS_SHOWN
    talk = UndoTalk(parts.ask, parts.out, parts.errors, parts.ids.new_id)
    path = parts.store_dir / SOCKET_FILE
    asked = asyncio.run(undo_over_link(path, args.session, scope, most, talk))
    if asked is not None:
        return asked
    held = lock_store(parts.store_dir)
    if held is None:
        return _refused(LOCK_HELD, parts)
    try:
        stores = parts.open_stores(parts.store_dir)
        if isinstance(stores, Failure):
            return _refused(stores.message, parts)
        try:
            opened = parts.undoer(stores.blobs)
            if isinstance(opened, Failure):
                return _refused(opened.message, parts)
            with opened as undoer:
                connectors = parts.connectors()
                deps = UndoDeps(
                    stores.log,
                    stores.ledger,
                    stores.blobs,
                    parts.clock,
                    UndoInFolders(undoer, stores.disk_folders, undoer_on(stores.blobs)),
                    UndoWithOwnPages(
                        OwnPagesUndo(_not_here), OwnUndo(None, connectors.compensator)
                    ),
                )
                undo = _undo(args.session, scope, most, deps, parts)
                return asyncio.run(_closing(undo, connectors))
        finally:
            stores.close()
    finally:
        os.close(held)


def scope_of(run: int | None, and_later: bool, effect: int | None) -> UndoScope | str:
    """Read the scope you named, or say why the arguments do not name one."""
    if effect is not None:
        if run is not None or and_later:
            return "Name a run or an effect, not both."
        return UndoScope(run=None, and_later=False, effect_id=effect)
    if run is None:
        return "Name the run to undo, as the footer of its reply does."
    return UndoScope(run=run, and_later=and_later, effect_id=None)


def _not_here() -> ChatActs | None:
    # Lamplighter's own pages are reached only through the running service.
    return None


async def _closing(undo: Awaitable[int], connectors: Connectors) -> int:
    """Run the undo, then end its connector sessions, in the loop they ran in.

    A local server's program is in a session of its own, with its token in
    its environment, so nothing else would end it. The terminal closing, a
    `kill`, or a second Ctrl-C that cuts the clean end short kills it.
    """
    # The loop's end takes these handlers off again.
    loop = asyncio.get_running_loop()
    for ending in _ENDINGS:
        loop.add_signal_handler(ending, _ended_by, ending, connectors)
    try:
        return await undo
    finally:
        try:
            await connectors.close()
        except BaseException:
            connectors.kill()
            raise


def _ended_by(ending: signal.Signals, connectors: Connectors) -> None:
    # Leaving here is the same as a kill: the next undo carries on from
    # what is saved.
    connectors.kill()
    os._exit(128 + ending)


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
        record = plan_record(plan, plan_hash(plan))
        print(plan_text(record, plan.scope, most_paths), file=parts.out)
        if not will_undo(plan):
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


def will_undo(plan: UndoPlan) -> bool:
    """Say whether the plan has anything to put back, and so a question."""
    return any(item.heading == "will_undo" for item in plan.items)


def _refused(message: str, parts: UndoParts) -> int:
    print(message, file=parts.errors)
    return 1
