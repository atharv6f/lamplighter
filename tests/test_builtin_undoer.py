"""The built-in undoer: the change set it reads from each recipe, and its bounds."""

import asyncio
import os
from pathlib import Path

import pytest

from lamplighter.adapters.builtin_tools import BuiltinTools, BuiltinUndoer, tree_copy
from lamplighter.adapters.builtin_tools import undo as builtin_undo
from lamplighter.adapters.builtin_tools.file_change import check_hash
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.ports import (
    BlobHandle,
    BlobStore,
    ChangeSet,
    Effect,
    Entry,
    Failure,
    JsonObject,
    PathChange,
    Plan,
    PutBack,
    ToolResult,
)
from tests.builtin_kit import Counted, planned, tools_on
from tests.store_samples import action
from tests.test_tree_copy import RefusesSecrets

OLD = b"Made-up words that were there.\n"
NEW = b"Made-up words a command wrote.\n"
AT = "2026-11-29T08:00:00.000Z"
SHELL = Plan(target=".", probe=None, undo=None)


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder.resolve()


def row(undo: JsonObject | None, probe: JsonObject | None = None) -> Effect:
    """An effect row that is done, with the recipes a tool gave it."""
    return Effect(
        effect_id=1,
        effect_key="a" * 64,
        action=action("sess-a"),
        state="done",
        probe=probe,
        undo=undo,
        result=None,
        resolution=None,
        begun_at=AT,
        finished_at=AT,
        resolved_at=None,
    )


def ran(tools: BuiltinTools, line: str) -> Effect:
    """Run a command line through the tools, and give its row."""
    result = asyncio.run(tools.apply("shell", {"command": line}, SHELL))
    assert isinstance(result, ToolResult) and not result.is_error, result
    return row(result.undo)


def changes_of(work: Path, blobs: BlobStore, effect: Effect) -> ChangeSet:
    changes = asyncio.run(BuiltinUndoer(str(work), blobs).changes(effect))
    assert isinstance(changes, ChangeSet), changes
    return changes


def reason_of(work: Path, blobs: BlobStore, effect: Effect) -> str | None:
    return changes_of(work, blobs, effect).reason


def test_a_command_s_change_set_holds_each_path_it_changed(work: Path) -> None:
    (work / "a.txt").write_bytes(OLD)
    os.chmod(work / "a.txt", 0o644)
    (work / "same.txt").write_bytes(OLD)
    (work / "m").mkdir()
    os.chmod(work / "m", 0o755)
    blobs = Counted()
    tools = tools_on(work, blobs=blobs, copies=True)
    line = "rm a.txt && mkdir d && chmod 750 d && ln -s same.txt l && chmod 700 m"
    changes = changes_of(work, blobs, ran(tools, line))
    assert changes.reason is None
    assert [c.path for c in changes.changes] == ["a.txt", "d", "l", "m"]
    assert changes.changes[3] == PathChange(
        "m", Entry("dir", mode=0o755), Entry("dir", mode=0o700)
    )
    old = changes.changes[0]
    assert old.after is None and old.before is not None
    assert (old.before.kind, old.before.mode, old.before.hash) == (
        "file",
        0o644,
        check_hash(OLD),
    )
    assert old.before.blob is not None and old.before.blob.size == len(OLD)
    assert changes.changes[1] == PathChange("d", None, Entry("dir", mode=0o750))
    assert changes.changes[2] == PathChange("l", None, Entry("link", to="same.txt"))


def test_a_command_s_change_set_puts_the_folder_back_as_it_was(work: Path) -> None:
    (work / "keep").mkdir()
    (work / "keep" / "a.txt").write_bytes(OLD)
    blobs = Counted()
    tools = tools_on(work, blobs=blobs, copies=True)
    undoer = BuiltinUndoer(str(work), blobs)
    before = asyncio.run(undoer.now())
    effect = ran(tools, "rm -r keep && mkdir -p made/inner && echo new > made/inner/b")
    changes = changes_of(work, blobs, effect).changes
    # Removals deepest first, then what is made shallowest first.
    removals = sorted(
        (c for c in changes if c.before is None), key=_depth, reverse=True
    )
    makes = sorted((c for c in changes if c.before is not None), key=_depth)
    for change in (*removals, *makes):
        put = asyncio.run(undoer.put_back(change.path, change.after, change.before))
        assert put == PutBack("done"), (change.path, put)
    assert asyncio.run(undoer.now()) == before


def _depth(change: PathChange) -> int:
    return change.path.count("/")


def test_a_file_tool_s_change_is_its_one_path(work: Path) -> None:
    (work / "a.txt").write_bytes(OLD)
    blobs = InMemoryBlobStore(16_000_000)
    tools = tools_on(work, blobs=blobs)
    plan = planned(tools, "write_file", path="a.txt", content=NEW.decode())
    changes = changes_of(work, blobs, row(plan.undo, plan.probe))
    assert len(changes.changes) == 1
    change = changes.changes[0]
    assert change.path == "a.txt"
    assert change.after == Entry("file", hash=check_hash(NEW))
    assert change.before is not None and change.before.mode is None
    assert change.before.hash == check_hash(OLD) and change.before.blob is not None


