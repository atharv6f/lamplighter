"""Tests of the `undo` command: its arguments, its lock, its question and its yes."""

import argparse
import asyncio
import contextlib
import io
import os
import signal
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters import FakeCompensator, FakeSecrets, SystemClock
from lamplighter.adapters.builtin_tools import closed_web
from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryInbox,
    InMemoryMemoryStore,
    InMemoryOutbox,
)
from lamplighter.adapters.sqlite import SqliteDeletedStore
from lamplighter.app import undo as undo_module
from lamplighter.app.chat import LOCK_HELD, Connectors, Stores
from lamplighter.app.config import load_config
from lamplighter.app.main import builtin_tooling, main, undo_parts
from lamplighter.app.shared_work_folder import SharedWorkFolder
from lamplighter.app.single_instance import lock_store
from lamplighter.app.undo import (
    MOST_PATHS_SHOWN,
    NOTHING_UNDONE,
    UndoParts,
    add_undo_parts,
    undo_command,
)
from lamplighter.core import secret_shape
from lamplighter.core.undo_offer import (
    CUT_OFF,
    SAVED_NOT_FINISHED,
    STOPPED,
    STOPPED_ITEM,
    UNDONE,
)
from lamplighter.core.undo_step import NO_CONNECTORS, save_undo
from lamplighter.ports import (
    BlobStore,
    Compensated,
    Failure,
    JsonObject,
    PutBack,
    Undoer,
)
from tests.open_handles import handles_on
from tests.opened_kit import OpenedInMemory, Rig
from tests.pending_undo_kit import pending_undo
from tests.redaction_kit import NO_SECRETS
from tests.run_history import SESSION
from tests.test_undo_made_up import DELETE, connector_change
from tests.trace_place_kit import ListedFolders
from tests.undo_kit import FailingPutBack, Undoing, tree, undoing

OLD = b"made-up old words\n"
NEW = b"made-up new words\n"
SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"


@dataclass
class Typed:
    """The lines you type, one an answer, and what happens before each."""

    answers: list[str]
    before_each: Callable[[], None] = lambda: None
    asked: int = 0

    def __call__(self) -> str:
        self.asked += 1
        self.before_each()
        return self.answers.pop(0)


@dataclass
class Command:
    """The command's parts on a kit's stores, and what it wrote."""

    undo: Undoing
    store_dir: Path
    typed: Typed = field(default_factory=lambda: Typed([]))
    out: io.StringIO = field(default_factory=io.StringIO)
    errors: io.StringIO = field(default_factory=io.StringIO)
    opened: int = 0
    closed: int = 0
    stores_refused: Failure | None = None
    undoer_refused: Failure | None = None
    undoers_left: int = 0
    connectors: Connectors = Connectors()
    folders: OpenedInMemory = field(default_factory=OpenedInMemory)

    def open_stores(self, folder: Path) -> Stores | Failure:
        assert folder == self.store_dir
        self.opened += 1
        if self.stores_refused is not None:
            return self.stores_refused
        loop = self.undo.loop
        return Stores(
            log=loop.log,
            inbox=InMemoryInbox(100_000),
            outbox=InMemoryOutbox(loop.clock, 100_000),
            ledger=loop.ledger,
            blobs=loop.blobs,
            memory=InMemoryMemoryStore(),
            deleted=SqliteDeletedStore(sqlite3.connect(":memory:")),
            folders=ListedFolders(),
            disk_folders=self.folders,
            looks_secret=secret_shape,
            close=self.close,
        )

    def close(self) -> None:
        self.closed += 1

    def undoer(
        self, blobs: BlobStore
    ) -> contextlib.AbstractContextManager[Undoer] | Failure:
        assert blobs is self.undo.loop.blobs
        if self.undoer_refused is not None:
            return self.undoer_refused
        return HeldUndoer(self)

    def parts(self) -> UndoParts:
        return UndoParts(
            store_dir=self.store_dir,
            open_stores=self.open_stores,
            undoer=self.undoer,
            connectors=lambda: self.connectors,
            clock=self.undo.loop.clock,
            ask=self.typed,
            out=self.out,
            errors=self.errors,
            ids=CountingIds("undo"),
        )

    def ran(self, *words: str) -> int:
        parser = argparse.ArgumentParser()
        add_undo_parts(parser)
        return undo_command(parser.parse_args(list(words)), self.parts())


@dataclass
class HeldUndoer:
    """The kit's undoer as the command's context, counting each time it is left.

    The kit's undoer stays open for the test, so leaving only counts.
    """

    command: Command

    def __enter__(self) -> Undoer:
        return self.command.undo.undoer

    def __exit__(self, *raised: object) -> None:
        self.command.undoers_left += 1


