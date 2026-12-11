"""Saves a run that changed a file in a real store, and its undo, cut off at your yes.

So a test can start a chat or the service on that store, and see the undo
asked for or carried on with the built-in undoer the tools give.
"""

import asyncio
import contextlib
from collections.abc import Callable, Coroutine
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.adapters.builtin_tools import (
    BuiltinUndoer,
    FolderCopies,
    open_work_folder,
)
from lamplighter.adapters.sqlite import open_database
from lamplighter.app.chat import Stores
from lamplighter.app.config import Config
from lamplighter.app.main import stores_on
from lamplighter.core.undo_plan import undo_plan, undo_scope
from lamplighter.core.undo_step import UndoDeps, save_undo
from lamplighter.ports import (
    Action,
    BlobHandle,
    ChangeSet,
    EffectResult,
    Failure,
    JsonObject,
    NewEvent,
    effect_key,
)
from tests.redaction_kit import NO_SECRETS
from tests.run_history import History
from tests.undo_kit import RUN

OLD = b"made-up old words\n"
NEW = b"made-up new words\n"


def pending_undo(config: Config, session: str) -> Path:
    """Save a session whose one command changed a.txt, and its undo, pending.

    The work folder and the store are the settings' own. Gives a.txt's path.
    """
    path = undoable(config, session)
    say_yes(config, session)
    return path


def say_yes(config: Config, session: str) -> None:
    """Save your yes to the undo of run 1 of the session, cut off before any write."""
    work = Path(config.tools.work_dir)
    with_stores(config, lambda stores: _saved_plan(session, stores, work))


def undoable(config: Config, session: str) -> Path:
    """Save a session whose one command, in run 1, changed a.txt. Give its path."""
    work = Path(config.tools.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    (work / "a.txt").write_bytes(OLD)
    with_stores(config, lambda stores: _saved_run(session, stores, work))
    assert (work / "a.txt").read_bytes() == NEW
    return work / "a.txt"


def with_stores(
    config: Config, step: Callable[[Stores], Coroutine[object, object, None]]
) -> None:
    """Run `step` on the settings' store, opened in this thread, then close it."""
    folder = Path(config.store.dir)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    connection = open_database(folder / "state.db", 5.0)
    assert not isinstance(connection, Failure), connection
    stores = stores_on(connection, folder, config, SystemClock(), NO_SECRETS)
    try:
        asyncio.run(step(stores))
    finally:
        stores.close()


async def _saved_run(session: str, stores: Stores, work: Path) -> None:
    ledger, blobs = stores.ledger, stores.blobs
    history = History(session)
    history.start().answered()
    await _seeded(stores, session, history)
    with contextlib.closing(open_work_folder(str(work))) as folder:
        copies = FolderCopies(folder, blobs)
        before = await copies.before()
        assert isinstance(before, BlobHandle), before
        (work / "a.txt").write_bytes(NEW)
        recipe = await copies.recipe(before)
    seq = len(history.events)
    action = Action(
        session_id=session,
        reply_seq=seq,
        call_index=0,
        attempt=0,
        tool="shell",
        args={"command": "made-up command"},
        action_class="irreversible",
        target=".",
        effect_key=effect_key(session, seq, 0, 0),
        action_hash="a" * 64,
        outward=False,
        seen_by_others=False,
    )
    begun = await ledger.begin(action, None, None)
    assert not isinstance(begun, Failure), begun
    done = EffectResult("done", {"text": "[exit code 0]"}, undo=recipe)
    assert await ledger.finish(begun.effect.effect_id, done) is None


async def _seeded(stores: Stores, session: str, history: History) -> None:
    """Save the history's events in the log, as the loop would have."""
    batch = [
        NewEvent(
            type=event.type,
            v=event.v,
            payload=event.payload,
            at=event.at,
            run_id=event.run_id,
            step=event.step,
            event_id=event.event_id if event.type == "user_message" else None,
        )
        for event in history.events
    ]
    assert not isinstance(await stores.log.append(session, batch, 0), Failure)


async def _saved_plan(session: str, stores: Stores, work: Path) -> None:
    log, ledger, blobs = stores.log, stores.ledger, stores.blobs
    rows = await ledger.effects_of(session)
    assert not isinstance(rows, Failure), rows
    with contextlib.closing(open_work_folder(str(work))) as folder:
        undoer = BuiltinUndoer(folder, blobs)
        effects = undo_scope(rows)
        changes: dict[int, ChangeSet] = {}
        for effect in effects:
            change_set = await undoer.changes(effect)
            assert isinstance(change_set, ChangeSet), change_set
            changes[effect.effect_id] = change_set
        now = await undoer.now()
        assert isinstance(now, dict), now
        plan = undo_plan(session, RUN, effects, changes, now, frozenset())
        events = await log.read(session, 0)
        assert not isinstance(events, Failure), events
        deps = UndoDeps(log, ledger, blobs, SystemClock(), undoer)
        assert isinstance(await save_undo(events, plan, deps), int)


# The recipe a made-up notes server's result gave for the note it added.
DELETE_NOTE: JsonObject = {
    "kind": "compensate",
    "v": 1,
    "server": "notes",
    "tool": "delete_note",
    "arguments": {"id": "n-7"},
}


def pending_connector_undo(config: Config, session: str) -> None:
    """Save a session whose one call, in run 1, added a note, and its undo, pending.

    The undo is cut off at your yes, before its call to the server.
    """
    Path(config.tools.work_dir).mkdir(parents=True, exist_ok=True)
    with_stores(config, lambda stores: _saved_connector_run(session, stores))
    say_yes(config, session)


async def _saved_connector_run(session: str, stores: Stores) -> None:
    history = History(session)
    history.start().answered()
    await _seeded(stores, session, history)
    seq = len(history.events)
    action = Action(
        session_id=session,
        reply_seq=seq,
        call_index=0,
        attempt=0,
        tool="notes__add_note",
        args={"title": "Made-up title"},
        action_class="compensable",
        target="notes__add_note",
        effect_key=effect_key(session, seq, 0, 0),
        action_hash="b" * 64,
        outward=True,
        seen_by_others=False,
    )
    begun = await stores.ledger.begin(action, None, None)
    assert not isinstance(begun, Failure), begun
    done = EffectResult("done", {"text": "Made up: added."}, undo=DELETE_NOTE)
    assert await stores.ledger.finish(begun.effect.effect_id, done) is None
