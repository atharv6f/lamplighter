"""The first starts of a new version of the app, which is kept only once it works.

A new version may change what is saved, so a whole copy is made before it
touches anything. Once it has read the saved state and could begin its work, it
writes its number down and the copy goes. Until then it has done nothing outside
this Mac and taken nothing from you, so going back loses nothing.

After that there is no going back: the new version may have sent an email, and
an older copy wouldn't know, and could send it twice.

Each step may be cut off. So the copy says which version it is of only while it
is whole, and each start works out where things stand from what is on the disk.

`mac/Front/trial_start.c` counts the starts and ends one that hangs, before
Python is loaded. It reads the same files.
"""

import ctypes
import os
import shutil
import signal
import stat
import sys
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from lamplighter.adapters.drive import flush, flush_folder, replace_flushed
from lamplighter.app.single_instance import lock_store
from lamplighter.ports import Failure, FailureEffect

ACCEPTED = "accepted"
TRIAL = "trial"
FAILED = "failed"
COPY = "before"
# The version the copy was made from, in the copy: the last file written there,
# and the first that goes. A copy without it is not whole.
_MADE_FROM = "made_from"
# The store's lock is held while its files are copied and put back.
_LOCK = "lock"
# From sys/clonefile.h: a link is copied as a link.
_CLONE_NOFOLLOW = 1

type Start = Literal["usual", "trial", "older"]


@dataclass(frozen=True, slots=True)
class Versions:
    """The version that runs, and what a new one could change.

    `folder` is where the app keeps what it knows of its versions, `number`
    this version's own, and `held` the folders to copy, each under its name in
    the copy.
    """

    folder: Path
    number: int
    held: Mapping[str, Path]


@dataclass(frozen=True, slots=True)
class VersionStart:
    """A start of the service in an installed app, as the service sees it.

    `on_trial` says a version before this one worked, and this one hasn't yet.
    `keep()` is called once the service could begin its work, and before it does
    anything outside this Mac. A failure of it ends the start.
    """

    on_trial: bool
    keep: Callable[[], Awaitable[Failure | None]]


def begin_start(versions: Versions) -> Start:
    """Say what kind of start this is, once what it needs is on the disk.

    "trial" is the start of a version newer than the last that worked, and holds
    until `keep_version`. "older" is a version before that one: it must touch
    nothing. A usual start puts back what a later version changed without being
    kept. The caller holds the store's lock. Raises OSError when the drive
    refuses.
    """
    versions.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    accepted = _number_in(versions.folder / ACCEPTED)
    if accepted is None:
        # The first version on this Mac. There is none to go back to.
        return "usual"
    if accepted > versions.number:
        return "older"
    made_from = _number_in(versions.folder / COPY / _MADE_FROM)
    if accepted == versions.number:
        if made_from == versions.number:
            _put_back(versions)
        _forget_trial(versions.folder)
        return "usual"
    if made_from != accepted:
        _make_copy(versions, accepted)
    return "trial"


def begin_start_locked(versions: Versions, store: Path) -> Start | Failure:
    """Begin a start with the store's lock held, so no service writes meanwhile.

    The lock is let go again: the service takes it for itself, once what it
    reads at its start is as it should be.
    """
    held = lock_store(store)
    if held is None:
        return _failed("Another Lamplighter is running on this store.", "none")
    try:
        return begin_start(versions)
    except OSError as error:
        return _failed(f"The start could not be prepared: {error}.", "unknown")
    finally:
        os.close(held)


def is_kept(versions: Versions) -> bool:
    """Say whether this version is the last that worked."""
    return _number_in(versions.folder / ACCEPTED) == versions.number


def keep_version(versions: Versions) -> Failure | None:
    """Write down that this version works, and end its trial.

    The version is not kept when the drive refuses the one file that says so.
    """
    try:
        _keep(versions)
    except OSError as error:
        return _failed(f"The new version could not be kept: {error}.", "unknown")
    return None


def _keep(versions: Versions) -> None:
    replace_flushed(versions.folder / ACCEPTED, f"{versions.number}\n".encode("ascii"))
    # The front program set it, to end a trial that hangs.
    signal.alarm(0)
    _forget_trial(versions.folder)


def _failed(message: str, effect: FailureEffect) -> Failure:
    return Failure(
        kind="unavailable", effect=effect, message=message, source="NewVersion"
    )


def _number_in(path: Path) -> int | None:
    # A number that doesn't read counts as none: these files are only ever
    # written whole, so it was not written by Lamplighter.
    try:
        words = path.read_text(encoding="ascii").split()
        return int(words[0])
    except (FileNotFoundError, NotADirectoryError, ValueError, IndexError):
        return None


def _make_copy(versions: Versions, accepted: int) -> None:
    copy = versions.folder / COPY
    _drop(copy)
    copy.mkdir(mode=0o700)
    for name, place in versions.held.items():
        if place.is_dir():
            _copy_files(place, copy / name)
    flush_folder(copy)
    replace_flushed(copy / _MADE_FROM, f"{accepted}\n".encode("ascii"))


def _put_back(versions: Versions) -> None:
    # Cut off part way, the whole copy is still there, and the next start does
    # all of it again.
    for name, place in versions.held.items():
        place.mkdir(mode=0o700, parents=True, exist_ok=True)
        for entry in list(place.iterdir()):
            if entry.name != _LOCK:
                _remove(entry)
        copied = versions.folder / COPY / name
        if copied.is_dir():
            _copy_files(copied, place)


def _forget_trial(folder: Path) -> None:
    _drop(folder / COPY)
    (folder / TRIAL).unlink(missing_ok=True)


def _drop(copy: Path) -> None:
    if not copy.exists():
        return
    (copy / _MADE_FROM).unlink(missing_ok=True)
    flush_folder(copy)
    shutil.rmtree(copy)


def _remove(entry: Path) -> None:
    if entry.is_dir() and not entry.is_symlink():
        shutil.rmtree(entry)
    else:
        entry.unlink()


def _copy_files(source: Path, target: Path) -> None:
    shutil.copytree(
        source,
        target,
        symlinks=True,
        copy_function=_copy_file,
        ignore=_not_files,
        dirs_exist_ok=True,
    )


def _not_files(folder: str, names: list[str]) -> set[str]:
    # A socket is made new by each start, and the lock is held by this one.
    return {name for name in names if name == _LOCK or _is_socket(folder, name)}


def _is_socket(folder: str, name: str) -> bool:
    return stat.S_ISSOCK(os.lstat(os.path.join(folder, name)).st_mode)


def _copy_file(source: str, target: str) -> str:
    """Copy one file, which takes the Mac's own disk no time and no space."""
    if sys.platform == "darwin" and _cloned(source, target):
        return target
    shutil.copy2(source, target)
    descriptor = os.open(target, os.O_RDONLY)
    try:
        flush(descriptor)
    finally:
        os.close(descriptor)
    return target


def _cloned(source: str, target: str) -> bool:
    # False on a disk of another kind, where the bytes are copied instead.
    clone = ctypes.CDLL(None).clonefile
    return clone(os.fsencode(source), os.fsencode(target), _CLONE_NOFOLLOW) == 0