def command(tmp_path: Path, *answers: str) -> Command:
    """Give the command on a session whose one command changed a.txt."""
    undo = undoing(tmp_path)
    (undo.work / "a.txt").write_bytes(OLD)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW))
    return Command(undo, tmp_path / "store", Typed(list(answers)))


def refusing(
    tmp_path: Path, outcome: PutBack | Failure, *answers: str, name: str = "a.txt"
) -> Command:
    """Give the command on a session whose put back of one file gives `outcome`."""
    undo = undoing(tmp_path, lambda inner: FailingPutBack(inner, name, outcome))
    (undo.work / name).write_bytes(OLD)
    undo.command(lambda work: (work / name).write_bytes(NEW))
    return Command(undo, tmp_path / "store", Typed(list(answers)))


def test_a_stopped_path_is_escaped_so_it_adds_no_line(tmp_path: Path) -> None:
    refused = PutBack("failed", "Made-up refusal.")
    made = refusing(tmp_path, refused, "yes\n", name="a\nmade-up.txt")

    assert made.ran(SESSION, "1") == 0

    last = made.out.getvalue().splitlines()[-1]
    assert last.endswith(" at a\\nmade-up.txt: Made-up refusal."), last


def test_an_item_that_stops_is_named_with_where_and_why(tmp_path: Path) -> None:
    made = refusing(tmp_path, PutBack("failed", "Made-up refusal."), "yes\n")
    [row] = made.undo.rows()

    assert made.ran(SESSION, "1") == 0

    assert made.out.getvalue().endswith(
        UNDONE.format(undone=0, left=1)
        + "\n"
        + STOPPED.format(count=1)
        + "\n"
        + STOPPED_ITEM.format(
            effect_id=row.effect_id, path="a.txt", why="Made-up refusal."
        )
        + "\n"
    )
    assert STOPPED_ITEM.format(effect_id=7, path="a.txt", why="Made-up.") == (
        "  effect 7 at a.txt: Made-up."
    )


def test_a_failure_after_the_yes_says_the_yes_is_kept_and_the_next_undo_ends_it(
    tmp_path: Path,
) -> None:
    failure = Failure("unavailable", "none", "Made-up store failure.", "test")
    made = refusing(tmp_path, failure, "yes\n")
    inner = cast(FailingPutBack, made.undo.undoer).inner

    assert made.ran(SESSION, "1") == 1

    assert made.errors.getvalue() == f"Made-up store failure. {SAVED_NOT_FINISHED}\n"
    assert len(made.undo.of_type("undo_planned")) == 1
    made.undo.undoer = inner
    made.out = io.StringIO()
    assert made.ran(SESSION, "1") == 0
    assert made.out.getvalue() == CUT_OFF.format(undone=1, left=0) + "\n"
    assert (made.undo.work / "a.txt").read_bytes() == OLD


def test_a_cut_off_undo_that_fails_again_says_the_yes_is_still_kept(
    tmp_path: Path,
) -> None:
    failure = Failure("unavailable", "none", "Made-up store failure.", "test")
    made = refusing(tmp_path, failure)
    made.undo.saved(made.undo.plan())

    assert made.ran(SESSION, "1") == 1

    assert made.errors.getvalue() == f"Made-up store failure. {SAVED_NOT_FINISHED}\n"
    assert made.typed.asked == 0


def test_a_yes_puts_the_run_back_and_says_how_it_ended(tmp_path: Path) -> None:
    made = command(tmp_path, "yes\n")

    assert made.ran(SESSION, "1") == 0

    out = made.out.getvalue()
    assert out.startswith(f"Undo of run 1 of session {SESSION}: 1 effect.\n")
    assert "Type yes to undo the 1, or anything else to leave it.\n" in out
    assert out.endswith(UNDONE.format(undone=1, left=0) + "\n")
    assert made.errors.getvalue() == ""
    assert (made.undo.work / "a.txt").read_bytes() == OLD
    assert (made.opened, made.closed) == (1, 1)
    assert made.undoers_left == 1


def test_any_other_answer_undoes_nothing(tmp_path: Path) -> None:
    made = command(tmp_path, "y\n")

    assert made.ran(SESSION, "1") == 0

    assert made.out.getvalue().endswith(NOTHING_UNDONE + "\n")
    # The undoer is closed on this way out too.
    assert made.undoers_left == 1
    assert (made.undo.work / "a.txt").read_bytes() == NEW
    assert made.undo.of_type("undo_planned") == []