def test_a_file_a_file_tool_made_is_removed_by_its_undo(work: Path) -> None:
    tools = tools_on(work)
    plan = planned(tools, "write_file", path="new.txt", content=NEW.decode())
    changes = changes_of(work, InMemoryBlobStore(1_000), row(plan.undo, plan.probe))
    assert changes.changes == (
        PathChange("new.txt", None, Entry("file", hash=check_hash(NEW))),
    )


def test_an_effect_with_no_recipe_has_no_copy(work: Path) -> None:
    assert reason_of(work, Counted(), row(None)) == builtin_undo.NO_COPY


def test_a_folder_too_large_to_copy_says_so(work: Path) -> None:
    effect = row({"kind": "no_copy", "v": 1})
    assert reason_of(work, Counted(), effect) == builtin_undo.TOO_LARGE


def test_a_recipe_of_another_work_folder_is_not_undone_here(
    work: Path, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    other.mkdir()
    blobs = Counted()
    effect = ran(tools_on(other.resolve(), blobs=blobs, copies=True), "touch x")
    assert reason_of(work, blobs, effect) == builtin_undo.ANOTHER_FOLDER


@pytest.mark.parametrize("folder", [".git", ".GIT", "sub/.git"])
def test_a_change_to_git_s_own_files_is_not_undone(work: Path, folder: str) -> None:
    blobs = Counted()
    tools = tools_on(work, blobs=blobs, copies=True)
    effect = ran(tools, f"mkdir -p {folder} && echo made-up > {folder}/HEAD")
    assert reason_of(work, blobs, effect) == builtin_undo.GIT


def test_a_file_tool_write_in_git_s_files_is_not_undone(work: Path) -> None:
    (work / ".git").mkdir()
    tools = tools_on(work)
    plan = planned(tools, "write_file", path=".git/config", content=NEW.decode())
    reason = reason_of(work, InMemoryBlobStore(1_000), row(plan.undo, plan.probe))
    assert reason == builtin_undo.GIT


def test_a_pipe_the_command_made_is_not_undone(work: Path) -> None:
    blobs = Counted()
    effect = ran(tools_on(work, blobs=blobs, copies=True), "mkfifo p")
    assert reason_of(work, blobs, effect) == builtin_undo.NOT_A_FILE


def test_a_pipe_the_command_did_not_touch_is_no_change(work: Path) -> None:
    os.mkfifo(work / "p")
    blobs = Counted()
    effect = ran(tools_on(work, blobs=blobs, copies=True), "touch x")
    changes = changes_of(work, blobs, effect)
    assert [c.path for c in changes.changes] == ["x"]


def test_a_changed_file_that_held_a_secret_is_not_undone(work: Path) -> None:
    (work / "key.txt").write_bytes(b"made-up-secret\n")
    blobs = RefusesSecrets()
    effect = ran(tools_on(work, blobs=blobs, copies=True), "rm key.txt")
    assert reason_of(work, blobs, effect) == builtin_undo.NOT_KEPT["secret"]


def test_a_secret_the_command_did_not_touch_does_not_block_it(work: Path) -> None:
    (work / "key.txt").write_bytes(b"made-up-secret\n")
    blobs = RefusesSecrets()
    effect = ran(tools_on(work, blobs=blobs, copies=True), "touch x")
    assert [c.path for c in changes_of(work, blobs, effect).changes] == ["x"]


def test_a_manifest_the_store_lost_means_no_copy(work: Path) -> None:
    blobs = Counted()
    effect = ran(tools_on(work, blobs=blobs, copies=True), "touch x")
    assert effect.undo is not None
    before = effect.undo["before"]
    assert isinstance(before, dict)
    del blobs.by_hash[str(before["sha256"])]
    assert reason_of(work, blobs, effect) == builtin_undo.NO_COPY


def test_a_store_that_fails_reading_a_manifest_is_returned(work: Path) -> None:
    class Down(Counted):
        down = False

        async def get(self, handle: BlobHandle) -> bytes | Failure:
            if self.down:
                return Failure("unavailable", "none", "Made-up store down.", "test")
            return await super().get(handle)

    blobs = Down()
    effect = ran(tools_on(work, blobs=blobs, copies=True), "touch x")
    blobs.down = True
    result = asyncio.run(BuiltinUndoer(str(work), blobs).changes(effect))
    assert isinstance(result, Failure) and result.kind == "unavailable"


def test_a_folder_past_the_bounds_cannot_be_checked(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tree_copy, "MOST_ENTRIES", 2)
    for name in ("a", "b", "c"):
        (work / name).write_bytes(OLD)
    result = asyncio.run(BuiltinUndoer(str(work), Counted()).now())
    assert isinstance(result, Failure)
    assert result.message == builtin_undo.FOLDER_TOO_LARGE


def test_a_file_too_large_to_hash_now_is_never_its_side(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tree_copy, "MOST_FILE_BYTES", 10)
    (work / "big.txt").write_bytes(b"x" * 100)
    after = Entry("file", hash=check_hash(b"x" * 100))
    put = asyncio.run(
        BuiltinUndoer(str(work), Counted()).put_back("big.txt", after, None)
    )
    assert put == PutBack("changed_since")
    assert (work / "big.txt").exists()
