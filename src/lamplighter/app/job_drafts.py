"""Drafts of jobs, kept beside the jobs file until you save or discard them.

Each draft is a folder of its own under `job_drafts`, named by its id. It
holds `draft.json`, the job as it would be, and a checks folder of its
own, where its check, the check's planted cases and what a try of them
measured wait. Nothing in a draft is in force: the ticker never reads
this folder, and a save moves the check into the checks folder before
the jobs file names it.

A draft is made in a folder whose name starts with a dot, which no read
takes, and renamed into place once whole. It is taken away the same way:
renamed to a dot name, then removed. So a kill part way through leaves
the draft whole or gone, never half there.
"""

import hashlib
import logging
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import TypeIs

from lamplighter.adapters import flush_folder, replace_flushed
from lamplighter.adapters.script_check import remove_folder
from lamplighter.ports import (
    JsonValue,
    ScheduledJob,
    canonical_json,
    job_from_json,
    job_json,
    read_saved_json,
)

DRAFTS_FOLDER = "job_drafts"
_DRAFT_FILE = "draft.json"
_CHECKS = "checks"
_GONE = ".gone-"
_MAKING = ".making-"
# A draft id names a folder, and comes from the client, so it is held to
# a form that can never climb out of the drafts folder.
_DRAFT_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
# The file holds one job and a few short values, so anything larger is
# not one. A job's brief is at most a few thousand characters.
_MOST_DRAFT_BYTES = 262_144
_KEYS = {"v", "draft", "made_at", "job", "replaces", "check"}

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class StoredDraft:
    """One draft as its file holds it.

    `zone` is the zone the job's times were read in. `replaces` is the hash
    of the job in force it changes, None for a new job. `check` names the
    drafted check in the draft's own checks folder. It is None for a change
    that keeps the check in force, and for a coding job, which its
    repository's tests judge.
    """

    draft_id: str
    made_at: str
    job: ScheduledJob
    zone: str
    replaces: str | None
    check: str | None


def is_draft_id(text: str) -> bool:
    """Say whether the text can name a draft: a-z, 0-9 and -, at most 64."""
    return _DRAFT_ID.fullmatch(text) is not None


def draft_folder(store: Path, draft_id: str) -> Path:
    """Give the folder of the draft `draft_id`."""
    return store / DRAFTS_FOLDER / draft_id


def draft_checks(store: Path, draft_id: str) -> Path:
    """Give the draft's own checks folder, laid out as the checks folder is."""
    return checks_of(draft_folder(store, draft_id))


def checks_of(folder: Path) -> Path:
    """Give the checks folder inside a draft's folder, or one being made."""
    return folder / _CHECKS


def write_draft(store: Path, draft: StoredDraft) -> None:
    """Write the draft's file whole, making its folder first when it is new.

    Raises OSError when the drive refuses.
    """
    write_draft_file(draft_folder(store, draft.draft_id), draft)


def write_draft_file(folder: Path, draft: StoredDraft) -> None:
    """Write the draft's file whole into `folder`, making the folder when it is new.

    Raises OSError when the drive refuses.
    """
    folder.mkdir(mode=stat.S_IRWXU, parents=True, exist_ok=True)
    flush_folder(folder.parent)
    replace_flushed(folder / _DRAFT_FILE, _saved(draft).encode("utf-8"))


def making_folder(store: Path, draft_id: str) -> Path:
    """Give the folder a new draft is made in, which no read takes."""
    return store / DRAFTS_FOLDER / f"{_MAKING}{draft_id}"


def put_in_place(store: Path, draft_id: str) -> None:
    """Rename the whole new draft into place, where reads find it.

    Raises OSError when the drive refuses.
    """
    os.rename(making_folder(store, draft_id), draft_folder(store, draft_id))
    flush_folder(store / DRAFTS_FOLDER)


