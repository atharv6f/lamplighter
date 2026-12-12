"""The copy of the work folder before a command, and the manifests of its undo."""

import asyncio
import errno
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import FakeExecutor
from lamplighter.adapters.builtin_tools import shell, tree_copy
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
from tests.builtin_kit import Counted, tools_on

PLAN = Plan(target=".", probe=None, undo=None)
FILE = "application/octet-stream"


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder.resolve()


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


class Stalls(Counted):
    """Blobs in memory, where the put numbered `at` waits until it is cancelled."""

    def __init__(self, at: int) -> None:
        super().__init__()
        self.at = at
        self.waiting = asyncio.Event()

    async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
        if len(self.puts) + 1 == self.at:
            self.waiting.set()
            await asyncio.Event().wait()
        return await super().put(data, media_type)


def stopped_at_put(work: Path, at: int) -> tuple[ToolResult, FakeExecutor]:
    """Stop a command while the copy's put numbered `at` waits."""
    blobs = Stalls(at)
    ran = ExecResult(0, None, b"Made-up output.\n", False, False, False)
    fake = FakeExecutor(work, lambda _: ran)
    tools = tools_on(work, executor=fake, blobs=blobs, copies=True)

    async def stop() -> ToolResult | Failure:
        task = asyncio.ensure_future(tools.apply("shell", {"command": "true"}, PLAN))
        await blobs.waiting.wait()
        task.cancel()
        return await task

    result = asyncio.run(stop())
    assert isinstance(result, ToolResult), result
    return result, fake


def test_a_stop_during_the_copy_before_says_nothing_ran(work: Path) -> None:
    (work / "a.txt").write_bytes(b"Made-up words.\n")
    result, fake = stopped_at_put(work, 1)
    assert (result.text, result.effect, result.undo) == (
        shell.NOT_STARTED,
        "none",
        None,
    )
    assert fake.commands == []


def test_a_stop_during_the_copy_after_keeps_the_command_s_result(work: Path) -> None:
    # The folder is empty, so the first put is the "before" manifest and
    # the second the "after" one.
    result, fake = stopped_at_put(work, 2)
    assert result.text == "[exit code 0]\nMade-up output.\n"
    assert (result.effect, result.undo) == ("done", None)
    assert len(fake.commands) == 1


