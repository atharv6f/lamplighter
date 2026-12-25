"""The anchor on your Mac: a folder only root can write. An Anchor.

macOS asks for an administrator's password before anything runs as root,
so a key in this folder was put there by you. The service never writes
it: you put a key in, or take one out, with a command of macOS's own
programs that you run with `sudo` in Terminal.

That holds only if nothing else can write the folder. So the folder,
every folder above it up to `/`, and each key's file must belong to
root, must not be a symbolic link, and must not be writable by their
group or by others. On a Mac an administrator's programs can write some
system folders with no password, which is why this is checked on every
read and not assumed. OpenSSH checks its key files the same way. A
folder that fails takes no key at all.

The check does not read access control lists, which macOS can add to a
file beside its mode bits. Only root can add one to a file root owns.
"""

import asyncio
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.anchor_files import (
    MAX_KEY_FILE_BYTES,
    is_key_name,
    key_in_file,
)
from lamplighter.ports import AnchoredKeys
from lamplighter.ports.owner_records import KeyAnchor

# Built in, never a setting: a setting is a file a program could change.
# `/private/etc` is the real folder behind `/etc`, which is a link.
ADMIN_KEY_FOLDER = Path("/private/etc/lamplighter-handtest/keys")
_ROOT = frozenset({0})
# Write for the group, or for others.
_OTHERS_WRITE = stat.S_IWGRP | stat.S_IWOTH


class AdminKeyFolder:
    """Reads the keys in a folder only root can write. Satisfies Anchor.

    The service reads `ADMIN_KEY_FOLDER`, checked from `/`, owned by
    root. A test gives a folder of its own, checked from a folder it owns,
    with its own user taken as the owner, since it cannot make root's.
    """

    def __init__(
        self,
        folder: Path = ADMIN_KEY_FOLDER,
        top: Path = Path("/"),
        owners: frozenset[int] = _ROOT,
    ) -> None:
        """Read `folder`, checking it and each folder above it up to `top`."""
        self.kind: KeyAnchor = "admin_file"
        self._folder = folder
        self._top = top
        self._owners = owners

    async def read(self) -> AnchoredKeys:
        """Give the keys the folder holds, or none when it cannot be trusted."""
        return await asyncio.to_thread(self._read)

    def _read(self) -> AnchoredKeys:
        for path in _folders_down(self._top, self._folder):
            try:
                found = os.lstat(path)
            except FileNotFoundError:
                return AnchoredKeys(())
            except OSError as error:
                line = f"{path} cannot be read: {error.strerror}."
                return AnchoredKeys((), (line,), checked=False)
            problem = self._problem(path, found, stat.S_ISDIR)
            if problem is not None:
                return AnchoredKeys((), (problem,), checked=False)
        return self._files()

    def _files(self) -> AnchoredKeys:
        try:
            names = sorted(os.listdir(self._folder))
        except OSError as error:
            line = f"{self._folder} cannot be listed: {error.strerror}."
            return AnchoredKeys((), (line,), checked=False)
        keys: list[str] = []
        problems: list[str] = []
        checked = True
        for name in names:
            key = self._key(name)
            if isinstance(key, _Problem):
                problems.append(key.line)
                checked = checked and key.checked
            else:
                keys.append(key)
        return AnchoredKeys(tuple(keys), tuple(problems), checked)

    def _key(self, name: str) -> "str | _Problem":
        path = self._folder / name
        if not is_key_name(name):
            return _Problem(f"{path} is not named by a key's id.")
        try:
            data = self._checked_bytes(path)
        except OSError as error:
            return _Problem(f"{path} cannot be read: {error.strerror}.", False)
        if isinstance(data, _Problem):
            return data
        key = key_in_file(name, data)
        if key is None:
            return _Problem(f"{path} does not hold the key its name is the id of.")
        return key

    def _checked_bytes(self, path: Path) -> "bytes | _Problem":
        # Opened without following a link and without waiting on a pipe,
        # then checked on what was opened, so the file read is the file
        # checked.
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            problem = self._problem(path, os.fstat(descriptor), stat.S_ISREG)
            if problem is not None:
                return _Problem(problem)
            return os.read(descriptor, MAX_KEY_FILE_BYTES + 1)
        finally:
            os.close(descriptor)

    def _problem(
        self, path: Path, found: os.stat_result, is_kind: Callable[[int], bool]
    ) -> str | None:
        # What makes one folder or file a place a program running as you
        # could write, or None when only root can.
        if stat.S_ISLNK(found.st_mode):
            return f"{path} is a symbolic link."
        if not is_kind(found.st_mode):
            return f"{path} is not the kind of file it should be."
        if found.st_uid not in self._owners:
            return f"{path} does not belong to root."
        if found.st_mode & _OTHERS_WRITE:
            return f"{path} can be written by others than root."
        return None


@dataclass(frozen=True)
class _Problem:
    # A line saying what was not taken, kept apart from a key's text, and
    # False for a file that could not be read, which may hold a key.
    line: str
    checked: bool = True


def _folders_down(top: Path, folder: Path) -> list[Path]:
    # `top`, then each folder below it on the way to `folder`, then
    # `folder` itself. A folder not under `top` is a bug in the caller.
    steps = folder.relative_to(top).parts
    paths = [top]
    for step in steps:
        paths.append(paths[-1] / step)
    return paths
