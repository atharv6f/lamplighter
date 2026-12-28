"""An undo killed at any point is finished by the next pass, from its saved plan.

Each seed makes a random work folder, runs one to three random commands on
it, saves the undo of them all, and kills the first pass, and sometimes
the second, before or after a random write to the ledger or the folder.
The pass after carries it to its end. The folder is then as it was before
the first command, every command is undone, and no path's bytes were
written twice.
"""

import os
import random
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from lamplighter.core.run_view import view_of
from lamplighter.core.undo_step import CHANGED_AFTER_PLAN, finish_undo
from lamplighter.ports import (
    Action,
    Begun,
    ChangeSet,
    Effect,
    EffectLedger,
    EffectResult,
    Entry,
    Failure,
    JsonObject,
    Outcome,
    PutBack,
    Undoer,
)
from tests.kill_kit import Killed
from tests.run_history import SESSION
from tests.undo_kit import Undoing, WatchedPutBack, run, tree, undoing

SEEDS = 300
DIR_MODES = (0o755, 0o700, 0o555, 0o500, 0o750)
FILE_MODES = (0o644, 0o600, 0o755, 0o444)


@dataclass
class Countdown:
    """Kills the process at the `at`-th write, before it or after it."""

    at: int
    after: bool
    writes: int = 0

    def before_write(self, what: str) -> None:
        del what
        self.writes += 1
        if self.writes == self.at and not self.after:
            raise Killed

    def after_write(self) -> None:
        if self.writes == self.at and self.after:
            raise Killed


@dataclass
class KillAtFinish(Countdown):
    """Kills the process before the first `finish`: every write of the item is done."""

    def before_write(self, what: str) -> None:
        if what == "finish":
            raise Killed


@dataclass
class Written:
    """Each put back that wrote, as (path, what it made), over every pass."""

    done: list[tuple[str, Entry | None]] = field(
        default_factory=list[tuple[str, Entry | None]]
    )
    calls: int = 0


@dataclass
class KilledUndoer:
    """The undoer, with a countdown on each put back. Satisfies Undoer."""

    inner: Undoer
    countdown: Countdown
    written: Written

    async def changes(self, effect: Effect) -> ChangeSet | Failure:
        return await self.inner.changes(effect)

    async def now(self) -> dict[str, Entry] | Failure:
        return await self.inner.now()

    async def entry_of(self, path: str) -> Entry | None:
        return await self.inner.entry_of(path)

    async def put_back(
        self, path: str, after: Entry | None, before: Entry | None
    ) -> PutBack | Failure:
        self.countdown.before_write("put_back")
        self.written.calls += 1
        put = await self.inner.put_back(path, after, before)
        if isinstance(put, PutBack) and put.outcome == "done":
            self.written.done.append((path, before))
        self.countdown.after_write()
        return put


@dataclass
class KilledLedger:
    """The ledger, with a countdown on each write. Satisfies EffectLedger."""

    inner: EffectLedger
    countdown: Countdown

    async def begin(
        self, action: Action, probe: JsonObject | None, undo: JsonObject | None
    ) -> Begun | Failure:
        self.countdown.before_write("begin")
        begun = await self.inner.begin(action, probe, undo)
        self.countdown.after_write()
        return begun

    async def finish(self, effect_id: int, result: EffectResult) -> None | Failure:
        self.countdown.before_write("finish")
        finished = await self.inner.finish(effect_id, result)
        self.countdown.after_write()
        return finished

    async def resolve(self, effect_id: int, outcome: Outcome) -> None | Failure:
        return await self.inner.resolve(effect_id, outcome)

    async def mark_undone(self, effect_id: int, by: int) -> None | Failure:
        self.countdown.before_write("mark_undone")
        marked = await self.inner.mark_undone(effect_id, by)
        self.countdown.after_write()
        return marked

    async def unresolved(self) -> tuple[Effect, ...] | Failure:
        return await self.inner.unresolved()

    async def effects_of(self, session_id: str) -> tuple[Effect, ...] | Failure:
        return await self.inner.effects_of(session_id)

    async def effect(self, effect_id: int) -> Effect | None | Failure:
        return await self.inner.effect(effect_id)

    async def went_out(
        self, before: int | None, limit: int
    ) -> tuple[Effect, ...] | Failure:
        return await self.inner.went_out(before, limit)


