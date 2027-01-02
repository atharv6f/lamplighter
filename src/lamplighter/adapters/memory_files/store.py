"""The memory store on files: one file per item in `items/`, and no index of any kind.

Every call reads the folder, so a change made by another process is seen
at once. Every write takes the lock on `.lock`, writes the item whole to a
`.tmp` beside it with the Mac's full flush, renames it over the item, and
forces the folder. A reader takes no lock: a rename is whole, so a reader
sees the old file or the new one.
"""

import contextlib
import errno
import fcntl
import os
import re
import stat
from collections.abc import Generator
from pathlib import Path

from lamplighter.adapters import drive
from lamplighter.adapters.memory_files.item_file import ItemFile, parse, render
from lamplighter.adapters.memory_files.ranking import rank
from lamplighter.ports import (
    ChangedBy,
    Failure,
    FailureKind,
    MemoryItem,
    StoredItems,
    ThingChange,
    by_problem,
    change_problem,
    fact_change,
    in_use_items,
    is_item_id,
    item_problem,
    with_change,
)

_SOURCE = "MemoryStore/files"
_ITEM_NAME = re.compile(r"m-[0-9a-f]{12}\.md")
_TMP = ".tmp"
# The largest file a write can make is about 170 KiB: an item of 4 KiB and its
# longest list of changes, each naming a client of 256 characters of 12 bytes.
# A larger file is not a memory.
_MOST_FILE_BYTES = 262_144
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


class _Unusable(Exception):
    """The memory folder cannot be used as it is: a link, or not a folder."""


class _Landed(Exception):
    """A write failed after its bytes reached the file, so it may have happened."""

    def __init__(self, error: OSError) -> None:
        super().__init__(error)
        self.error = error


class FileMemoryStore:
    """Memory items as files in `folder`, the store's `memory/`. Satisfies MemoryStore.

    `folder` and its `items/` are made with mode 0700 at the first call.
    """

    def __init__(self, folder: Path) -> None:
        """Keep items in `folder`."""
        self._folder = folder
        self._items = folder / "items"

    async def put(self, item: MemoryItem, by: ChangedBy) -> None | Failure:
        """Save a new item, or change nothing when the same item is saved already."""
        problem = item_problem(item) or by_problem(by)
        if problem is not None:
            return _refused("invalid_input", f"This item cannot be saved: {problem}.")
        try:
            with _locked(self._folder) as items:
                saved = _read(items, f"{item.id}.md")
                if saved is None:
                    changes = (fact_change(None, item, by),)
                    _write(self._items, ItemFile(item, changes))
                    return None
        except (OSError, _Unusable, _Landed) as error:
            return _unavailable(error)
        if isinstance(saved, ItemFile) and saved.item == item:
            return None
        return _refused(
            "conflict", f"An item with the id {item.id} holds other fields."
        )

    async def change(
        self, before: MemoryItem, after: MemoryItem, by: ChangedBy
    ) -> None | Failure:
        """Replace the saved item with `after`, only when it is still `before`."""
        refused = change_problem(before, after) or by_problem(by)
        if refused is not None:
            return _refused("invalid_input", refused)
        try:
            with _locked(self._folder) as items:
                saved = _read(items, f"{after.id}.md")
                if isinstance(saved, ItemFile) and saved.item == after:
                    return None
                if isinstance(saved, ItemFile) and saved.item == before:
                    change = fact_change(before, after, by)
                    changes = with_change(saved.changes, change)
                    _write(self._items, ItemFile(after, changes))
                    return None
        except (OSError, _Unusable, _Landed) as error:
            return _unavailable(error)
        return _refused("conflict", f"The item {after.id} changed since it was read.")

    async def get(self, item_id: str) -> MemoryItem | Failure:
        """Give the saved item with this id, whatever its status."""
        found = self._file(item_id)
        return found if isinstance(found, Failure) else found.item

    async def changes(self, item_id: str) -> tuple[ThingChange, ...] | Failure:
        """Give what changed of the saved item and by whom, oldest first."""
        found = self._file(item_id)
        return found if isinstance(found, Failure) else found.changes

    def _file(self, item_id: str) -> ItemFile | Failure:
        if not is_item_id(item_id):
            return _refused("invalid_input", f"No item has the id {item_id}.")
        try:
            with _opened(self._folder) as items:
                saved = _read(items, f"{item_id}.md")
        except (OSError, _Unusable) as error:
            return _unavailable(error)
        if saved is None:
            return _refused("invalid_input", f"No item has the id {item_id}.")
        if isinstance(saved, str):
            return _refused(
                "invalid_input", f"The item {item_id} cannot be read: {saved}."
            )
        return saved

    async def items(self) -> StoredItems | Failure:
        """Give every item that can be read, sorted by id, and a line for each other."""
        try:
            with _opened(self._folder) as items:
                return _all(items)
        except (OSError, _Unusable) as error:
            return _unavailable(error)

    async def recall(
        self, query: str, k: int, kept_here: bool
    ) -> tuple[MemoryItem, ...] | Failure:
        """Give at most `k` items in use that match the query, best by BM25 first."""
        stored = await self.items()
        if isinstance(stored, Failure):
            return stored
        return rank(query, in_use_items(stored.items, kept_here), k) if k >= 1 else ()


