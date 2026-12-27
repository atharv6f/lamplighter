"""Builds undos on a real work folder: commands with their copies, their rows, the plan.

A "command" here is a Python function that changes the folder, run
between the copy before and the walk after, as the shell tool runs a
command line. So a test can make any change, a read-only folder among
them, without a shell.
"""

import asyncio
import contextlib
import os
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from lamplighter.adapters.builtin_tools import (
    BuiltinUndoer,
    FolderCopies,
    open_work_folder,
)
from lamplighter.core import Deps
from lamplighter.core.run_view import view_of
from lamplighter.core.undo_pending import PendingUndo
from lamplighter.core.undo_plan import (
    UndoPlan,
    UndoScope,
    undo_plan,
    undo_scope,
    unsure_undos,
)
from lamplighter.core.undo_step import UndoDeps, finish_undo, save_undo, undo_deps
from lamplighter.ports import (
    Action,
    BlobHandle,
    ChangeSet,
    Clock,
    Compensator,
    Effect,
    EffectResult,
    Entry,
    Event,
    Failure,
    ModelClient,
    NewEvent,
    PutBack,
    Undoer,
    effect_key,
)
from tests.builtin_kit import work_folder
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, History

type Change = Callable[[Path], object]

RUN = UndoScope(run=1, and_later=True, effect_id=None)


