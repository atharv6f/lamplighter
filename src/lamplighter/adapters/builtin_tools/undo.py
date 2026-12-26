"""The undoer of the built-in tools: their recipes as change sets, and paths put back.

A file tool's recipe names one file, and a command's names the two
manifests of the work folder taken around it. Every path is reached
through the work folder's handle with no link followed, as the file tools
reach theirs, so a link planted in the folder cannot lead a write out of it.
"""

import asyncio
import contextlib
import errno
import json
import os
import stat
from typing import Any, Literal, cast

from lamplighter.adapters.builtin_tools.file_change import NEW_SUFFIX, write_beside
from lamplighter.adapters.builtin_tools.tree_copy import (
    MOST_ENTRIES,
    entry_in,
    folder_entries,
    path_entry,
)
from lamplighter.adapters.builtin_tools.work_paths import WorkFolder
from lamplighter.ports import (
    BlobHandle,
    BlobStore,
    ChangeSet,
    Effect,
    Entry,
    Failure,
    JsonObject,
    PathChange,
    PutBack,
    entries_match,
    from_stored,
    is_blob_damage,
    on_the_way,
)

NO_COPY = "it has no copy of what was there"
ON_ITS_PAGE = "the skill's page keeps the old text"
TOO_LARGE = "the folder was too large to copy"
ANOTHER_FOLDER = "it changed another work folder"
GIT = "it changed git's own files"
NOT_A_FILE = "it changed something that is not a file, a folder or a link"
NOT_KEPT = {
    "secret": "a file it changed holds a secret, so no copy was kept",
    "too_large": "a file it changed was too large to keep",
    "changing": "a file it changed was being written while it was copied",
}
FOLDER_TOO_LARGE = (
    f"The work folder has more than {MOST_ENTRIES:,} entries or 1 GiB, so undo"
    " cannot check it."
)
_SOURCE = "Undoer/builtin"
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
# An entry opened only to set its mode: a pipe put there since the read
# opens without waiting for a writer, and is then refused.
_MODE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


class BuiltinUndoer:
    """Undoes what the built-in tools did in one work folder. Satisfies Undoer."""

    def __init__(self, work: WorkFolder, blobs: BlobStore) -> None:
        """Work in the folder `work` is a handle on, with its copies in `blobs`.

        The caller opened the handle, and closes it.
        """
        self._work = work
        self._blobs = blobs

    async def changes(self, effect: Effect) -> ChangeSet | Failure:
        """Give the paths undoing the effect would put back, or why it cannot."""
        recipe = effect.undo
        if recipe is None:
            return ChangeSet(reason=NO_COPY)
        if recipe.get("kind") == "no_copy":
            return ChangeSet(reason=TOO_LARGE)
        if recipe.get("kind") == "skill_page":
            return ChangeSet(reason=ON_ITS_PAGE)
        if recipe.get("root") != self._work.root:
            return ChangeSet(reason=ANOTHER_FOLDER)
        if recipe.get("kind") in ("remove_file", "restore_file"):
            changes = _file_tool_change(recipe, effect.probe)
            return ChangeSet(reason=NO_COPY) if changes is None else _checked(changes)
        if recipe.get("kind") == "restore_tree":
            return await self._command_changes(recipe)
        return ChangeSet(reason=NO_COPY)

    async def now(self) -> dict[str, Entry] | Failure:
        """Give every entry of the work folder now, by its path, hashes only."""
        entries = await asyncio.to_thread(folder_entries, self._work)
        if entries is None:
            return Failure(
                kind="too_large",
                effect="none",
                message=FOLDER_TOO_LARGE,
                source=_SOURCE,
            )
        return {path: _entry_of(raw) for path, raw in entries.items()}

    async def entry_of(self, path: str) -> Entry | None:
        """Give the path's entry now, hash and all, or None when nothing is there."""
        _parts(path)
        now = await asyncio.to_thread(_now_at, self._work, path)
        return Entry("other") if isinstance(now, PutBack) else now

    async def put_back(
        self, path: str, after: Entry | None, before: Entry | None
    ) -> PutBack | Failure:
        """Make the path its `before` side, when it is now its `after` side."""
        parts = _parts(path)
        if _in_git(path):
            return PutBack("failed", f"{path} is in git's own files")
        now = await asyncio.to_thread(_now_at, self._work, path)
        if isinstance(now, PutBack):
            return now
        if entries_match(now, before):
            return PutBack("already")
        if not on_the_way(now, after, before):
            return PutBack("changed_since")
        data = await self._bytes_for(after, before)
        if isinstance(data, PutBack | Failure):
            return data
        return await asyncio.to_thread(_make, self._work, parts, after, before, data)

    async def _command_changes(self, recipe: JsonObject) -> ChangeSet | Failure:
        before = await self._manifest(recipe.get("before"))
        after = await self._manifest(recipe.get("after"))
        if isinstance(before, Failure):
            return before
        if isinstance(after, Failure):
            return after
        if before is None or after is None:
            return ChangeSet(reason=NO_COPY)
        changed = sorted(
            path
            for path in before.keys() | after.keys()
            if _differ(before.get(path), after.get(path))
        )
        reason = _command_reason(changed, before, after)
        if reason is not None:
            return ChangeSet(reason=reason)
        return ChangeSet(
            changes=tuple(
                PathChange(path, _side(before.get(path)), _side(after.get(path)))
                for path in changed
            )
        )

    async def _manifest(self, value: object) -> dict[str, JsonObject] | None | Failure:
        # None for a manifest the store no longer has, or holds damaged:
        # there is then no copy. Any other failure may pass, so it is given.
        handle = _handle(value)
        if handle is None:
            return None
        data = await self._blobs.get(handle)
        if isinstance(data, Failure):
            return None if is_blob_damage(data) else data
        # The store checked the bytes against the handle, so they are the
        # manifest the command saved.
        return cast(dict[str, JsonObject], json.loads(data)["entries"])

    async def _bytes_for(
        self, after: Entry | None, before: Entry | None
    ) -> bytes | None | PutBack | Failure:
        # Only a file whose bytes differ from the after side's needs its copy.
        if before is None or before.kind != "file":
            return None
        if after is not None and after.kind == "file" and after.hash == before.hash:
            return None
        if before.blob is None:
            return PutBack("failed", "no copy of its bytes was kept")
        data = await self._blobs.get(before.blob)
        if isinstance(data, Failure) and is_blob_damage(data):
            return PutBack("failed", "the copy of its bytes is gone")
        return data