def remove_unfinished(store: Path) -> None:
    """Remove every draft a kill left half made.

    Only the one maker of drafts may call it, between drafts, as a draft
    being made looks the same.
    """
    _tidy(store / DRAFTS_FOLDER, _MAKING)


def read_draft(store: Path, draft_id: str) -> StoredDraft | None:
    """Give the draft `draft_id`, or None when there is none.

    A file that cannot be read as a draft counts as none, and is logged:
    only the service writes one, and it is not in force.
    """
    if not is_draft_id(draft_id):
        return None
    path = draft_folder(store, draft_id) / _DRAFT_FILE
    try:
        with path.open("rb") as file:
            data = file.read(_MOST_DRAFT_BYTES + 1)
    except FileNotFoundError:
        return None
    except OSError as error:
        _log.warning("The draft %s could not be read: %s", draft_id, error.strerror)
        return None
    draft = _draft_of(data, draft_id)
    if draft is None:
        _log.warning("The draft %s is not one the service wrote.", draft_id)
    return draft


def read_drafts(store: Path) -> tuple[StoredDraft, ...]:
    """Give every draft, oldest first, each as `read_draft` gives it."""
    try:
        names = sorted(os.listdir(store / DRAFTS_FOLDER))
    except FileNotFoundError:
        return ()
    except OSError as error:
        _log.warning("The drafts could not be listed: %s", error.strerror)
        return ()
    found = (read_draft(store, name) for name in names)
    drafts = [draft for draft in found if draft is not None]
    return tuple(sorted(drafts, key=lambda draft: (draft.made_at, draft.draft_id)))


def remove_draft(store: Path, draft_id: str) -> None:
    """Take the draft away, if it is there, and any a kill left half removed.

    Raises OSError when the drive refuses the rename.
    """
    folder = draft_folder(store, draft_id)
    if is_draft_id(draft_id) and folder.is_dir():
        gone = folder.with_name(f"{_GONE}{draft_id}")
        # A folder left by a kill after an earlier rename of this id.
        remove_folder(gone, "A draft's folder")
        os.rename(folder, gone)
        flush_folder(folder.parent)
    _tidy(store / DRAFTS_FOLDER, _GONE)


def draft_hash(draft: StoredDraft, check: JsonValue) -> str:
    """Give the hash of the draft as shown: its file, and its check as the link has it.

    `check` holds the check's bytes and what its try caught. A save passes
    the hash back, so a draft whose check was tried again since you saw it
    is not saved.
    """
    shown = [_record(draft), check]
    return hashlib.sha256(canonical_json(shown).encode("utf-8")).hexdigest()


def _tidy(folder: Path, prefix: str) -> None:
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return
    for name in names:
        if name.startswith(prefix):
            remove_folder(folder / name, "A draft's folder")


def _record(draft: StoredDraft) -> dict[str, JsonValue]:
    return {
        "v": 1,
        "draft": draft.draft_id,
        "made_at": draft.made_at,
        "job": job_json(draft.job, draft.zone),
        "replaces": draft.replaces,
        "check": draft.check,
    }


def _saved(draft: StoredDraft) -> str:
    return canonical_json(_record(draft))


def _draft_of(data: bytes, draft_id: str) -> StoredDraft | None:
    if len(data) > _MOST_DRAFT_BYTES:
        return None
    try:
        record = read_saved_json(data.decode("utf-8"))
        if not isinstance(record, dict) or set(record) != _KEYS:
            return None
        job, zone = job_from_json(str(record["job"]))
    except ValueError:
        # Bytes that are not UTF-8 are a ValueError too.
        return None
    made_at, replaces, check = record["made_at"], record["replaces"], record["check"]
    if record["v"] != 1 or record["draft"] != draft_id or not isinstance(made_at, str):
        return None
    if not _text_or_none(replaces) or not _text_or_none(check):
        return None
    return StoredDraft(draft_id, made_at, job, zone, replaces, check)


def _text_or_none(value: JsonValue) -> TypeIs[str | None]:
    return value is None or isinstance(value, str)
