"""The promises of the undo port: what `now` sees, and what `put_back` does."""

import asyncio
import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.builtin_tools import BuiltinUndoer
from lamplighter.adapters.builtin_tools.file_change import check_hash
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.ports import BlobHandle, Entry, Failure, PutBack, Undoer
from tests.closed_at_end import close_at_end

OLD = b"Made-up words that were there.\n"
NEW = b"Made-up words a command wrote.\n"


class Copies(InMemoryBlobStore):
    """The store an undoer reads copies from, which a test can make fail."""

    down = False
    on_get: Callable[[], None] | None = None

    async def get(self, handle: BlobHandle) -> bytes | Failure:
        if self.on_get is not None:
            self.on_get()
        if self.down:
            return Failure("unavailable", "none", "The made-up store is down.", "test")
        return await super().get(handle)


@dataclass(frozen=True)
class Held:
    """An undoer on a work folder, the folder, and the store it reads copies from."""

    undoer: Undoer
    work: Path
    blobs: Copies

    def keep(self, data: bytes) -> BlobHandle:
        """Keep bytes in the store, as a copy before a command does."""
        handle = asyncio.run(self.blobs.put(data, "application/octet-stream"))
        assert isinstance(handle, BlobHandle)
        return handle


def _builtin(root: Path) -> Held:
    work = root / "work"
    work.mkdir()
    blobs = Copies(16_000_000)
    undoer = BuiltinUndoer(str(work.resolve()), blobs)
    close_at_end(undoer.close)
    return Held(undoer, work, blobs)


KINDS: dict[str, Callable[[Path], Held]] = {"builtin": _builtin}


@pytest.fixture(params=list(KINDS.values()), ids=list(KINDS))
def held(request: pytest.FixtureRequest, tmp_path: Path) -> Held:
    return request.param(tmp_path)


def now(held: Held) -> dict[str, Entry]:
    entries = asyncio.run(held.undoer.now())
    assert isinstance(entries, dict), entries
    return entries


def put_back(
    held: Held, path: str, after: Entry | None, before: Entry | None
) -> PutBack:
    result = asyncio.run(held.undoer.put_back(path, after, before))
    assert isinstance(result, PutBack), result
    return result


def file(
    data: bytes, mode: int | None = 0o644, blob: BlobHandle | None = None
) -> Entry:
    return Entry("file", mode=mode, hash=check_hash(data), blob=blob)


def written(held: Held, path: str, data: bytes, mode: int = 0o644) -> None:
    (held.work / path).write_bytes(data)
    os.chmod(held.work / path, mode)