def _file_tool_change(
    recipe: JsonObject, probe: JsonObject | None
) -> tuple[PathChange, ...] | None:
    """Give the one path a file tool changed, from its probe. None when unreadable."""
    if probe is None or probe.get("kind") != "file_hash":
        return None
    path, old, new = probe.get("path"), probe.get("before"), probe.get("after")
    if not (isinstance(path, str) and isinstance(new, str)):
        return None
    after = Entry("file", hash=new)
    if recipe.get("kind") == "remove_file":
        return (PathChange(path, None, after),)
    blob = _handle(recipe.get("blob"))
    if not isinstance(old, str) or blob is None:
        return None
    return (PathChange(path, Entry("file", hash=old, blob=blob), after),)


def _checked(changes: tuple[PathChange, ...]) -> ChangeSet:
    if any(_in_git(change.path) for change in changes):
        return ChangeSet(reason=GIT)
    return ChangeSet(changes=changes)


def _in_git(path: str) -> bool:
    # Case is not compared, as macOS does not: `.GIT` is the same folder.
    return any(part.lower() == ".git" for part in path.split("/"))


def _command_reason(
    changed: list[str], before: dict[str, JsonObject], after: dict[str, JsonObject]
) -> str | None:
    """Give the first reason a command's changes cannot be undone, or None."""
    if any(_in_git(path) for path in changed):
        return GIT
    for path in changed:
        sides = (before.get(path), after.get(path))
        if any(side is not None and side.get("kind") == "other" for side in sides):
            return NOT_A_FILE
    for path in changed:
        old = before.get(path)
        if old is not None and old.get("kind") == "file" and old.get("kept") != "yes":
            return NOT_KEPT.get(str(old.get("kept")), NO_COPY)
    return None


def _differ(one: JsonObject | None, other: JsonObject | None) -> bool:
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


def _side(raw: JsonObject | None) -> Entry | None:
    return None if raw is None else _entry_of(raw)


def _entry_of(raw: JsonObject) -> Entry:
    """Read a manifest's entry. Its `kind` is one the walk writes."""
    fields = cast(dict[str, Any], raw)
    mode, hash_, to = fields.get("mode"), fields.get("hash"), fields.get("to")
    return Entry(
        kind=fields["kind"],
        mode=mode if type(mode) is int else None,
        hash=hash_ if isinstance(hash_, str) else None,
        to=to if isinstance(to, str) else None,
        blob=_handle(fields.get("blob")),
    )


def _handle(value: object) -> BlobHandle | None:
    if not isinstance(value, dict):
        return None
    try:
        return from_stored(BlobHandle, cast(dict[str, Any], value))
    except ValueError:
        return None


def _parts(path: str) -> list[str]:
    """Split a path from a manifest or a probe. Any other form is a bug."""
    parts = path.split("/")
    if path.startswith("/") or any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"not a path below the work folder: {path!r}")
    return parts


def _now_at(work: WorkFolder, path: str) -> Entry | None | PutBack:
    """Read the path as it is now. It blocks."""
    try:
        raw = path_entry(work, path)
    except OSError as error:
        return PutBack("failed", f"{path} could not be read: {error.strerror}")
    return None if raw is None else _entry_of(raw)