def test_a_plan_with_nothing_to_undo_asks_nothing(tmp_path: Path) -> None:
    made = command(tmp_path)
    (made.undo.work / "a.txt").write_bytes(b"made-up words you wrote\n")

    assert made.ran(SESSION, "1") == 0

    assert made.out.getvalue().endswith("Nothing can be undone.\n")
    assert made.typed.asked == 0


def test_a_folder_changed_before_the_yes_shows_the_new_plan_and_asks_again(
    tmp_path: Path,
) -> None:
    made = command(tmp_path, "yes\n", "yes\n")
    (made.undo.work / "b.txt").write_bytes(OLD)
    made.undo.command(lambda work: (work / "b.txt").write_bytes(NEW))

    def first_you_change_b() -> None:
        if made.typed.asked == 1:
            (made.undo.work / "b.txt").write_bytes(b"made-up words you wrote\n")

    made.typed.before_each = first_you_change_b

    assert made.ran(SESSION, "1") == 0

    out = made.out.getvalue()
    # The first plan undoes both, the second only the one still as it was.
    assert "Type yes to undo the 2, or anything else to leave it." in out
    assert "Type yes to undo the 1, or anything else to leave it." in out
    assert out.endswith(UNDONE.format(undone=1, left=1) + "\n")
    assert made.typed.asked == 2
    assert (made.undo.work / "a.txt").read_bytes() == OLD
    assert (made.undo.work / "b.txt").read_bytes() == b"made-up words you wrote\n"
    assert len(made.undo.of_type("undo_planned")) == 1


def test_a_cut_off_undo_is_finished_first_with_no_question(tmp_path: Path) -> None:
    made = command(tmp_path)
    made.undo.saved(made.undo.plan())

    assert made.ran(SESSION, "1") == 0

    assert made.out.getvalue() == CUT_OFF.format(undone=1, left=0) + "\n"
    assert made.typed.asked == 0
    assert (made.undo.work / "a.txt").read_bytes() == OLD


def test_an_item_lists_its_first_paths_unless_you_ask_for_all(tmp_path: Path) -> None:
    count = MOST_PATHS_SHOWN + 2

    def many(work: Path) -> None:
        for number in range(count):
            (work / f"made-up-{number:03}.txt").write_bytes(NEW)

    shown: dict[str, str] = {}
    for words in ((), ("--all",)):
        folder = tmp_path / ("all" if words else "first")
        folder.mkdir()
        made = Command(undoing(folder), folder / "store", Typed(["no\n"]))
        made.undo.command(many)
        assert made.ran(SESSION, "1", *words) == 0
        shown["all" if words else "first"] = made.out.getvalue()

    assert shown["first"].count("    remove ") == MOST_PATHS_SHOWN
    assert "    and 2 more\n" in shown["first"]
    assert shown["all"].count("    remove ") == count
    assert "more\n" not in shown["all"]


def test_a_refused_plan_is_written_to_errors(tmp_path: Path) -> None:
    made = command(tmp_path)

    assert made.ran(SESSION, "5") == 1

    assert made.errors.getvalue() == f"Session {SESSION} has no run 5.\n"
    assert made.out.getvalue() == ""
    assert made.closed == 1


@pytest.mark.parametrize(
    ("words", "message"),
    [
        ((SESSION,), "Name the run to undo, as the footer of its reply does."),
        (
            (SESSION, "--and-later"),
            "Name the run to undo, as the footer of its reply does.",
        ),
        ((SESSION, "1", "--effect", "3"), "Name a run or an effect, not both."),
        (
            (SESSION, "--and-later", "--effect", "3"),
            "Name a run or an effect, not both.",
        ),
        (("sess a", "1"), "The session id 'sess a' breaks the id rule."),
    ],
)
def test_arguments_that_name_no_scope_are_refused_before_the_store_is_opened(
    tmp_path: Path, words: tuple[str, ...], message: str
) -> None:
    made = command(tmp_path)

    assert made.ran(*words) == 1

    assert made.errors.getvalue() == message + "\n"
    assert made.opened == 0


def test_an_effect_is_undone_alone(tmp_path: Path) -> None:
    made = command(tmp_path, "yes\n")
    (made.undo.work / "b.txt").write_bytes(OLD)
    newer = made.undo.command(lambda work: (work / "b.txt").write_bytes(NEW))

    assert made.ran(SESSION, "--effect", str(newer.effect_id)) == 0

    assert made.out.getvalue().startswith(
        f"Undo of effect {newer.effect_id} of session {SESSION}: 1 effect.\n"
    )
    assert (made.undo.work / "a.txt").read_bytes() == NEW
    assert (made.undo.work / "b.txt").read_bytes() == OLD


