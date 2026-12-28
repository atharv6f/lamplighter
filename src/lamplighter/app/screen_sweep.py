"""The screen's sweep: delete each dataset with a session deleted or kept here.

A dataset lists the sessions of yours it holds. When one of them is gone
from your store, or kept on this Mac now, the dataset goes, and each adapter
trained on it is marked stale first, so a kill between the two leaves
the dataset for the next sweep to find again. Every step can be done
again, so a kill at any point leaves work the next sweep finishes.
"""

import json
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters import flush_folder, write_flushed
from lamplighter.app.dataset_folder import MANIFEST
from lamplighter.app.leftovers import remove_entry, remove_leftovers
from lamplighter.core import session_is_private
from lamplighter.ports import Event, EventLog, Failure, JsonObject, canonical_json

_SOURCE = "screen sweep"


@dataclass(frozen=True, slots=True)
class SweptStore:
    """Your store's log to read, its folder whole, and what closes it."""

    log: EventLog
    folder: str
    close: Callable[[], None]


# Opens your store to read.
type OpenStore = Callable[[], SweptStore | Failure]


async def sweep_datasets(open_store: OpenStore, home: Path) -> Failure | None:
    """Delete every dataset that holds a session gone from your store, or kept here.

    Call it only while holding the screen's lock. `tmp/` is emptied too,
    since only a kill leaves anything there, and it may hold copies of a
    dataset's rows, and so is an adapter a forget was killed deleting.
    The store is opened only when there is a dataset to check. A store
    failure, or a dataset read from another store than the one opened,
    deletes nothing. A dataset's bench trials are not read: they are no
    sessions of yours.
    """
    remove_leftovers(home / "tmp", ())
    datasets = home / "datasets"
    # Left by a kill after a dataset or an adapter was renamed to be
    # deleted, or while a dataset was written.
    for left in (*datasets.glob("*.tmp"), *(home / "adapters").glob("*.tmp")):
        remove_entry(left)
    folders = _folders(datasets)
    if not folders:
        return None
    opened = open_store()
    if isinstance(opened, Failure):
        return opened
    try:
        doomed = await _doomed(opened, folders)
    finally:
        opened.close()
    if isinstance(doomed, Failure):
        return doomed
    for dataset_id, why in doomed.items():
        marked = _mark_stale(home / "adapters", dataset_id, why)
        if marked is not None:
            return marked
        _delete(datasets, dataset_id)
    return None


def _folders(folder: Path) -> list[Path]:
    # A name that starts with a dot is none of the screen's, as a
    # `.DS_Store`, or an adapter a fit is still making.
    found = folder.iterdir() if folder.is_dir() else ()
    return sorted(
        entry
        for entry in found
        if entry.is_dir() and not entry.is_symlink() and not entry.name.startswith(".")
    )


async def _doomed(store: SweptStore, folders: list[Path]) -> dict[str, str] | Failure:
    # Each dataset to delete, by its id, with why, as the stale reason.
    doomed: dict[str, str] = {}
    for folder in folders:
        manifest = _manifest(folder)
        if isinstance(manifest, Failure):
            return manifest
        sessions = None if manifest is None else manifest.get("sessions")
        built_from = None if manifest is None else manifest.get("store")
        if not isinstance(sessions, list) or not isinstance(built_from, str):
            # No build wrote it whole, so no fit reads it, and its sessions
            # or its store are not known.
            doomed[folder.name] = "The manifest of its dataset could not be read."
            continue
        if built_from != store.folder:
            return _refused(
                f"The dataset {folder.name} was read from the store at"
                f" {built_from}, not the one at {store.folder} these"
                " settings name. Run the command with that store's settings."
            )
        named = [str(session) for session in cast(list[object], sessions)]
        why = await _why_doomed(store.log, named)
        if isinstance(why, Failure):
            return why
        if why is not None:
            doomed[folder.name] = why
    return doomed


async def _why_doomed(log: EventLog, sessions: list[str]) -> str | Failure | None:
    for session in sessions:
        events = await log.read(session, 0)
        if isinstance(events, Failure):
            return events
        why = _why_session_doomed(session, events)
        if why is not None:
            return why
    return None


def _why_session_doomed(session: str, events: tuple[Event, ...]) -> str | None:
    # The store gives no event of a session it does not have.
    if not events:
        return f"The session {session} is no longer in your store."
    if session_is_private(events):
        return f"The session {session} is kept on this Mac now."
    return None


def _mark_stale(adapters: Path, dataset_id: str, why: str) -> Failure | None:
    for folder in _folders(adapters):
        manifest = _manifest(folder)
        if isinstance(manifest, Failure):
            return manifest
        # A folder with no manifest is no adapter a fit kept, and the server
        # check refuses it.
        if manifest is None or manifest.get("dataset") != dataset_id:
            continue
        if manifest.get("stale") is True:
            continue
        # A new copy renamed over the old, so a kill leaves one or the other.
        marked = {**manifest, "stale": True, "stale_why": why}
        making = folder / f"{MANIFEST}.tmp"
        write_flushed(making, (canonical_json(marked) + "\n").encode(), os.O_TRUNC)
        os.rename(making, folder / MANIFEST)
        flush_folder(folder)
    return None


def _delete(datasets: Path, dataset_id: str) -> None:
    # Renamed first, so a kill part way leaves a `.tmp` folder, never a
    # dataset with some of its files gone.
    going = datasets / f"{dataset_id}.tmp"
    os.rename(datasets / dataset_id, going)
    flush_folder(datasets)
    shutil.rmtree(going)


def _manifest(folder: Path) -> JsonObject | Failure | None:
    # None when there is no manifest or it is not JSON, which only a hand
    # or a damaged drive leaves. Any other error may pass, so it stops the
    # sweep rather than deleting on it.
    try:
        plain = cast(object, json.loads((folder / MANIFEST).read_text("utf-8")))
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return None
    except OSError as error:
        return _refused(f"The manifest in {folder} cannot be read: {error}.")
    return cast(JsonObject, plain) if isinstance(plain, dict) else None


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