@contextlib.contextmanager
def _opened(folder: Path) -> Generator[int]:
    """Give a descriptor of `items/`, made with its folder if missing, never a link."""
    for path in (folder, folder / "items"):
        _made(path)
    descriptor = os.open(folder / "items", _FOLDER_FLAGS)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


@contextlib.contextmanager
def _locked(folder: Path) -> Generator[int]:
    """Hold the lock of the memory folder for one write, and sweep what a kill left."""
    with _opened(folder) as items:
        lock = os.open(
            folder / ".lock",
            os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o600,
        )
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            _sweep(items)
            yield items
        finally:
            os.close(lock)


def _made(path: Path) -> None:
    # A link could point where a tool can write, so it is never followed.
    # Two processes may make the folder at once, so one already made by
    # the other is checked as any found folder is.
    try:
        os.mkdir(path, 0o700)
        return
    except FileExistsError:
        pass
    found = os.lstat(path)
    if stat.S_ISLNK(found.st_mode):
        raise _Unusable("the memory folder is a link")
    if not stat.S_ISDIR(found.st_mode):
        raise _Unusable(f"{path.name} is not a folder")


def _sweep(items: int) -> None:
    # Only a writer holding the lock makes a `.tmp`, so any found now was
    # left by a kill.
    for name in os.listdir(items):
        if name.endswith(_TMP):
            os.unlink(name, dir_fd=items)


def _all(items: int) -> StoredItems:
    found: list[MemoryItem] = []
    skipped: list[str] = []
    for name in sorted(os.listdir(items)):
        if name.startswith(".") or name.endswith(_TMP):
            continue
        if _ITEM_NAME.fullmatch(name) is None:
            skipped.append(f"{name}: not named by an id")
            continue
        read = _read(items, name)
        if isinstance(read, ItemFile):
            found.append(read.item)
        elif read is not None:
            skipped.append(f"{name}: {read}")
    return StoredItems(tuple(found), tuple(skipped))


def _read(items: int, name: str) -> ItemFile | str | None:
    """Give what one item file holds, the first rule it breaks, or None if missing."""
    try:
        descriptor = os.open(name, _FILE_FLAGS, dir_fd=items)
    except FileNotFoundError:
        return None
    except OSError as error:
        if error.errno == errno.ELOOP:
            return "not a regular file"
        raise
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            return "not a regular file"
        data = os.read(descriptor, _MOST_FILE_BYTES + 1)
    finally:
        os.close(descriptor)
    if len(data) > _MOST_FILE_BYTES:
        return "over 256 KiB"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "not UTF-8"
    return parse(text, name.removesuffix(".md"))


def _write(path: Path, file: ItemFile) -> None:
    final = path / f"{file.item.id}.md"
    temporary = path / f"{file.item.id}.md{_TMP}"
    data = render(file.item, file.changes).encode("utf-8")
    drive.write_flushed(temporary, data, os.O_EXCL | os.O_NOFOLLOW)
    os.rename(temporary, final)
    # Every reader sees the new file from here, so a failure now is not
    # a write that did not happen.
    try:
        drive.flush_folder(path)
    except OSError as error:
        raise _Landed(error) from error


def _refused(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)


def _unavailable(error: OSError | _Unusable | _Landed) -> Failure:
    cause = error.error if isinstance(error, _Landed) else error
    if isinstance(cause, _Unusable):
        reason = str(cause)
    else:
        reason = errno.errorcode.get(cause.errno or 0, "unknown error")
    return Failure(
        kind="unavailable",
        effect="unknown" if isinstance(error, _Landed) else "none",
        message=f"Memory cannot be used: {reason}.",
        source=_SOURCE,
    )