def test_a_store_another_process_holds_is_not_opened(tmp_path: Path) -> None:
    made = command(tmp_path, "yes\n")
    held = lock_store(made.store_dir)
    assert held is not None
    try:
        assert made.ran(SESSION, "1") == 1
    finally:
        os.close(held)

    assert made.errors.getvalue() == LOCK_HELD + "\n"
    assert made.opened == 0
    assert (made.undo.work / "a.txt").read_bytes() == NEW


def test_the_lock_is_let_go_when_the_command_ends(tmp_path: Path) -> None:
    made = command(tmp_path, "no\n")
    assert made.ran(SESSION, "1") == 0

    held = lock_store(made.store_dir)

    assert held is not None
    os.close(held)


def test_a_store_that_does_not_open_is_refused(tmp_path: Path) -> None:
    made = command(tmp_path)
    made.stores_refused = Failure("unavailable", "none", "Made-up refusal.", "test")

    assert made.ran(SESSION, "1") == 1

    assert made.errors.getvalue() == "Made-up refusal.\n"
    assert made.closed == 0


def test_a_work_folder_that_does_not_open_is_refused_and_the_store_closed(
    tmp_path: Path,
) -> None:
    made = command(tmp_path)
    made.undoer_refused = Failure("invalid_input", "none", "Made-up refusal.", "test")
    before = tree(made.undo.work)

    assert made.ran(SESSION, "1") == 1

    assert made.errors.getvalue() == "Made-up refusal.\n"
    assert made.closed == 1
    assert tree(made.undo.work) == before


def settings(tmp_path: Path, work: Path) -> str:
    # In a folder of its own, since no tool folder may be in the settings'.
    (tmp_path / "settings").mkdir()
    path = tmp_path / "settings" / "lamplighter.toml"
    text = SETTINGS.read_text()
    text = text.replace('dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"')
    text = text.replace('"~/lamplighter-work"', f'"{work}"')
    # Never your own folder: its connectors would be read.
    own = 'own_dir = "~/.config/lamplighter"'
    assert own in text
    text = text.replace(own, f'own_dir = "{tmp_path / "own"}"')
    path.write_text(text)
    return str(path)


