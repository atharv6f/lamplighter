"""The copy of the work folder a command may change: its files, and two manifests.

A command can change anything in the work folder, so right before it runs
every file's bytes are kept in the blob store, and a manifest says what
each path was. A second manifest, taken right after, says what each path
became, so an undo can tell what the command changed. Every path is
reached through the work folder's handle, and no link is followed, as the
file tools do.
"""

import asyncio
import hashlib
import json
import os
import stat
from dataclasses import dataclass
from typing import Literal

from lamplighter.adapters.builtin_tools.work_paths import WorkFolder, open_work_folder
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


@dataclass(frozen=True, slots=True)
class _Walked:
    """The manifest's entries by path, and what was read of each file."""

    entries: dict[str, JsonObject]
    files: dict[str, _File]


class FolderCopies:
    """Keeps a copy of the work folder before a command, and its recipe after.

    A copy is never older than the command: it is taken right before it.
    """

    def __init__(self, root: str, blobs: BlobStore) -> None:
        """Copy the work folder at `root`, a resolved path, into `blobs`."""
        self._work = open_work_folder(root)
        self._blobs = blobs

    async def before(self) -> BlobHandle | None | Failure:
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
        if isinstance(saved, Failure) and saved.kind == "too_large":
            return None
        return saved

    async def recipe(self, before: BlobHandle | None) -> JsonObject | None:
        """Walk the folder again, and give the undo recipe of the command that ran.

        It is `no_copy` when either walk was past the bounds. None when the
        "after" manifest could not be saved: the command has run, so its
        result stands, and its undo then says it has no copy.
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
            "before": _handle_json(before),
            "after": _handle_json(after),
        }

    async def _keep(self, path: str, read: _File) -> Kept | Failure:
        """Put one file's bytes in the store unless they are there. Say what is kept."""
        if not read.steady:
            return "changing"
        handle = _handle(read)
        there = await self._blobs.exists(handle)
        if isinstance(there, Failure):
            return there
        if there:
            return "yes"
        data = await asyncio.to_thread(_bytes_of, self._work, path, handle.size)
        if data is None or hashlib.sha256(data).hexdigest() != handle.sha256:
            # It changed since the walk read it.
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


def _handle(read: _File) -> BlobHandle:
    return BlobHandle(read.sha256, read.size, _FILE_TYPE)


def _handle_json(handle: BlobHandle) -> JsonObject:
    return {
        "sha256": handle.sha256,
        "size": handle.size,
        "media_type": handle.media_type,
    }


def _walk(work: WorkFolder) -> _Walked | None:
    """Give every entry below the work folder by its path, or None past the bounds.

    It blocks.
    """
    walked = _Walked({}, {})
    total = 0
    # A handle of its own on the root, so this walk shares no read position.
    folders = [("", os.open(".", _FOLDER_FLAGS, dir_fd=work.fd))]
    try:
        while folders:
            prefix, fd = folders.pop()
            try:
                for name in sorted(os.listdir(fd)):
                    path = prefix + name
                    if not _add(walked, fd, name, path, folders):
                        continue
                    read = walked.files.get(path)
                    total += 0 if read is None else read.size
                    if len(walked.entries) > MOST_ENTRIES or total > MOST_FILE_BYTES:
                        return None
            finally:
                os.close(fd)
    finally:
        for _, fd in folders:
            os.close(fd)
    return walked


def _add(
    walked: _Walked, folder: int, name: str, path: str, folders: list[tuple[str, int]]
) -> bool:
    """Add one entry, and a folder to the walk. False for a name gone already."""
    try:
        seen = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return False
    mode = stat.S_IMODE(seen.st_mode)
    entry: JsonObject = {"kind": "other"}
    if stat.S_ISLNK(seen.st_mode):
        entry = {"kind": "link", "to": os.readlink(name, dir_fd=folder)}
    elif stat.S_ISDIR(seen.st_mode):
        try:
            folders.append((path + "/", os.open(name, _FOLDER_FLAGS, dir_fd=folder)))
            entry = {"kind": "dir", "mode": mode}
        except OSError:
            # A folder that cannot be read cannot be copied whole, so it
            # stays `other`, which an undo refuses to touch.
            pass
    elif stat.S_ISREG(seen.st_mode):
        read = _read_file(folder, name, seen.st_size)
        if read is not None:
            walked.files[path] = read
            entry = {"kind": "file", "mode": mode, "hash": read.check}
    walked.entries[path] = entry
    return True


def _read_file(folder: int, name: str, size: int) -> _File | None:
    """Hash a file, and read it again once if it changed while it was read.

    None when it cannot be opened, or is not a regular file once opened.
    """
    first = _hash_once(folder, name, size)
    if first is None or first.steady:
        return first
    return _hash_once(folder, name, size)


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
    """Read a file the walk found, through the handle, or None when it is gone."""
    *folders, name = path.split("/")
    try:
        fd = os.open(".", _FOLDER_FLAGS, dir_fd=work.fd)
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
    finally:
        os.close(file)
    return b"".join(chunks)