def _make(
    work: WorkFolder,
    parts: list[str],
    after: Entry | None,
    before: Entry | None,
    data: bytes | None,
) -> PutBack:
    """Make the path its `before` side, after reading it once more. It blocks.

    The read again closes the time since the first read, while the bytes
    were fetched, and it reads through the same handle the writes go
    through, so a folder moved since cannot pass it. Each step is forced
    to the drive with its folder.
    """
    path = "/".join(parts)
    try:
        folder = _open_parent(work, parts)
    except OSError as error:
        return PutBack(
            "failed", f"the folder of {path} could not be opened: {error.strerror}"
        )
    try:
        return _make_in(folder, parts[-1], path, after, before, data)
    except OSError as error:
        return PutBack("failed", f"{path} could not be put back: {error.strerror}")
    finally:
        os.close(folder)


def _make_in(
    folder: int,
    name: str,
    path: str,
    after: Entry | None,
    before: Entry | None,
    data: bytes | None,
) -> PutBack:
    """Guard and write the one name in its open folder. It raises OSError."""
    raw = entry_in(folder, name)
    now = None if raw is None else _entry_of(raw)
    if entries_match(now, before):
        return PutBack("already")
    if not on_the_way(now, after, before):
        return PutBack("changed_since")
    if data is not None and _beside_taken(folder, name, before):
        return PutBack("failed", f"{path}{NEW_SUFFIX} is in the way of its copy")
    _put(folder, name, now, before, data)
    os.fsync(folder)
    return PutBack("done")


def _beside_taken(folder: int, name: str, before: Entry | None) -> bool:
    """Say whether the name a file is written under first holds something else.

    A kill between the write and the rename leaves the very bytes to put
    back there, which the write may take over. Anything else is a path of
    the folder that no change names, so it is not removed.
    """
    raw = entry_in(folder, name + NEW_SUFFIX)
    if raw is None:
        return False
    return not (
        before is not None
        and raw.get("kind") == "file"
        and raw.get("hash") == before.hash
    )


def _put(
    folder: int, name: str, now: Entry | None, before: Entry | None, data: bytes | None
) -> None:
    """Turn the entry `now` into `before`. It raises OSError when the system refuses."""
    if before is None:
        _remove(folder, name, now)
    elif before.kind == "dir":
        _put_folder(folder, name, now, before)
    elif before.kind == "file":
        _put_file(folder, name, now, before, data)
    else:
        _remove(folder, name, now)
        os.symlink(str(before.to), name, dir_fd=folder)


def _put_folder(folder: int, name: str, now: Entry | None, before: Entry) -> None:
    if now is None or now.kind != "dir":
        _remove(folder, name, now)
        os.mkdir(name, 0o700, dir_fd=folder)
    # A folder in a manifest always has a mode.
    _set_mode(folder, name, cast(int, before.mode), "dir")


def _put_file(
    folder: int, name: str, now: Entry | None, before: Entry, data: bytes | None
) -> None:
    # A file the file tools wrote has no mode in its recipe, and keeps the
    # mode it has now. Its two sides are files, so the guard found a file.
    mode = before.mode if before.mode is not None else cast(Entry, now).mode
    mode = cast(int, mode)
    if data is None:
        # Only the mode differs: the bytes there are the ones to put back.
        _set_mode(folder, name, mode, "file")
        return
    if now is not None and now.kind == "dir":
        os.rmdir(name, dir_fd=folder)
    write_beside(folder, name, data, mode)
    try:
        os.rename(name + NEW_SUFFIX, name, src_dir_fd=folder, dst_dir_fd=folder)
    except OSError:
        # The file beside is this write's own, and would be left as a path.
        with contextlib.suppress(OSError):
            os.unlink(name + NEW_SUFFIX, dir_fd=folder)
        raise


def _remove(folder: int, name: str, now: Entry | None) -> None:
    # A folder is removed only when empty: the plan saw to it that every
    # path in it is removed first.
    if now is None:
        return
    if now.kind == "dir":
        os.rmdir(name, dir_fd=folder)
    else:
        os.unlink(name, dir_fd=folder)


def _set_mode(folder: int, name: str, mode: int, kind: Literal["dir", "file"]) -> None:
    """Set the mode of the folder or file under the name, never of a link.

    It goes through a handle opened with no link followed, since Linux has
    no `chmod` that leaves a link alone. Every entry that gets here was
    read by the guard, a folder opened and a file hashed, so it opens.
    """
    fd = os.open(name, _MODE_FLAGS, dir_fd=folder)
    try:
        found = os.fstat(fd).st_mode
        if kind == "dir" and not stat.S_ISDIR(found):
            raise OSError(errno.EINVAL, "it is no longer a folder")
        if kind == "file" and not stat.S_ISREG(found):
            raise OSError(errno.EINVAL, "it is no longer a file")
        os.fchmod(fd, mode)
    finally:
        os.close(fd)


def _open_parent(work: WorkFolder, parts: list[str]) -> int:
    fd = work.open_root()
    for part in parts[:-1]:
        try:
            inner = os.open(part, _FOLDER_FLAGS, dir_fd=fd)
        except OSError:
            os.close(fd)
            raise
        os.close(fd)
        fd = inner
    return fd
