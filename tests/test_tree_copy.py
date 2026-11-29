"""The copy of the work folder before a command, and the manifests of its undo."""

import asyncio
import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import FakeExecutor
from lamplighter.adapters.builtin_tools import tree_copy
from lamplighter.adapters.builtin_tools.file_change import check_hash
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.ports import (
    BlobHandle,
    ExecResult,
    Failure,
    JsonObject,
    Plan,
    ToolResult,
)
from tests.builtin_kit import tools_on

PLAN = Plan(target=".", probe=None, undo=None)
FILE = "application/octet-stream"


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder.resolve()


class Counted(InMemoryBlobStore):
    """Blobs in memory, with each put noted, and a hook that runs at `exists`."""

    def __init__(self, limit: int = 16_000_000) -> None:
        super().__init__(limit)
        self.puts: list[bytes] = []
        self.on_exists: Callable[[], None] | None = None

    async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
        self.puts.append(data)
        return await super().put(data, media_type)

    async def exists(self, handle: BlobHandle) -> bool | Failure:
        if self.on_exists is not None:
            self.on_exists()
        return await super().exists(handle)


class RefusesSecrets(Counted):
    """Refuses any bytes that hold the made-up secret, as the scrubbing store does."""

    async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
        if b"made-up-secret" in data:
            return Failure(
                kind="invalid_input",
                effect="none",
                message="It holds a secret.",
                source="test",
            )
        return await super().put(data, media_type)


def command(
    work: Path, line: str, blobs: InMemoryBlobStore | None = None
) -> ToolResult:
    tools = tools_on(work, blobs=blobs or Counted(), copies=True)
    result = asyncio.run(tools.apply("shell", {"command": line}, PLAN))
    assert isinstance(result, ToolResult), result
    return result


def manifest(blobs: InMemoryBlobStore, side: Any) -> dict[str, Any]:
    data = asyncio.run(blobs.get(BlobHandle(**side)))
    assert isinstance(data, bytes), data
    read = json.loads(data)
    assert set(read) == {"v", "root", "entries"} and read["v"] == 1
    return read["entries"]


def handle_of(data: bytes) -> JsonObject:
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "media_type": FILE,
    }


def test_a_command_s_undo_holds_the_folder_before_and_after_it(work: Path) -> None:
    (work / "notes").mkdir(mode=0o750)
    (work / "notes" / "a.txt").write_bytes(b"Made-up note.\n")
    (work / "old.txt").write_bytes(b"Old words.\n")
    os.chmod(work / "old.txt", 0o640)
    blobs = Counted()
    result = command(work, "rm old.txt; mkdir new; echo hi > new/b.txt", blobs)
    undo = result.undo
    assert undo is not None
    assert undo["kind"] == "restore_tree" and undo["v"] == 1
    assert undo["root"] == str(work)
    before = manifest(blobs, undo["before"])
    assert before == {
        "notes": {"kind": "dir", "mode": 0o750},
        "notes/a.txt": {
            "kind": "file",
            "mode": 0o644,
            "hash": check_hash(b"Made-up note.\n"),
            "blob": handle_of(b"Made-up note.\n"),
            "kept": "yes",
        },
        "old.txt": {
            "kind": "file",
            "mode": 0o640,
            "hash": check_hash(b"Old words.\n"),
            "blob": handle_of(b"Old words.\n"),
            "kept": "yes",
        },
    }
    # The old bytes can be read back by their handle.
    kept = asyncio.run(blobs.get(BlobHandle(**before["old.txt"]["blob"])))
    assert kept == b"Old words.\n"
    after = manifest(blobs, undo["after"])
    assert after == {
        "new": {"kind": "dir", "mode": 0o755},
        "new/b.txt": {"kind": "file", "mode": 0o644, "hash": check_hash(b"hi\n")},
        "notes": {"kind": "dir", "mode": 0o750},
        "notes/a.txt": {
            "kind": "file",
            "mode": 0o644,
            "hash": check_hash(b"Made-up note.\n"),
        },
    }


