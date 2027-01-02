"""The copy of the work folder a command may change: its files, and two manifests.

A command can change anything in the work folder, so right before it runs
every file's bytes are kept in the blob store, and a manifest says what
each path was. A second manifest, taken right after, says what each path
became, so an undo can tell what the command changed. Every path is
reached through the work folder's handle, and no link is followed, as the
file tools do.
"""

import asyncio
import errno
import hashlib
import json
import os
import stat
from dataclasses import dataclass
from typing import Literal

from lamplighter.adapters.builtin_tools.work_paths import WorkFolder
from lamplighter.ports import BlobHandle, BlobStore, Failure, JsonObject

# Past either bound a copy would take too long, so no copy is taken.
MOST_ENTRIES = 20_000
MOST_FILE_BYTES = 1 << 30
MANIFEST_TYPE = "application/vnd.lamplighter.manifest+json"
NO_COPY: JsonObject = {"kind": "no_copy", "v": 1}
_FILE_TYPE = "application/octet-stream"
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
# No blocking, so a named pipe is opened at once and then seen not to be a file.
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
_CHUNK = 1_048_576

type Kept = Literal["yes", "secret", "too_large", "changing"]


@dataclass(frozen=True, slots=True)
class _File:
    """What one read of a file found: its two hashes, and whether it held still.

    `check` is the file tools' check hash, which the manifest holds, and
    `sha256` the blob store's name for the same bytes.
    """

    check: str
    sha256: str
    size: int
    steady: bool


@dataclass(slots=True)
class _Walked:
    """The manifest's entries by path, what was read of each file, and their size.

    `size` adds up each file's size as the walk first saw it, before any
    read, so a file past the bound is never hashed.
    """

    entries: dict[str, JsonObject]
    files: dict[str, _File]
    size: int = 0


@dataclass(frozen=True, slots=True)
class FolderCopy:
    """The copy taken before a command: its manifest, and what it could not keep.

    `not_kept` are the whole paths of the files and folders whose bytes are not in
    the store, so no undo could put them back. `entries` are the manifest's.
    """

    manifest: BlobHandle
    not_kept: tuple[str, ...]
    entries: dict[str, JsonObject]


class FolderCopies:
    """Keeps a copy of the work folder before a command, and its recipe after.

    A copy is never older than the command: it is taken right before it.
    """

    def __init__(self, work: WorkFolder, blobs: BlobStore) -> None:
        """Copy the work folder `work` is a handle on into `blobs`.

        The caller opened the handle, and closes it.
        """
        self._work = work
        self._blobs = blobs

    async def fits(self) -> bool:
        """Say whether a copy of the folder would be inside the bounds, reading none."""
        return await asyncio.to_thread(_fits, self._work)

    async def before(self) -> FolderCopy | None | Failure:
        """Keep each file not yet in the store, and save the "before" manifest.

        None when the folder or its manifest is past the bounds, and the
        command runs with no copy. A store that refuses a file for a secret
        or its size is said in the file's entry. Any other failure of the
        store is returned, before the command runs.
        """
        walked = await asyncio.to_thread(_walk, self._work)
        if walked is None:
            return None
        for path, read in sorted(walked.files.items()):
            kept = await self._keep(path, read)
            if isinstance(kept, Failure):
                return kept
            blob = _handle_json(_handle(read)) if kept == "yes" else None
            entry = {**walked.entries[path], "kept": kept, "blob": blob}
            walked.entries[path] = entry
        saved = await self._save(walked.entries)
        if isinstance(saved, Failure):
            return None if saved.kind == "too_large" else saved
        lost = [path for path, each in walked.entries.items() if _is_lost(each)]
        return FolderCopy(
            saved, tuple(f"{self._work.root}/{path}" for path in lost), walked.entries
        )

    async def recipe(self, before: FolderCopy | None) -> JsonObject | None:
        """Walk the folder again, and give the undo recipe of the command that ran.

        It is `no_copy` when either walk was past the bounds. None when the
        "after" manifest could not be saved: the command has run, so its
        result stands. An effect with no recipe is one undo says it has no
        copy of, and the run's reply says so under "Cannot undo". `changed`
        says whether the command left the folder another than it was.
        """
        if before is None:
            return NO_COPY
        walked = await asyncio.to_thread(_walk, self._work)
        if walked is None:
            return NO_COPY
        after = await self._save(walked.entries)
        if isinstance(after, Failure):
            return None
        return {
            "kind": "restore_tree",
            "v": 1,
            "root": self._work.root,
            "before": _handle_json(before.manifest),
            "after": _handle_json(after),
            "changed": any(
                differ(before.entries.get(path), walked.entries.get(path))
                for path in before.entries.keys() | walked.entries.keys()
            ),
        }

    async def _keep(self, path: str, read: _File) -> Kept | Failure:
        """Put one file's bytes in the store unless they are there. Say what is kept."""
        if not read.steady:
            return "changing"
        handle = _handle(read)
        # A renew, not a look: a blob already held may be old enough for a
        # sweep to remove before this command's row names it.
        there = await self._blobs.renew(handle)
        if isinstance(there, Failure):
            return there
        if there:
            return "yes"
        data = await asyncio.to_thread(_bytes_of, self._work, path, handle.size)
        if data is None or hashlib.sha256(data).hexdigest() != handle.sha256:
            # It changed since the walk read it, or went, or a second read
            # failed: either way these bytes cannot be kept.
            return "changing"
        saved = await self._blobs.put(data, _FILE_TYPE)
        if isinstance(saved, Failure):
            # The store refuses a file that holds a secret's value as
            # `invalid_input`, and one past its limit as `too_large`.
            if saved.kind == "invalid_input":
                return "secret"
            if saved.kind == "too_large":
                return "too_large"
            return saved
        return "yes"

    async def _save(self, entries: dict[str, JsonObject]) -> BlobHandle | Failure:
        manifest = {"v": 1, "root": self._work.root, "entries": entries}
        # ASCII escapes, so a name that is not UTF-8 is kept exactly.
        text = json.dumps(manifest, sort_keys=True, separators=(",", ":"))
        return await self._blobs.put(text.encode("ascii"), MANIFEST_TYPE)