def run[T](made: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(made)


@dataclass
class Undoing:
    """A work folder, the loop's stores in memory, and the undoer on the folder.

    `history` holds the session's events as they are seeded into the log:
    one whole run, so the commands' rows belong to a session that ran.
    """

    loop: Loop
    work: Path
    undoer: Undoer
    history: History = field(default_factory=History)
    commands: int = 0
    compensator: Compensator | None = None

    @property
    def deps(self) -> Deps:
        return replace(self.loop.deps, undoer=self.undoer, compensator=self.compensator)

    @property
    def undo_deps(self) -> UndoDeps:
        made = undo_deps(self.deps)
        assert made is not None
        return made

    def command(self, change: Change, reply_seq: int | None = None) -> Effect:
        """Run `change` as a command, with the copy around it, and save its row done.

        Its row is of the reply at `reply_seq`, or of a made-up one after
        every seeded event.
        """
        with contextlib.closing(open_work_folder(str(self.work))) as folder:
            copies = FolderCopies(folder, self.loop.blobs)
            before = run(copies.before())
            assert isinstance(before, BlobHandle), before
            change(self.work)
            recipe = run(copies.recipe(before))
        assert recipe is not None and recipe["kind"] == "restore_tree", recipe
        self.commands += 1
        seq = 100 + self.commands if reply_seq is None else reply_seq
        action = Action(
            session_id=SESSION,
            reply_seq=seq,
            call_index=0,
            attempt=0,
            tool="shell",
            args={"command": f"made-up command {self.commands}"},
            action_class="irreversible",
            target=".",
            effect_key=effect_key(SESSION, seq, 0, 0),
            action_hash="a" * 64,
            outward=False,
            seen_by_others=False,
        )
        begun = run(self.loop.ledger.begin(action, None, None))
        assert not isinstance(begun, Failure), begun
        done = EffectResult("done", {"text": "[exit code 0]"}, undo=recipe)
        finished = run(self.loop.ledger.finish(begun.effect.effect_id, done))
        assert finished is None, finished
        return self.row(begun.effect.effect_id)

    def row(self, effect_id: int) -> Effect:
        rows = run(self.loop.ledger.effects_of(SESSION))
        assert not isinstance(rows, Failure), rows
        return next(row for row in rows if row.effect_id == effect_id)

    def rows(self) -> tuple[Effect, ...]:
        rows = run(self.loop.ledger.effects_of(SESSION))
        assert not isinstance(rows, Failure), rows
        return rows

    def plan(self, scope: UndoScope = RUN) -> UndoPlan:
        """Work the plan of every command row out, as the command will."""
        effects = undo_scope(self.rows())
        changes: dict[int, ChangeSet] = {}
        for effect in effects:
            change_set = run(self.undoer.changes(effect))
            assert isinstance(change_set, ChangeSet), change_set
            changes[effect.effect_id] = change_set
        now = run(self.undoer.now())
        assert isinstance(now, dict), now
        unsure = unsure_undos(self.rows())
        return undo_plan(SESSION, scope, effects, changes, now, unsure)

    def events(self) -> tuple[Event, ...]:
        return run(self.loop.events(SESSION))

    def saved(self, plan: UndoPlan) -> PendingUndo:
        """Save the plan as your yes does, and give the undo it leaves pending."""
        seq = run(save_undo(self.events(), plan, self.undo_deps))
        assert isinstance(seq, int), seq
        view = view_of(self.events())
        assert not isinstance(view, Failure) and view.pending_undo is not None
        assert view.pending_undo.planned_seq == seq
        return view.pending_undo

    def finish(self) -> Failure | None:
        """Carry the pending undo on, as one pass of the loop does."""
        view = view_of(self.events())
        assert not isinstance(view, Failure) and view.pending_undo is not None
        return run(finish_undo(SESSION, view, view.pending_undo, self.deps))

    def of_type(self, kind: str) -> list[Event]:
        return [event for event in self.events() if event.type == kind]


def undoing(
    tmp_path: Path,
    undoer: Callable[[Undoer], Undoer] | None = None,
    model: ModelClient | None = None,
    clock: Clock | None = None,
) -> Undoing:
    """Give a fresh work folder and a session that has run once.

    The undoer's handle on the folder is closed as the test ends.

    `undoer` wraps the built-in undoer, for a test that makes it fail.
    `model` plays the replies of a run the test starts. The default has none.
    `clock` is the loop's, for a test that moves time.
    """
    work = tmp_path / "work"
    work.mkdir()
    loop = in_memory(model or ModelByRequest(in_order()), clock)
    builtin = BuiltinUndoer(work_folder(work.resolve()), loop.blobs)
    made = Undoing(loop, work.resolve(), undoer(builtin) if undoer else builtin)
    made.history.start().answered()
    seed(loop, made.history.events)
    return made


def seed(loop: Loop, events: Sequence[Event]) -> None:
    """Save events built by hand in their session's log, as the loop would have.

    They go right after the seq before the first of them, so a history can
    be seeded in parts.
    """
    batch = [
        NewEvent(
            type=event.type,
            v=event.v,
            payload=event.payload,
            at=event.at,
            run_id=event.run_id,
            step=event.step,
            duration_ms=event.duration_ms,
            cause=event.cause,
            event_id=event.event_id if event.type == "user_message" else None,
        )
        for event in events
    ]
    saved = run(loop.log.append(events[0].session_id, batch, events[0].seq - 1))
    assert not isinstance(saved, Failure), saved


def tree(work: Path) -> dict[str, tuple[str, int, bytes | str | None]]:
    """Give every entry below the folder: its kind, its mode, its bytes or link text."""
    found: dict[str, tuple[str, int, bytes | str | None]] = {}
    for top, folders, files in os.walk(work):
        for name in [*folders, *files]:
            path = Path(top) / name
            relative = str(path.relative_to(work))
            mode = os.lstat(path).st_mode & 0o7777
            if path.is_symlink():
                found[relative] = ("link", 0, os.readlink(path))
            elif path.is_dir():
                found[relative] = ("dir", mode, None)
            else:
                found[relative] = ("file", mode, path.read_bytes())
        # A link to a folder is listed above, and never walked into.
        folders[:] = [name for name in folders if not (Path(top) / name).is_symlink()]
    return found


@dataclass
class FailingPutBack:
    """An undoer whose put back of one path fails once it has been asked `after` times.

    Each other call goes to the undoer it wraps. Satisfies Undoer.
    """

    inner: Undoer
    path: str
    outcome: PutBack | Failure
    after: int = 0
    asked: int = 0

    async def changes(self, effect: Effect) -> ChangeSet | Failure:
        return await self.inner.changes(effect)

    async def now(self) -> dict[str, Entry] | Failure:
        return await self.inner.now()

    async def entry_of(self, path: str) -> Entry | None:
        return await self.inner.entry_of(path)

    async def put_back(
        self, path: str, after: Entry | None, before: Entry | None
    ) -> PutBack | Failure:
        if path == self.path:
            self.asked += 1
            if self.asked > self.after:
                return self.outcome
        return await self.inner.put_back(path, after, before)


@dataclass
class WatchedPutBack:
    """An undoer that calls `before_put(path)` before each put back. Satisfies Undoer.

    The hook can change the folder as you might mid-undo, note what it
    sees, or raise to play a kill.
    """

    inner: Undoer
    before_put: Callable[[str], None]

    async def changes(self, effect: Effect) -> ChangeSet | Failure:
        return await self.inner.changes(effect)

    async def now(self) -> dict[str, Entry] | Failure:
        return await self.inner.now()

    async def entry_of(self, path: str) -> Entry | None:
        return await self.inner.entry_of(path)

    async def put_back(
        self, path: str, after: Entry | None, before: Entry | None
    ) -> PutBack | Failure:
        self.before_put(path)
        return await self.inner.put_back(path, after, before)