def test_the_entry_point_refuses_a_store_that_is_not_there(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = settings(tmp_path, tmp_path / "work")

    assert main(["--config", config, "undo", SESSION, "1"], FakeSecrets({})) == 1

    state = tmp_path / "store" / "state.db"
    assert capsys.readouterr().err == f"There is no store at {state}.\n"
    assert not (tmp_path / "store").exists()


def test_the_entry_point_refuses_a_work_folder_that_is_not_there(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    work = tmp_path / "work"
    config = settings(tmp_path, work)
    (tmp_path / "store").mkdir(mode=0o700)
    (tmp_path / "store" / "state.db").touch()

    assert main(["--config", config, "undo", SESSION, "1"], FakeSecrets({})) == 1

    assert capsys.readouterr().err == (
        f"The work folder {work} could not be opened: No such file or directory.\n"
    )


def test_the_entry_point_finishes_a_cut_off_undo_on_the_real_store(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = settings(tmp_path, tmp_path / "work")
    path = pending_undo(load_config(Path(config)), SESSION)

    assert main(["--config", config, "undo", SESSION, "1"], FakeSecrets({})) == 0

    assert capsys.readouterr().out == CUT_OFF.format(undone=1, left=0) + "\n"
    assert path.read_bytes() == OLD


def test_main_s_undoer_holds_the_work_folder_only_while_the_command_runs(
    tmp_path: Path,
) -> None:
    config = load_config(Path(settings(tmp_path, tmp_path / "work")))
    (tmp_path / "work").mkdir()
    work = Path(config.tools.work_dir)
    parts = undo_parts(config, FakeSecrets({}), NO_SECRETS)

    opened = parts.undoer(InMemoryBlobStore(10_000))
    assert not isinstance(opened, Failure), opened
    with opened as undoer:
        assert handles_on(work) == 1
        now = asyncio.run(undoer.now())
    assert not isinstance(now, Failure), now
    assert handles_on(work) == 0


def test_the_built_in_tools_give_the_undoer_of_their_work_folder(
    tmp_path: Path,
) -> None:
    config = load_config(Path(settings(tmp_path, tmp_path / "work")))
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "a.txt").write_bytes(OLD)
    blobs = InMemoryBlobStore(10_000)

    work = SharedWorkFolder(config.tools.work_dir)
    with contextlib.closing(
        builtin_tooling(config, SystemClock(), closed_web(), work)(blobs)
    ) as built:
        assert built.undoer is not None
        now = asyncio.run(built.undoer.now())
    assert not isinstance(now, Failure), now
    assert list(now) == ["a.txt"]


def test_a_connector_change_is_made_up_for_and_its_sessions_ended_after(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    connector_change(undo)
    made = Command(undo, tmp_path / "store", Typed(["yes\n"]))
    fake = FakeCompensator({"notes": ["delete_note"]})
    ended: list[asyncio.AbstractEventLoop] = []
    during: list[asyncio.AbstractEventLoop] = []

    async def close() -> None:
        ended.append(asyncio.get_running_loop())

    async def compensate(recipe: JsonObject) -> Compensated | Failure:
        during.append(asyncio.get_running_loop())
        return await fake.compensate(recipe)

    made.connectors = Connectors(close=close, compensator=Calling(compensate))

    assert made.ran(SESSION, "1") == 0

    assert "make up for it: notes delete_note" in made.out.getvalue()
    assert fake.calls == [DELETE]
    # The sessions end once, in the loop the call ran in.
    assert ended == during and len(ended) == 1


def test_a_connector_change_with_no_connectors_says_nothing_was_sent(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    connector_change(undo)
    made = Command(undo, tmp_path / "store", Typed(["yes\n"]))

    assert made.ran(SESSION, "1") == 0

    assert NO_CONNECTORS in made.out.getvalue()
    assert undo.rows()[0].state == "done"


@dataclass
class Calling:
    """A compensator that is one function. Satisfies Compensator."""

    call: Callable[[JsonObject], Awaitable[Compensated | Failure]]

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        return await self.call(recipe)


def test_a_close_cut_short_kills_the_local_servers(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    connector_change(undo)
    made = Command(undo, tmp_path / "store", Typed(["yes\n"]))
    killed: list[str] = []

    async def cut_short() -> None:
        # As a second Ctrl-C cuts the clean end short.
        raise KeyboardInterrupt

    made.connectors = Connectors(
        close=cut_short,
        kill=lambda: killed.append("killed"),
        compensator=FakeCompensator({"notes": ["delete_note"]}),
    )

    with pytest.raises(KeyboardInterrupt):
        made.ran(SESSION, "1")

    assert killed == ["killed"]


@pytest.mark.parametrize("ending", [signal.SIGTERM, signal.SIGHUP])
def test_a_kill_during_the_undo_kills_the_local_servers_and_leaves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: signal.Signals
) -> None:
    undo = undoing(tmp_path)
    connector_change(undo)
    made = Command(undo, tmp_path / "store", Typed(["yes\n"]))
    seen: list[object] = []
    fake = FakeCompensator({"notes": ["delete_note"]})

    async def compensate(recipe: JsonObject) -> Compensated | Failure:
        os.kill(os.getpid(), ending)
        # The handler runs once the loop has control again.
        await asyncio.sleep(0.05)
        return await fake.compensate(recipe)

    monkeypatch.setattr(undo_module.os, "_exit", seen.append)
    made.connectors = Connectors(
        kill=lambda: seen.append("killed"), compensator=Calling(compensate)
    )

    made.ran(SESSION, "1")

    assert seen[:2] == ["killed", 128 + ending]
    # The handlers are gone once the command ends.
    assert signal.getsignal(ending) in (signal.SIG_DFL, signal.default_int_handler)


@pytest.mark.parametrize("cut_off", [False, True])
def test_a_file_in_a_folder_you_opened_is_put_back_with_no_service(
    tmp_path: Path, cut_off: bool
) -> None:
    rig = Rig(tmp_path)
    rig.opened.now(rig.yours, "change")
    rig.write(rig.file)
    made = Command(rig.undo, tmp_path / "store", Typed(["yes\n"]), folders=rig.opened)
    if cut_off:
        # The yes was saved, and the process killed before anything was put back.
        events = asyncio.run(rig.undo.loop.events(SESSION))
        saved = asyncio.run(save_undo(events, rig.offered(), rig.undo.undo_deps))
        assert isinstance(saved, int), saved
    # The command is given an undoer on the work folder alone.
    assert rig.work_folder_undoer is not None
    rig.undo.undoer = rig.work_folder_undoer
    assert made.ran(SESSION, "1") == 0, made.errors.getvalue()
    assert Path(rig.file).read_text() == "old words\n"