def test_an_entry_the_system_will_not_show_is_listed_as_other(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (work / "locked.txt").write_bytes(b"Made-up words.\n")
    real = os.stat

    def refusing(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        if path == "locked.txt":
            raise PermissionError(13, "Made-up refusal.")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", refusing)
    blobs = Counted()
    undo = command(work, "true", blobs).undo
    assert undo is not None and undo["kind"] == "restore_tree"
    assert manifest(blobs, undo["before"]) == {"locked.txt": {"kind": "other"}}


def test_a_file_that_cannot_be_read_is_listed_as_other(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (work / "a.txt").write_bytes(b"Made-up words.\n")
    real = os.read

    def failing(fd: int, size: int) -> bytes:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(5, "Made-up I/O error.")
        return real(fd, size)

    monkeypatch.setattr(os, "read", failing)
    blobs = Counted()
    undo = command(work, "true", blobs).undo
    assert undo is not None and undo["kind"] == "restore_tree"
    assert manifest(blobs, undo["before"]) == {"a.txt": {"kind": "other"}}


def test_a_file_that_grew_once_while_read_is_kept_as_it_is_then(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = work / "log.txt"
    log.write_bytes(b"one\n")
    real = os.read
    grown: list[bool] = []

    def growing(fd: int, size: int) -> bytes:
        if not grown and stat.S_ISREG(os.fstat(fd).st_mode):
            grown.append(True)
            with log.open("ab") as more:
                more.write(b"two\n")
        return real(fd, size)

    monkeypatch.setattr(os, "read", growing)
    blobs = Counted()
    undo = command(work, "true", blobs).undo
    assert undo is not None
    entry = manifest(blobs, undo["before"])["log.txt"]
    assert entry["kept"] == "yes"
    assert entry["blob"] == handle_of(b"one\ntwo\n")


def test_a_file_past_the_bytes_bound_is_never_read(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tree_copy, "MOST_FILE_BYTES", 10)
    (work / "big.txt").write_bytes(b"x" * 100)
    real = os.read
    reads: list[int] = []

    def counted(fd: int, size: int) -> bytes:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            reads.append(fd)
        return real(fd, size)

    monkeypatch.setattr(os, "read", counted)
    assert command(work, "true").undo == {"kind": "no_copy", "v": 1}
    assert reads == []


def test_a_pipe_put_in_place_of_a_file_is_listed_as_other(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A file the walk saw is swapped for a pipe before it is opened.
    (work / "plain.txt").write_bytes(b"Made-up words.\n")
    os.mkfifo(work / "swapped")
    real = os.stat

    def swapped(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        if path == "swapped":
            return real("plain.txt", *args, **kwargs)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", swapped)
    blobs = Counted()
    undo = command(work, "true", blobs).undo
    assert undo is not None
    assert manifest(blobs, undo["before"])["swapped"] == {"kind": "other"}


def test_a_before_manifest_too_large_to_keep_runs_the_command_with_no_copy(
    work: Path,
) -> None:
    class RefusesManifests(Counted):
        async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
            if media_type == tree_copy.MANIFEST_TYPE:
                return Failure(
                    kind="too_large",
                    effect="none",
                    message="Past the made-up limit.",
                    source="test",
                )
            return await super().put(data, media_type)

    ran = ExecResult(0, None, b"", False, False, False)
    fake = FakeExecutor(work, lambda _: ran)
    tools = tools_on(work, executor=fake, blobs=RefusesManifests(), copies=True)
    result = asyncio.run(tools.apply("shell", {"command": "true"}, PLAN))
    assert isinstance(result, ToolResult)
    assert result.undo == {"kind": "no_copy", "v": 1}
    assert len(fake.commands) == 1


def test_an_after_manifest_the_store_fails_keeps_the_result_with_no_undo(
    work: Path,
) -> None:
    class FailsSecondPut(Counted):
        async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
            if len(self.puts) == 1:
                return Failure(
                    kind="unavailable",
                    effect="none",
                    message="The made-up store is down.",
                    source="test",
                )
            return await super().put(data, media_type)

    ran = ExecResult(0, None, b"Made-up output.\n", False, False, False)
    fake = FakeExecutor(work, lambda _: ran)
    tools = tools_on(work, executor=fake, blobs=FailsSecondPut(), copies=True)
    result = asyncio.run(tools.apply("shell", {"command": "true"}, PLAN))
    assert isinstance(result, ToolResult)
    assert (result.text, result.undo) == ("[exit code 0]\nMade-up output.\n", None)


def _holds_any_name() -> bool:
    # A Mac's disk refuses a name that is not UTF-8, so no work folder
    # there can hold one. The tests' folders are made under the system's
    # temporary folder.
    with tempfile.TemporaryDirectory() as folder:
        try:
            fd = os.open(os.fsencode(folder) + b"/\xe9", os.O_WRONLY | os.O_CREAT)
        except OSError as error:
            if error.errno == errno.EILSEQ or _name_refused(folder, error):
                return False
            raise
        os.close(fd)
        return True


def _name_refused(folder: str, error: OSError) -> bool:
    # A Mac's sandbox, as in the tests wall, refuses a name that is not
    # UTF-8 as not permitted before the disk sees it. A plain name made in
    # the same folder tells that apart from a folder that refuses any write.
    if error.errno != errno.EPERM:
        return False
    os.close(os.open(Path(folder, "plain"), os.O_WRONLY | os.O_CREAT))
    return True


@pytest.mark.skipif(
    not _holds_any_name(), reason="this system refuses a name that is not UTF-8"
)
def test_a_name_that_is_not_utf_8_is_kept_exactly(work: Path) -> None:
    name = b"caf\xe9.txt"
    fd = os.open(os.fsencode(work) + b"/" + name, os.O_WRONLY | os.O_CREAT, 0o600)
    os.close(fd)
    blobs = Counted()
    undo = command(work, "true", blobs).undo
    assert undo is not None and undo["kind"] == "restore_tree"
    assert list(manifest(blobs, undo["before"])) == [os.fsdecode(name)]


def test_a_file_whose_second_read_fails_is_listed_as_changing(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (work / "a.txt").write_bytes(b"Made-up words.\n")
    real = os.read
    reads: list[int] = []

    def failing_later(fd: int, size: int) -> bytes:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            reads.append(fd)
            # The walk's hash reads twice: the bytes, then the end.
            if len(reads) > 2:
                raise OSError(5, "Made-up I/O error.")
        return real(fd, size)

    monkeypatch.setattr(os, "read", failing_later)
    blobs = Counted()
    undo = command(work, "true", blobs).undo
    assert undo is not None
    entry = manifest(blobs, undo["before"])["a.txt"]
    assert (entry["kept"], entry["blob"]) == ("changing", None)