def test_now_lists_files_folders_and_links_and_follows_no_link(
    held: Held, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_bytes(b"Made-up words outside.\n")
    (held.work / "d").mkdir(mode=0o750)
    os.chmod(held.work / "d", 0o750)
    written(held, "d/a.txt", OLD, 0o600)
    os.symlink(str(outside), held.work / "out")
    assert now(held) == {
        "d": Entry("dir", mode=0o750),
        "d/a.txt": file(OLD, 0o600),
        "out": Entry("link", to=str(outside)),
    }


def test_a_file_is_put_back_from_its_copy_and_a_second_time_is_already(
    held: Held,
) -> None:
    written(held, "a.txt", NEW)
    before = file(OLD, blob=held.keep(OLD))
    assert put_back(held, "a.txt", file(NEW), before) == PutBack("done")
    assert (held.work / "a.txt").read_bytes() == OLD
    assert put_back(held, "a.txt", file(NEW), before) == PutBack("already")
    assert not any(name.endswith(".lamplighter-new") for name in os.listdir(held.work))


def test_a_path_that_is_neither_side_is_left_as_it_is(held: Held) -> None:
    written(held, "a.txt", b"Made-up words you wrote since.\n")
    before = file(OLD, blob=held.keep(OLD))
    assert put_back(held, "a.txt", file(NEW), before) == PutBack("changed_since")
    assert (held.work / "a.txt").read_bytes() == b"Made-up words you wrote since.\n"


def test_a_file_the_command_made_is_removed(held: Held) -> None:
    written(held, "made.txt", NEW)
    assert put_back(held, "made.txt", file(NEW), None) == PutBack("done")
    assert not (held.work / "made.txt").exists()
    assert put_back(held, "made.txt", file(NEW), None) == PutBack("already")


def test_a_folder_is_made_with_its_mode_and_an_empty_one_removed(held: Held) -> None:
    assert put_back(held, "d", None, Entry("dir", mode=0o750)) == PutBack("done")
    assert now(held) == {"d": Entry("dir", mode=0o750)}
    assert put_back(held, "d", Entry("dir", mode=0o750), None) == PutBack("done")
    assert now(held) == {}


def test_a_folder_that_still_holds_a_path_is_not_removed(held: Held) -> None:
    (held.work / "d").mkdir()
    os.chmod(held.work / "d", 0o755)
    written(held, "d/kept.txt", OLD)
    result = put_back(held, "d", Entry("dir", mode=0o755), None)
    assert result.outcome == "failed" and result.why is not None
    assert (held.work / "d" / "kept.txt").read_bytes() == OLD


def test_a_link_is_put_back_by_its_text(held: Held) -> None:
    written(held, "l", NEW)
    assert put_back(held, "l", file(NEW), Entry("link", to="a.txt")) == PutBack("done")
    assert os.readlink(held.work / "l") == "a.txt"


def test_a_change_of_mode_alone_needs_no_copy(held: Held) -> None:
    written(held, "a.txt", OLD, 0o755)
    result = put_back(held, "a.txt", file(OLD, 0o755), file(OLD, 0o600))
    assert result == PutBack("done")
    assert now(held)["a.txt"] == file(OLD, 0o600)


def test_a_file_with_no_mode_in_its_recipe_keeps_the_mode_it_has(held: Held) -> None:
    written(held, "a.txt", NEW, 0o640)
    before = file(OLD, mode=None, blob=held.keep(OLD))
    assert put_back(held, "a.txt", file(NEW, mode=None), before) == PutBack("done")
    assert now(held)["a.txt"] == file(OLD, 0o640)


def test_a_file_in_the_way_of_a_folder_is_removed(held: Held) -> None:
    written(held, "d", NEW)
    result = put_back(held, "d", file(NEW), Entry("dir", mode=0o700))
    assert result == PutBack("done")
    assert now(held) == {"d": Entry("dir", mode=0o700)}


def test_a_folder_with_only_the_owner_s_bits_added_is_still_its_side(
    held: Held,
) -> None:
    # An undo cut off after it added the owner's bits, and before the end.
    (held.work / "d").mkdir()
    os.chmod(held.work / "d", 0o700)
    after, before = Entry("dir", mode=0o500), Entry("dir", mode=0o555)
    assert put_back(held, "d", after, before) == PutBack("done")
    assert now(held) == {"d": before}


def test_nothing_in_a_git_folder_is_ever_written(held: Held) -> None:
    (held.work / ".Git").mkdir()
    written(held, ".Git/config", NEW)
    before = file(OLD, blob=held.keep(OLD))
    result = put_back(held, ".Git/config", file(NEW), before)
    assert result.outcome == "failed"
    assert (held.work / ".Git" / "config").read_bytes() == NEW


def test_a_copy_the_store_lost_fails_and_changes_nothing(held: Held) -> None:
    written(held, "a.txt", NEW)
    lost = BlobHandle(hashlib.sha256(OLD).hexdigest(), len(OLD), "text/plain")
    result = put_back(held, "a.txt", file(NEW), file(OLD, blob=lost))
    assert result == PutBack("failed", "the copy of its bytes is gone")
    assert (held.work / "a.txt").read_bytes() == NEW


def test_a_link_put_in_place_of_a_folder_leads_no_write_out(
    held: Held, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "x.txt").write_bytes(NEW)
    os.symlink(str(outside), held.work / "d")
    before = file(OLD, blob=held.keep(OLD))
    assert put_back(held, "d/x.txt", file(NEW), before) == PutBack("changed_since")
    # Below a link there is nothing, as the walk sees it, so a removal is done.
    assert put_back(held, "d/x.txt", file(NEW), None) == PutBack("already")
    assert (outside / "x.txt").read_bytes() == NEW


def test_a_store_that_fails_is_returned(held: Held) -> None:
    written(held, "a.txt", NEW)
    before = file(OLD, blob=held.keep(OLD))
    held.blobs.down = True
    result = asyncio.run(held.undoer.put_back("a.txt", file(NEW), before))
    assert isinstance(result, Failure) and result.kind == "unavailable"
    assert (held.work / "a.txt").read_bytes() == NEW


def test_a_path_already_back_is_already_though_its_copy_is_gone(held: Held) -> None:
    written(held, "a.txt", OLD)
    lost = BlobHandle(hashlib.sha256(OLD).hexdigest(), len(OLD), "text/plain")
    result = put_back(held, "a.txt", file(NEW), file(OLD, blob=lost))
    assert result == PutBack("already")


def test_a_path_changed_while_its_copy_was_read_is_left_as_it_is(held: Held) -> None:
    written(held, "a.txt", NEW)
    before = file(OLD, blob=held.keep(OLD))
    held.blobs.on_get = lambda: written(held, "a.txt", b"Made-up words you wrote.\n")
    assert put_back(held, "a.txt", file(NEW), before) == PutBack("changed_since")
    assert (held.work / "a.txt").read_bytes() == b"Made-up words you wrote.\n"


def test_an_empty_folder_in_the_way_of_a_file_is_removed(held: Held) -> None:
    (held.work / "a.txt").mkdir()
    os.chmod(held.work / "a.txt", 0o755)
    before = file(OLD, blob=held.keep(OLD))
    assert put_back(held, "a.txt", Entry("dir", mode=0o755), before) == PutBack("done")
    assert (held.work / "a.txt").read_bytes() == OLD


def test_a_folder_s_mode_alone_is_put_back(held: Held) -> None:
    (held.work / "d").mkdir()
    os.chmod(held.work / "d", 0o700)
    after, before = Entry("dir", mode=0o700), Entry("dir", mode=0o750)
    assert put_back(held, "d", after, before) == PutBack("done")
    assert now(held) == {"d": before}


def test_a_path_that_leaves_the_work_folder_is_a_bug(held: Held) -> None:
    with pytest.raises(ValueError, match="not a path below the work folder"):
        asyncio.run(held.undoer.put_back("../x.txt", None, file(OLD)))


@pytest.mark.parametrize(
    ("now_mode", "after", "before"),
    [
        # A read-only folder an undo added the owner's bits to, to write in.
        (0o755, Entry("dir", mode=0o755), Entry("dir", mode=0o555)),
        # A folder made with the owner's bits only, before its mode was set.
        (0o700, None, Entry("dir", mode=0o500)),
    ],
)
def test_a_folder_with_the_owner_s_bits_added_gets_its_own_mode_back(
    held: Held, now_mode: int, after: Entry | None, before: Entry
) -> None:
    (held.work / "d").mkdir()
    os.chmod(held.work / "d", now_mode)
    assert put_back(held, "d", after, before) == PutBack("done")
    assert now(held) == {"d": before}
    assert put_back(held, "d", after, before) == PutBack("already")


def test_a_path_a_kill_left_between_two_writes_is_carried_on(held: Held) -> None:
    # Each was cut off after the old entry went and before the new one came.
    before = file(OLD, blob=held.keep(OLD))
    assert put_back(held, "l", file(NEW), Entry("link", to="a.txt")) == PutBack("done")
    assert put_back(held, "f", Entry("dir", mode=0o755), before) == PutBack("done")
    (held.work / "d").mkdir()
    os.chmod(held.work / "d", 0o700)
    assert put_back(held, "d", file(NEW), Entry("dir", mode=0o750)) == PutBack("done")
    assert now(held) == {
        "d": Entry("dir", mode=0o750),
        "f": file(OLD),
        "l": Entry("link", to="a.txt"),
    }


def test_a_file_gone_where_a_file_was_put_is_changed_since(held: Held) -> None:
    before = file(OLD, blob=held.keep(OLD))
    assert put_back(held, "a.txt", file(NEW), before) == PutBack("changed_since")
    assert now(held) == {}


def test_a_file_under_the_name_a_copy_is_written_to_first_is_kept(held: Held) -> None:
    written(held, "a.txt", NEW)
    written(held, "a.txt.lamplighter-new", b"Made-up words of another file.\n")
    result = put_back(held, "a.txt", file(NEW), file(OLD, blob=held.keep(OLD)))
    assert result.outcome == "failed"
    assert (held.work / "a.txt").read_bytes() == NEW
    beside = (held.work / "a.txt.lamplighter-new").read_bytes()
    assert beside == b"Made-up words of another file.\n"


def test_a_copy_a_kill_left_before_its_rename_is_taken_over(held: Held) -> None:
    written(held, "a.txt", NEW)
    written(held, "a.txt.lamplighter-new", OLD)
    result = put_back(held, "a.txt", file(NEW), file(OLD, blob=held.keep(OLD)))
    assert result == PutBack("done")
    assert now(held) == {"a.txt": file(OLD)}


def test_a_link_in_place_of_a_folder_leads_no_file_made_out(
    held: Held, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(str(outside), held.work / "d")
    result = put_back(held, "d/x.txt", None, file(OLD, blob=held.keep(OLD)))
    assert result.outcome == "failed"
    assert os.listdir(outside) == []


def test_a_folder_with_more_than_the_owner_s_bits_is_no_half_made_one(
    held: Held,
) -> None:
    (held.work / "d").mkdir()
    os.chmod(held.work / "d", 0o750)
    result = put_back(held, "d", None, Entry("dir", mode=0o755))
    assert result == PutBack("changed_since")
    assert now(held) == {"d": Entry("dir", mode=0o750)}


def entry_of(held: Held, path: str) -> Entry | None:
    return asyncio.run(held.undoer.entry_of(path))


def test_entry_of_gives_a_path_as_now_lists_it(held: Held, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_bytes(b"Made-up words outside.\n")
    (held.work / "d").mkdir()
    os.chmod(held.work / "d", 0o750)
    written(held, "d/a.txt", OLD, 0o600)
    os.symlink(str(outside), held.work / "out")
    listed = now(held)
    for path in ("d", "d/a.txt", "out"):
        assert entry_of(held, path) == listed[path]
    assert entry_of(held, "d/gone.txt") is None


def test_entry_of_never_reads_through_a_link(held: Held, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_bytes(b"Made-up words outside.\n")
    os.symlink(str(outside), held.work / "out")
    assert entry_of(held, "out/secret.txt") is None