def differ(one: JsonObject | None, other: JsonObject | None) -> bool:
    """Say whether a command changed a path, comparing its two manifest entries.

    Two `other` entries never differ, so a pipe the command did not touch
    is not its change. `blob` and `kept` say how a copy was kept, and are
    not part of what the path is.
    """
    if one is None or other is None:
        return one is not other
    if one.get("kind") != other.get("kind"):
        return True
    fields = {"dir": ("mode",), "file": ("hash", "mode"), "link": ("to",)}
    return any(
        one.get(name) != other.get(name)
        for name in fields.get(str(one.get("kind")), ())
    )


def _is_lost(entry: JsonObject) -> bool:
    return entry["kind"] == "other" or entry.get("kept", "yes") != "yes"


def _handle(read: _File) -> BlobHandle:
    return BlobHandle(read.sha256, read.size, _FILE_TYPE)


def _handle_json(handle: BlobHandle) -> JsonObject:
    return {
        "sha256": handle.sha256,
        "size": handle.size,
        "media_type": handle.media_type,
    }


def folder_entries(work: WorkFolder) -> dict[str, JsonObject] | None:
    """Give every entry below the work folder by its path, or None past the bounds.

    The entries are a manifest's, with no `blob` and no `kept`. It blocks.
    """
    walked = _walk(work)
    return None if walked is None else walked.entries


def path_entry(work: WorkFolder, path: str) -> JsonObject | None:
    """Give one path's entry as a walk lists it, or None when nothing is there.

    Each folder on the way is opened through the work folder's handle and
    no link is followed, so a path below a link or a file has no entry, as
    the walk finds none. A file too large to hash is `other`. It blocks.
    """
    *parts, name = path.split("/")
    fd = work.open_root()
    try:
        for part in parts:
            try:
                inner = os.open(part, _FOLDER_FLAGS, dir_fd=fd)
            except OSError as error:
                # Nothing there, a file there, or a link there.
                if error.errno in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP):
                    return None
                raise
            os.close(fd)
            fd = inner
        return entry_in(fd, name)
    finally:
        os.close(fd)


def entry_in(folder: int, name: str) -> JsonObject | None:
    """Give the entry of one name in an open folder as a walk lists it, or None.

    No link is followed, and a file too large to hash is `other`. It blocks.
    """
    walked = _Walked({}, {})
    folders: list[tuple[str, int]] = []
    _add(walked, folder, name, name, folders)
    for _, opened in folders:
        os.close(opened)
    if walked.size > MOST_FILE_BYTES:
        return {"kind": "other"}
    return walked.entries.get(name)


def _fits(work: WorkFolder) -> bool:
    entries = size = 0
    folders = [work.open_root()]
    try:
        while folders:
            fd = folders.pop()
            try:
                for name in os.listdir(fd):
                    entries += 1
                    size += _size_of(fd, name, folders)
                    if entries > MOST_ENTRIES or size > MOST_FILE_BYTES:
                        return False
            finally:
                os.close(fd)
    finally:
        for fd in folders:
            os.close(fd)
    return True


def _size_of(folder: int, name: str, folders: list[int]) -> int:
    # The bytes of a file, and none for anything else. A folder is opened for the
    # walk. What can't be looked at has no copy either, so it adds nothing.
    try:
        seen = os.stat(name, dir_fd=folder, follow_symlinks=False)
        if stat.S_ISDIR(seen.st_mode):
            folders.append(os.open(name, _FOLDER_FLAGS, dir_fd=folder))
    except OSError:
        return 0
    return seen.st_size if stat.S_ISREG(seen.st_mode) else 0


