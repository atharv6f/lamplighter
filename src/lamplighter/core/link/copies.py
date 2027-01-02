"""Working copies as the owner link shows them: each copy, its changed files, the mark.

Pure. A copy's line comes from the workspace's list, the session that
holds it from the running service, and the sessions that worked in it
from the sessions' own records, each of which names its copy.
"""

import hashlib
from collections.abc import Iterable, Sequence

from lamplighter.core.checked_out_paths import can_run_code, changes_how_shown
from lamplighter.ports import ChangedFile, WorkspaceInfo, canonical_json, repos_in
from lamplighter.ports import owner_records as records


def copy_of(
    info: WorkspaceInfo, held_by: str | None, sessions: Sequence[str]
) -> records.Copy:
    """Give one copy of the workspace's list as the record a client reads."""
    return records.Copy(
        id=info.workspace_id,
        repos=repos_in(info.repo),
        state=info.state,
        for_review=info.request is not None and info.request.mode == "review",
        base=info.base,
        tip=info.branch_tip,
        created_at=info.created_at,
        read_outside=info.tainted,
        kept_here=info.kept_here,
        job=info.job,
        held_by=held_by,
        sessions=tuple(sessions),
    )


def copies_newest_first(infos: Iterable[WorkspaceInfo]) -> list[WorkspaceInfo]:
    """Give the copies newest first, ties by id.

    A copy a kill cut off while it was made has no time, and comes last.
    Saved times are all in one form, so they order as text.
    """
    by_id = sorted(infos, key=lambda info: info.workspace_id)
    return sorted(by_id, key=lambda info: info.created_at or "", reverse=True)


def copies_mark(infos: Iterable[WorkspaceInfo]) -> str:
    """Give the mark of the copies: each copy's id, state and newest commit.

    Who holds a copy is left out: a run's start and end come as events,
    which a client reads on the stream.
    """
    kept = sorted([info.workspace_id, info.state, info.branch_tip] for info in infos)
    return hashlib.sha256(canonical_json(kept).encode("utf-8")).hexdigest()


def unread_copies_mark(why: str) -> str:
    """Give the mark of copies that could not be read, from the words that say why."""
    return hashlib.sha256(canonical_json(why).encode("utf-8")).hexdigest()


def sessions_by_copy(sessions: Iterable[records.Session]) -> dict[str, list[str]]:
    """Give each copy the sessions that worked in it, oldest first, ties by id."""
    found: dict[str, list[str]] = {}
    for session in sorted(sessions, key=lambda each: (each.started_at, each.id)):
        if session.workspace is not None:
            found.setdefault(session.workspace, []).append(session.id)
    return found


def changed_file_of(
    file: ChangedFile, runner_files: Sequence[str]
) -> records.ChangedFile:
    """Give one changed path of a save as the record a client reads.

    `runner_files` names the files the copy's repository loads on its own.
    """
    return records.ChangedFile(
        path=file.path,
        status=file.status,
        added=file.added,
        removed=file.removed,
        bytes=file.size,
        can_run_code=can_run_code(file.path, runner_files),
        changes_how_shown=changes_how_shown(file.path),
    )
