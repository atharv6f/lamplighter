"""Deletes all that Lamplighter keeps on this Mac, for an owner who removes it."""

import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.adapters import KeychainSecrets
from lamplighter.app.config import Place, read_place
from lamplighter.app.json_line import failed, worked
from lamplighter.app.single_instance import lock_store
from lamplighter.ports import Failure

STORE = Path(".lamplighter-handtest")
# Under the home folder. The Keychain goes before them, and the store after all
# but your settings, so a run that was cut off can be made again. Your files in
# `lamplighter-work` and your repositories in `lamplighter-code` aren't here.
FOLDERS = (
    Path("Library/Caches/Lamplighter-handtest"),
    Path("Library/Caches/Lamplighter-handtest-checks"),
    Path("Library/Logs/Lamplighter-handtest"),
    Path("Library/Application Support/Lamplighter-handtest"),
    Path("lamplighter-handtest-models"),
    STORE,
    Path(".config/lamplighter-handtest"),
)
NOT_ASKED = (
    "This deletes your chats, jobs, memory, settings, sign-ins and the models"
    " Lamplighter fetched. Nothing was deleted. To go on, add --delete-everything."
)
IN_A_CLONE = "Only the installed app can do this. Nothing was deleted."
_RUNS = "Lamplighter still runs, so nothing was deleted. Stop it first."


@dataclass(frozen=True, slots=True)
class Erasing:
    """Where the command works: the home folder, the Keychain and your settings."""

    home: Path
    keychain: KeychainSecrets
    settings: Path


def erase(place: Erasing, out: TextIO, err: TextIO) -> int:
    """Delete everything, and give the exit status.

    It prints one line of JSON, as the steps the app runs do. A folder that your
    settings put somewhere else may hold things Lamplighter didn't make, so it
    stays, and the line says so.
    """
    now = _place_now(place.settings)
    left: Sequence[str] = (
        () if now is None else _moved_folders(now, place.home.resolve())
    )
    store = place.home / STORE if now is None else Path(now.store.dir)
    # Held to the end, so no service starts on a store that is half gone.
    if lock_store(store) is None:
        return _refused(out, err, "still_runs", _RUNS)
    forgotten = place.keychain.remove_all()
    if isinstance(forgotten, Failure):
        return _refused(out, err, "keychain", forgotten.message)
    for folder in FOLDERS:
        try:
            _delete(place.home / folder)
        except OSError as error:
            why = f"~/{folder} could not be deleted: {error.strerror}."
            return _refused(out, err, "not_deleted", why)
    if left:
        why = (
            "The rest is deleted. What you moved stays, since it may hold things"
            f" of yours: {', '.join(left)}. Delete it in Finder,"
            " then uninstall again to remove the app."
        )
        return _refused(out, err, "moved_folders", why)
    out.write(worked({}))
    return 0


def _refused(out: TextIO, err: TextIO, reason: str, why: str) -> int:
    err.write(f"{why}\n")
    out.write(failed(reason, why))
    return 1


def _delete(folder: Path) -> None:
    # A link goes and what it points to stays, as with the folders you moved.
    if folder.is_symlink():
        folder.unlink()
    elif folder.exists():
        shutil.rmtree(folder)


def _place_now(settings: Path) -> Place | None:
    try:
        return read_place(settings)
    except (OSError, ValueError):
        # Settings that don't load are no reason to keep an owner's data.
        return None


def _moved_folders(now: Place, home: Path) -> Sequence[str]:
    ours = [home / folder for folder in FOLDERS]
    wanted = (now.store.dir, now.own_dir, now.scratch_dir, now.checks.scratch_dir)
    return [
        folder
        for folder in wanted
        if not any(Path(folder).resolve().is_relative_to(each) for each in ours)
    ]