def _folders(work: Path) -> list[Path]:
    return [work, *(path for path in work.rglob("*") if _is_folder(path))]


def _is_folder(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _open(folder: Path) -> Callable[[], None]:
    """Let the owner write in a folder for a moment, as `chmod u+w` does."""
    mode = os.lstat(folder).st_mode & 0o777
    os.chmod(folder, mode | 0o700)
    return lambda: os.chmod(folder, mode)


def _gone(path: Path) -> None:
    if _is_folder(path):
        for inner in sorted(path.rglob("*"), reverse=True):
            if _is_folder(inner):
                os.chmod(inner, 0o700)
        os.chmod(path, 0o700)
        shutil.rmtree(path)
    else:
        path.unlink()


def _new_name(rng: random.Random, folder: Path) -> Path:
    return folder / f"n{rng.randrange(1000)}"


def _random_change(rng: random.Random, work: Path) -> None:
    """Make one change a command could make, anywhere in the folder."""
    entries = [path for path in work.rglob("*") if path != work]
    choice = rng.randrange(7)
    if choice == 0 or not entries:
        folder = rng.choice(_folders(work))
        close = _open(folder)
        target = _new_name(rng, folder)
        if not target.exists() and not target.is_symlink():
            if rng.random() < 0.5:
                target.write_bytes(f"made-up {rng.random()}\n".encode())
            else:
                target.mkdir()
                os.chmod(target, rng.choice(DIR_MODES))
        close()
        return
    path = rng.choice(entries)
    close = _open(path.parent)
    try:
        if choice == 1 and path.is_file() and not path.is_symlink():
            os.chmod(path, 0o600)
            path.write_bytes(f"made-up change {rng.random()}\n".encode())
            os.chmod(path, rng.choice(FILE_MODES))
        elif choice == 2 and not path.is_symlink():
            os.chmod(path, rng.choice(DIR_MODES if _is_folder(path) else FILE_MODES))
        elif choice in (3, 4):
            _gone(path)
        elif choice == 5:
            _gone(path)
            if rng.random() < 0.5:
                # A folder with a file in it, in place of what was there,
                # is put back in steps a kill can come between.
                path.mkdir()
                if rng.random() < 0.5:
                    (path / "inside.txt").write_bytes(b"made-up file inside\n")
                os.chmod(path, rng.choice(DIR_MODES))
            else:
                os.symlink(f"made-up/{rng.randrange(9)}", path)
        else:
            _gone(path)
            path.write_bytes(b"made-up file in its place\n")
    finally:
        close()


def _random_tree(rng: random.Random, work: Path) -> None:
    folders = [work]
    for _ in range(rng.randrange(1, 5)):
        folder = rng.choice(folders) / f"d{len(folders)}"
        folder.mkdir()
        folders.append(folder)
    for place in range(rng.randrange(1, 8)):
        (rng.choice(folders) / f"f{place}.txt").write_bytes(
            f"made-up {place}\n".encode()
        )
    if rng.random() < 0.5:
        os.symlink("f0.txt", rng.choice(folders) / "link")
    for path in sorted(work.rglob("*"), reverse=True):
        if path.is_symlink():
            continue
        os.chmod(path, rng.choice(DIR_MODES if _is_folder(path) else FILE_MODES))


def _pass(undo: Undoing, countdown: Countdown, written: Written) -> bool:
    """Carry the undo on once. Say whether the pass was killed."""
    deps = replace(
        undo.deps,
        undoer=KilledUndoer(undo.undoer, countdown, written),
        ledger=KilledLedger(undo.loop.ledger, countdown),
    )
    view = view_of(undo.events())
    assert not isinstance(view, Failure)
    if view.pending_undo is None:
        return False
    try:
        ended = run(finish_undo(SESSION, view, view.pending_undo, deps))
    except Killed:
        return True
    assert ended is None, ended
    return False


def undo_killed(seed: int, tmp_path: Path) -> None:
    """Run one seed: a random folder, random commands, an undo killed once or twice."""
    rng = random.Random(seed)
    undo = undoing(tmp_path)
    _random_tree(rng, undo.work)
    was = tree(undo.work)
    effects = [
        undo.command(lambda work: _random_change(rng, work))
        for _ in range(rng.randrange(1, 4))
    ]
    plan = undo.plan()
    assert {item.heading for item in plan.items} == {"will_undo"}, plan
    undo.saved(plan)
    writes = 3 * len(plan.items) + 4 * sum(len(item.paths) for item in plan.items)
    written = Written()
    kills = 2 if rng.random() < 0.3 else 1
    for _ in range(kills):
        countdown = Countdown(rng.randint(1, writes + 1), rng.random() < 0.5)
        _pass(undo, countdown, written)
    assert not _pass(undo, Countdown(0, False), written)
    assert tree(undo.work) == was
    for effect in effects:
        assert undo.row(effect.effect_id).state == "undone"
    own = [row for row in undo.rows() if row.action.tool == "undo"]
    assert [row.state for row in own] == ["done"] * len(plan.items)
    [ended] = undo.of_type("effects_undone")
    assert ended.payload["undone"] == [item.effect_id for item in plan.items]
    # A folder's mode may be set again after a kill. A file's bytes, a link
    # and a removal never are.
    contents = [(path, made) for path, made in written.done if not _is_mode(made)]
    assert len(contents) == len(set(contents)), contents


def _is_mode(made: Entry | None) -> bool:
    return made is not None and made.kind == "dir"


@pytest.mark.parametrize("seed", range(SEEDS))
def test_an_undo_killed_at_any_write_is_finished_by_the_next_pass(
    seed: int, tmp_path: Path
) -> None:
    undo_killed(seed, tmp_path)


def test_a_pass_after_a_kill_before_finish_writes_nothing(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    (undo.work / "shelf").mkdir()
    (undo.work / "shelf" / "a.txt").write_bytes(b"made-up words\n")
    os.chmod(undo.work / "shelf", 0o555)
    was = tree(undo.work)

    def changed(work: Path) -> None:
        close = _open(work / "shelf")
        (work / "shelf" / "a.txt").write_bytes(b"made-up change\n")
        (work / "shelf" / "b.txt").write_bytes(b"made-up new file\n")
        close()

    undo.command(changed)
    undo.saved(undo.plan())
    written = Written()
    assert _pass(undo, KillAtFinish(0, False), written)
    assert written.calls > 0
    assert tree(undo.work) == was
    again = Written()
    assert not _pass(undo, Countdown(0, False), again)
    # Every path is in its "before" and the folder at its saved mode, so
    # the row is finished with no write, as its probe says.
    assert again.calls == 0
    assert tree(undo.work) == was


def test_a_folder_given_its_last_mode_before_a_kill_is_carried_on(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    (undo.work / "shelf" / "gone").mkdir(parents=True)
    (undo.work / "shelf" / "gone" / "a.txt").write_bytes(b"made-up words\n")
    os.chmod(undo.work / "shelf" / "gone", 0o555)
    os.chmod(undo.work / "shelf", 0o555)
    was = tree(undo.work)
    undo.command(lambda work: _opened_and_gone(work / "shelf", "gone"))
    undo.saved(undo.plan())
    # The writes: `begin`, the owner's bits on the shelf, the folder made,
    # its file, the folder's last mode, then the shelf's. The kill comes
    # after the folder's last mode, so the next pass meets it read-only.
    assert _pass(undo, Countdown(5, after=True), Written())
    assert os.lstat(undo.work / "shelf" / "gone").st_mode & 0o777 == 0o555
    assert not _pass(undo, Countdown(0, False), Written())
    assert tree(undo.work) == was
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.state == "done"


def _opened_and_gone(folder: Path, name: str) -> None:
    close = _open(folder)
    _gone(folder / name)
    close()


def test_a_folder_left_open_by_a_kill_before_its_close_is_closed_by_the_next_pass(
    tmp_path: Path,
) -> None:
    seen: list[str] = []

    def you_then_kill(path: str) -> None:
        seen.append(path)
        if path == "shelf/c.txt" and seen.count(path) == 1:
            # You write the file just as the undo comes to it.
            (undo.work / "shelf" / "c.txt").write_bytes(b"made-up words of yours\n")
        if path == "shelf" and "shelf/c.txt" in seen and seen.count(path) == 2:
            raise Killed

    undo = undoing(tmp_path, lambda inner: WatchedPutBack(inner, you_then_kill))
    (undo.work / "shelf").mkdir()
    (undo.work / "shelf" / "c.txt").write_bytes(b"made-up words\n")
    os.chmod(undo.work / "shelf", 0o555)

    def changed(work: Path) -> None:
        close = _open(work / "shelf")
        (work / "shelf" / "b.txt").write_bytes(b"made-up new file\n")
        (work / "shelf" / "c.txt").write_bytes(b"made-up change\n")
        close()

    undo.command(changed)
    undo.saved(undo.plan())
    with pytest.raises(Killed):
        undo.finish()
    assert os.lstat(undo.work / "shelf").st_mode & 0o777 == 0o755
    assert undo.finish() is None
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.result is not None
    # The pass that stopped had put b.txt back. The next meets your file
    # first, and still closes the shelf and names b.txt.
    assert own.result.output == {
        "stopped_at": "shelf/c.txt",
        "why": CHANGED_AFTER_PLAN,
        "put_back": ["shelf/b.txt"],
        "left_open": [],
    }
    assert os.lstat(undo.work / "shelf").st_mode & 0o777 == 0o555


def test_a_made_folder_closed_before_a_kill_is_opened_again_for_what_goes_in_it(
    tmp_path: Path,
) -> None:
    modes: list[int] = []

    def watching(path: str) -> None:
        if path == "shelf/gone/a.txt":
            modes.append(os.lstat(undo.work / "shelf" / "gone").st_mode & 0o777)
            if len(modes) == 1:
                raise Killed

    undo = undoing(tmp_path, lambda inner: WatchedPutBack(inner, watching))
    (undo.work / "shelf" / "gone").mkdir(parents=True)
    (undo.work / "shelf" / "gone" / "a.txt").write_bytes(b"made-up words\n")
    os.chmod(undo.work / "shelf" / "gone", 0o555)
    os.chmod(undo.work / "shelf", 0o555)
    was = tree(undo.work)
    undo.command(lambda work: _opened_and_gone(work / "shelf", "gone"))
    undo.saved(undo.plan())
    with pytest.raises(Killed):
        undo.finish()
    # As a close-up after a refused write leaves it, before a kill.
    os.chmod(undo.work / "shelf" / "gone", 0o555)
    assert undo.finish() is None
    assert modes == [0o755, 0o755]
    assert tree(undo.work) == was


@pytest.mark.parametrize("after", [False, True])
@pytest.mark.parametrize("at", range(1, 9))
@pytest.mark.parametrize("kind", ["file", "link"])
def test_a_folder_in_place_of_a_file_killed_at_each_write_is_finished(
    kind: str, at: int, after: bool, tmp_path: Path
) -> None:
    # The writes: `begin`, the folder's owner's bits, its file removed, the
    # file or link made in the folder's place, `finish`, then `mark_undone`.
    # The make removes the folder first, in the same put back, so a kill
    # inside it is played by the test that removes the folder by hand.
    undo = undoing(tmp_path)
    if kind == "file":
        (undo.work / "d").write_bytes(b"made-up words\n")
    else:
        os.symlink("made-up/target", undo.work / "d")
    was = tree(undo.work)

    def folder_in_its_place(work: Path) -> None:
        (work / "d").unlink()
        (work / "d").mkdir()
        (work / "d" / "x.txt").write_bytes(b"made-up file inside\n")

    undo.command(folder_in_its_place)
    undo.saved(undo.plan())
    _pass(undo, Countdown(at, after), Written())
    assert not _pass(undo, Countdown(0, False), Written())
    assert tree(undo.work) == was
    [own] = [row for row in undo.rows() if row.action.tool == "undo"]
    assert own.state == "done", own.result