def test_a_link_is_listed_by_its_text_and_never_followed(
    work: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.txt").write_bytes(b"Made-up private words.\n")
    (work / "to-outside").symlink_to(outside)
    (work / "to-file").symlink_to(outside / "private.txt")
    blobs = Counted()
    undo = command(work, "true", blobs).undo
    assert undo is not None
    assert manifest(blobs, undo["before"]) == {
        "to-file": {"kind": "link", "to": str(outside / "private.txt")},
        "to-outside": {"kind": "link", "to": str(outside)},
    }
    assert not any(b"private" in data for data in blobs.puts if b'"v"' not in data)


def test_a_pipe_is_an_entry_of_its_own_kind_and_is_not_read(work: Path) -> None:
    os.mkfifo(work / "pipe")
    blobs = Counted()
    undo = command(work, "true", blobs).undo
    assert undo is not None
    assert manifest(blobs, undo["before"]) == {"pipe": {"kind": "other"}}


def test_a_file_already_in_the_store_is_not_put_again(work: Path) -> None:
    (work / "a.txt").write_bytes(b"Made-up words.\n")
    blobs = Counted()
    command(work, "true", blobs)
    command(work, "true", blobs)
    assert blobs.puts.count(b"Made-up words.\n") == 1


def test_a_file_the_store_refuses_as_a_secret_is_listed_with_no_copy(
    work: Path,
) -> None:
    (work / "key.txt").write_bytes(b"made-up-secret\n")
    blobs = RefusesSecrets()
    undo = command(work, "true", blobs).undo
    assert undo is not None
    entry = manifest(blobs, undo["before"])["key.txt"]
    assert (entry["kept"], entry["blob"]) == ("secret", None)
    assert entry["hash"] == check_hash(b"made-up-secret\n")


def test_a_file_too_large_for_the_store_is_listed_with_no_copy(work: Path) -> None:
    (work / "big.bin").write_bytes(b"x" * 5_000)
    blobs = Counted(limit=4_000)
    undo = command(work, "true", blobs).undo
    assert undo is not None
    entry = manifest(blobs, undo["before"])["big.bin"]
    assert (entry["kept"], entry["blob"]) == ("too_large", None)


def test_a_file_that_changes_before_it_is_kept_is_listed_as_changing(
    work: Path,
) -> None:
    (work / "a.txt").write_bytes(b"First words.\n")
    blobs = Counted()

    def write_again() -> None:
        (work / "a.txt").write_bytes(b"Other words.\n")

    blobs.on_exists = write_again
    undo = command(work, "true", blobs).undo
    assert undo is not None
    entry = manifest(blobs, undo["before"])["a.txt"]
    assert (entry["kept"], entry["blob"]) == ("changing", None)


def test_a_folder_past_the_bounds_gives_no_copy(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tree_copy, "MOST_ENTRIES", 3)
    for name in "abc":
        (work / name).write_bytes(b"Made-up.\n")
    blobs = Counted()
    undo = command(work, "true", blobs).undo
    assert undo is not None and undo["kind"] == "restore_tree"
    (work / "d").write_bytes(b"Made-up.\n")
    puts = len(blobs.puts)
    assert command(work, "true", blobs).undo == {"kind": "no_copy", "v": 1}
    assert len(blobs.puts) == puts


def test_files_past_the_bytes_bound_give_no_copy(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tree_copy, "MOST_FILE_BYTES", 10)
    (work / "a").write_bytes(b"x" * 10)
    undo = command(work, "true").undo
    assert undo is not None and undo["kind"] == "restore_tree"
    (work / "b").write_bytes(b"x")
    assert command(work, "true").undo == {"kind": "no_copy", "v": 1}


def test_a_command_that_grows_the_folder_past_the_bounds_gives_no_copy(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tree_copy, "MOST_ENTRIES", 2)
    assert command(work, "touch a b c").undo == {"kind": "no_copy", "v": 1}


def test_a_stopped_command_has_no_undo(work: Path) -> None:
    stopped = ExecResult(None, 9, b"so far", False, False, True)
    fake = FakeExecutor(work, lambda _: stopped)
    tools = tools_on(work, executor=fake, copies=True)
    result = asyncio.run(tools.apply("shell", {"command": "true"}, PLAN))
    assert isinstance(result, ToolResult)
    assert result.undo is None
    assert result.text.startswith("[stopped before it ended")


def test_a_command_that_timed_out_has_its_undo(work: Path) -> None:
    timed_out = ExecResult(None, 9, b"", False, True, False)
    fake = FakeExecutor(work, lambda _: timed_out)
    tools = tools_on(work, executor=fake, copies=True)
    result = asyncio.run(tools.apply("shell", {"command": "true"}, PLAN))
    assert isinstance(result, ToolResult)
    assert result.undo is not None and result.undo["kind"] == "restore_tree"


def test_a_store_that_fails_stops_the_command_before_it_runs(work: Path) -> None:
    (work / "a.txt").write_bytes(b"Made-up words.\n")

    class Broken(Counted):
        async def exists(self, handle: BlobHandle) -> bool | Failure:
            return Failure(
                kind="unavailable",
                effect="none",
                message="The made-up store is down.",
                source="test",
            )

    fake = FakeExecutor(work, lambda _: ExecResult(0, None, b"", False, False, False))
    tools = tools_on(work, executor=fake, blobs=Broken(), copies=True)
    result = asyncio.run(tools.apply("shell", {"command": "true"}, PLAN))
    assert isinstance(result, Failure) and result.effect == "none"
    assert fake.commands == []


def test_with_no_copies_a_command_has_no_undo_and_nothing_is_kept(
    work: Path,
) -> None:
    (work / "a.txt").write_bytes(b"Made-up words.\n")
    blobs = Counted()
    tools = tools_on(work, blobs=blobs)
    result = asyncio.run(tools.apply("shell", {"command": "true"}, PLAN))
    assert isinstance(result, ToolResult)
    assert result.undo is None
    assert blobs.puts == []


def test_a_command_the_arguments_refuse_takes_no_copy(work: Path) -> None:
    blobs = Counted()
    tools = tools_on(work, blobs=blobs, copies=True)
    result = asyncio.run(tools.apply("shell", {"command": ""}, PLAN))
    assert isinstance(result, ToolResult) and result.is_error
    assert (result.effect, result.undo, blobs.puts) == ("none", None, [])


def test_a_name_outside_ascii_is_kept_exactly(work: Path) -> None:
    (work / "café.txt").write_bytes(b"Made-up.\n")
    blobs = Counted()
    undo = command(work, "true", blobs).undo
    assert undo is not None
    assert list(manifest(blobs, undo["before"])) == ["café.txt"]
