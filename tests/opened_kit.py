"""The folders of this Mac you opened, in memory, and the file tools in real ones."""

import contextlib
from collections.abc import Generator
from pathlib import Path

from lamplighter.adapters.builtin_tools import HIDDEN_NAMES, BuiltinTools
from lamplighter.app.folder_handles import handle_on, undoer_on
from lamplighter.app.opened_folders import (
    FileToolsInFolders,
    OpenedFolders,
    UndoInFolders,
)
from lamplighter.core.disk_folders import Places
from lamplighter.core.undo_offer import undo_offered
from lamplighter.core.undo_plan import UndoPlan
from lamplighter.ports import (
    Action,
    DiskFolder,
    EffectResult,
    Failure,
    FolderAccess,
    JsonObject,
    Plan,
    ToolResult,
    Undoer,
    effect_key,
)
from tests.builtin_kit import tools_on
from tests.run_history import SESSION
from tests.undo_kit import RUN, Undoing, run, undoing

AT = "2026-12-27T09:00:00.000Z"
OLD, NEW = "old words\n", "new words\n"


class OpenedInMemory:
    """The open folders as a test sets them. A DiskFolderStore."""

    def __init__(self) -> None:
        """Start with none open."""
        self.folders: tuple[DiskFolder, ...] | Failure = ()

    def now(self, path: Path, access: FolderAccess) -> None:
        """Have this one folder open, and no other."""
        self.folders = (DiskFolder(str(path), access, AT),)

    async def all(self) -> tuple[DiskFolder, ...] | Failure:
        """Give what the test set, which may be a failure."""
        return self.folders


class Rig:
    """A home folder with a work folder and a folder of yours in it, and the tools."""

    def __init__(self, tmp_path: Path) -> None:
        self.home = tmp_path.resolve() / "home"
        self.yours = self.home / "Documents" / "Taxes"
        self.yours.mkdir(parents=True)
        (self.yours / "a.txt").write_text(OLD)
        self.opened = OpenedInMemory()
        self.places = Places(
            str(self.home), str(self.home / "work"), (str(self.home / "Lamp"),)
        )

        self.work_folder_undoer: Undoer | None = None

        def undo_too(undoer: Undoer) -> Undoer:
            self.work_folder_undoer = undoer
            return UndoInFolders(undoer, self.opened, lambda path: self.undoer(path))

        self.undo: Undoing = undoing(self.home, undoer=undo_too)
        blobs = self.undo.loop.blobs
        self.undoer = undoer_on(blobs)

        @contextlib.contextmanager
        def on(path: str) -> Generator[BuiltinTools]:
            with handle_on(path):
                yield tools_on(Path(path), blobs=blobs, never_searched=HIDDEN_NAMES)

        self.on = on
        self.tools = FileToolsInFolders(
            tools_on(self.undo.work, blobs=blobs),
            OpenedFolders(self.opened, self.places),
            on,
        )

    @property
    def file(self) -> str:
        return str(self.yours / "a.txt")

    def call(self, name: str, **arguments: str) -> ToolResult:
        found = run(self.tools.call(name, dict(arguments)))
        assert isinstance(found, ToolResult), found
        return found

    def plan(self, name: str, **arguments: str) -> Plan | ToolResult | Failure:
        return run(self.tools.plan(name, dict(arguments)))

    def write(self, path: str, content: str = NEW) -> None:
        """Write a file as a run does, with its row in the ledger."""
        given: JsonObject = {"path": path, "content": content}
        plan = run(self.tools.plan("write_file", given))
        assert isinstance(plan, Plan), plan
        self.undo.commands += 1
        seq = 100 + self.undo.commands
        action = Action(
            session_id=SESSION,
            reply_seq=seq,
            call_index=0,
            attempt=0,
            tool="write_file",
            args=given,
            action_class="reversible_write",
            target=plan.target,
            effect_key=effect_key(SESSION, seq, 0, 0),
            action_hash="a" * 64,
            outward=False,
            seen_by_others=False,
        )
        ledger = self.undo.loop.ledger
        begun = run(ledger.begin(action, plan.probe, plan.undo))
        assert not isinstance(begun, Failure), begun
        done = run(self.tools.apply("write_file", given, plan))
        assert isinstance(done, ToolResult) and not done.is_error, done
        ended = EffectResult("done", {"text": done.text})
        assert run(ledger.finish(begun.effect.effect_id, ended)) is None

    def offered(self) -> UndoPlan:
        plan = run(undo_offered(SESSION, RUN, self.undo.undo_deps))
        assert isinstance(plan, UndoPlan), plan
        return plan
