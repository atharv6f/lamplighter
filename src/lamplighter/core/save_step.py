"""Carries out the two moves on a coding session's copy: its mark and its save."""

from lamplighter.core.event_types import WORKSPACE_MARKED, WORKSPACE_SAVED
from lamplighter.core.next_move import MarkWorkspace
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_view import RunView
from lamplighter.ports import (
    BlobHandle,
    Failure,
    JsonObject,
    JsonValue,
    Snapshot,
    Workspace,
    WorkspaceHandle,
    to_plain,
    utc_text,
)

# The most changed files a `workspace_saved` lists. The totals count all.
MOST_SAVED_FILES = 200
DIFF_TYPE = "text/x-diff; charset=utf-8"
_NO_SNAPSHOT = Snapshot(None, None, (), 0, 0, "", False, None, ())
_NO_WORKSPACE = Failure(
    kind="needs_user",
    effect="none",
    message="Coding is off, so the copy could not be saved.",
    source="save_step",
)


async def save_workspace(
    session_id: str, view: RunView, workspace_id: str, deps: Deps
) -> Failure | None:
    """Save the copy as a snapshot, its diff's text as a blob, then `workspace_saved`.

    The copy is saved through `deps.workspace`, which a run in a copy is
    always given. A save the workspace could not make is saved as
    `failed`, so a run whose copy cannot be saved still ends. A store's
    failure is returned, and the next pass saves again: the same files
    give the same tree, and a second put of the same text keeps one blob.
    """
    at = utc_text(deps.clock.now())
    snapshot = await _workspace_of(deps).diff(workspace_id, at)
    return await _keep(session_id, view, workspace_id, snapshot, at, deps)


async def save_with_no_workspace(
    session_id: str, view: RunView, workspace_id: str, deps: Deps
) -> Failure | None:
    """Keep a save of the copy that no workspace could make, as `failed`.

    That is a run ended while coding is off, as after `[code]` is taken
    out, so it still ends with a save, which says why it has no snapshot.
    """
    at = utc_text(deps.clock.now())
    return await _keep(session_id, view, workspace_id, _NO_WORKSPACE, at, deps)


async def _keep(
    session_id: str,
    view: RunView,
    workspace_id: str,
    snapshot: Snapshot | Failure,
    at: str,
    deps: Deps,
) -> Failure | None:
    diff: BlobHandle | None = None
    if isinstance(snapshot, Snapshot) and snapshot.diff_text:
        put = await deps.blobs.put(snapshot.diff_text.encode("utf-8"), DIFF_TYPE)
        if isinstance(put, Failure):
            return put
        diff = put
    payload = saved_payload(workspace_id, snapshot, diff)
    event = in_run(view, at, WORKSPACE_SAVED, payload)
    saved = await deps.log.append(session_id, (event,), view.last_seq)
    return saved if isinstance(saved, Failure) else None


async def mark_workspace(
    session_id: str,
    view: RunView,
    handle: WorkspaceHandle,
    move: MarkWorkspace,
    deps: Deps,
) -> Failure | None:
    """Put the mark on the copy's record, then save `workspace_marked`.

    The record is marked first, so a session that reads it never misses a
    mark the log already holds. A failure is returned, and the next pass
    marks again, which does nothing to a record marked already.
    """
    workspace = _workspace_of(deps)
    mark = workspace.mark_tainted if move.mark == "tainted" else workspace.mark_private
    marked = await mark(handle.workspace_id)
    if isinstance(marked, Failure):
        return marked
    payload: JsonObject = {"workspace_id": handle.workspace_id, "mark": move.mark}
    event = in_run(view, utc_text(deps.clock.now()), WORKSPACE_MARKED, payload)
    saved = await deps.log.append(session_id, (event,), view.last_seq)
    return saved if isinstance(saved, Failure) else None


def saved_payload(
    workspace_id: str, snapshot: Snapshot | Failure, diff: BlobHandle | None
) -> JsonObject:
    """Give the payload of `workspace_saved` for a save's outcome. Pure.

    It lists the first 200 changed files, in the order of their paths'
    bytes, and says when there were more. A failed save keeps the
    failure's message, with no snapshot.
    """
    failed: str | None = None
    if isinstance(snapshot, Failure):
        failed, snapshot = snapshot.message, _NO_SNAPSHOT
    ordered = sorted(snapshot.files, key=lambda file: _path_bytes(file.path))
    files: list[JsonValue] = [to_plain(file) for file in ordered[:MOST_SAVED_FILES]]
    return {
        "workspace_id": workspace_id,
        "commit": snapshot.commit,
        "tree": snapshot.tree,
        "files": files,
        "files_cut": len(ordered) > MOST_SAVED_FILES,
        "added": snapshot.added,
        "removed": snapshot.removed,
        "file_count": len(ordered),
        "diff": None if diff is None else to_plain(diff),
        "diff_cut": snapshot.diff_cut,
        "problem": snapshot.problem,
        "failed": failed,
    }


def _path_bytes(path: str) -> bytes:
    # As git orders paths, so the list is the same on every machine.
    return path.encode("utf-8", "surrogateescape")


def _workspace_of(deps: Deps) -> Workspace:
    if deps.workspace is None:
        raise ValueError("a run in a copy is given the workspace that made it")
    return deps.workspace