def _walk(work: WorkFolder) -> _Walked | None:
    """Give every entry below the work folder by its path, or None past the bounds.

    It blocks.
    """
    walked = _Walked({}, {})
    # A handle of its own on the root, so this walk shares no read position.
    folders = [("", work.open_root())]
    try:
        while folders:
            prefix, fd = folders.pop()
            try:
                for name in sorted(os.listdir(fd)):
                    path = prefix + name
                    _add(walked, fd, name, path, folders)
                    if (
                        len(walked.entries) > MOST_ENTRIES
                        or walked.size > MOST_FILE_BYTES
                    ):
                        return None
            finally:
                os.close(fd)
    finally:
        for _, fd in folders:
            os.close(fd)
    return walked


def _add(
    walked: _Walked, folder: int, name: str, path: str, folders: list[tuple[str, int]]
) -> None:
    """Add one entry, and a folder to the walk. A name gone already adds nothing.

    An entry the system will not let the walk read is `other`, which an
    undo refuses to touch, so one odd entry never stops a command.
    """
    try:
        seen = os.stat(name, dir_fd=folder, follow_symlinks=False)
        entry = _entry(walked, folder, name, path, seen, folders)
    except FileNotFoundError:
        return
    except OSError:
        entry = {"kind": "other"}
    if entry is not None:
        walked.entries[path] = entry


def _entry(
    walked: _Walked,
    folder: int,
    name: str,
    path: str,
    seen: os.stat_result,
    folders: list[tuple[str, int]],
) -> JsonObject | None:
    """Give the entry of what `seen` found. None past the bytes bound."""
    mode = stat.S_IMODE(seen.st_mode)
    if stat.S_ISLNK(seen.st_mode):
        return {"kind": "link", "to": os.readlink(name, dir_fd=folder)}
    if stat.S_ISDIR(seen.st_mode):
        try:
            folders.append((path + "/", os.open(name, _FOLDER_FLAGS, dir_fd=folder)))
        except OSError:
            # A folder that cannot be read cannot be copied whole, so it
            # stays `other`, which an undo refuses to touch.
            return {"kind": "other"}
        return {"kind": "dir", "mode": mode}
    if not stat.S_ISREG(seen.st_mode):
        return {"kind": "other"}
    walked.size += seen.st_size
    if walked.size > MOST_FILE_BYTES:
        # Past the bound the walk gives no copy, so no read is wasted.
        return None
    read = _read_file(folder, name, seen.st_size)
    if read is None:
        return {"kind": "other"}
    walked.files[path] = read
    return {"kind": "file", "mode": mode, "hash": read.check}


def _read_file(folder: int, name: str, size: int) -> _File | None:
    """Hash a file, and read it again once if it changed while it was read.

    The second read takes the size the file has then, so a file that grew
    once and then held still is kept. None when it cannot be opened, or is
    not a regular file once opened. A read the system refuses raises, and
    the walk lists the entry as `other`.
    """
    first = _hash_once(folder, name, size)
    if first is None or first.steady:
        return first
    again = os.stat(name, dir_fd=folder, follow_symlinks=False)
    return _hash_once(folder, name, again.st_size)


def _hash_once(folder: int, name: str, size: int) -> _File | None:
    try:
        fd = os.open(name, _FILE_FLAGS, dir_fd=folder)
    except OSError:
        return None
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode):
            return None
        # The prefix of the file tools' `check_hash`, so the two compare.
        check = hashlib.sha256(b"file\x00")
        plain = hashlib.sha256()
        read = 0
        # One byte past the size shows a file that grew.
        while read <= size and (chunk := os.read(fd, min(_CHUNK, size + 1 - read))):
            check.update(chunk)
            plain.update(chunk)
            read += len(chunk)
        closed = os.fstat(fd)
    finally:
        os.close(fd)
    steady = read == size and (opened.st_mtime_ns, opened.st_size) == (
        closed.st_mtime_ns,
        closed.st_size,
    )
    return _File(check.hexdigest(), plain.hexdigest(), read, steady)


def _bytes_of(work: WorkFolder, path: str, size: int) -> bytes | None:
    """Read a file the walk found, through the handle.

    None when it is gone, or can no longer be opened or read.
    """
    *folders, name = path.split("/")
    try:
        fd = work.open_root()
    except OSError:
        return None
    try:
        for part in folders:
            inner = os.open(part, _FOLDER_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = inner
        file = os.open(name, _FILE_FLAGS, dir_fd=fd)
    except OSError:
        return None
    finally:
        os.close(fd)
    try:
        if not stat.S_ISREG(os.fstat(file).st_mode):
            return None
        chunks: list[bytes] = []
        left = size + 1
        while left > 0 and (chunk := os.read(file, min(left, _CHUNK))):
            chunks.append(chunk)
            left -= len(chunk)
    except OSError:
        return None
    finally:
        os.close(file)
    return b"".join(chunks)
