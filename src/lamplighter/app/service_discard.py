"""The service's side of `lamplighter code discard`: the copy goes, in the coding lane.

The coding lane runs every write the service makes in a copy or its
stage, so the discard waits for that lane's turn to end and no run works
in a copy while one goes. Which runs hold a copy is read again there,
since a run may have taken it since the command asked.
"""

import asyncio
import logging
from functools import partial

from lamplighter.adapters.socket_terminal import DiscardAsk, TerminalConnection
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.ports import Failure, Snapshot, Workspace, WorkspaceState, is_id

BAD_ID = "The workspace id {workspace_id!r} breaks the id rule."
DISCARDED = "Workspace {workspace_id} is discarded."
HELD = (
    "Workspace {workspace_id} is held by the open run of session {session_id}."
    " Discard it once that run ends."
)
SAVED_SINCE = (
    "Workspace {workspace_id} was saved again since you were shown it, so"
    " nothing was discarded. Run lamplighter code discard again to see it."
)
RUNS_NOT_READ = (
    "No copy is discarded until the service has read which runs hold them."
    " Try again in a moment."
)
_log = logging.getLogger(__name__)


async def answer_discard(
    connection: TerminalConnection,
    ask: DiscardAsk,
    workers: WorkerLanes,
    workspace: Workspace,
) -> None:
    """Discard the copy `ask` names, as you were shown it, unless a run holds it.

    A refusal or a failure is said to the chat, which then closes, and a
    failure is logged with its kind too. The service goes on: a discard
    cut off part way, as by a stop, is logged, and finished by the next
    discard of that copy, as the workspace promises.
    """
    workspace_id = ask.workspace
    if not is_id(workspace_id):
        await connection.refuse(BAD_ID.format(workspace_id=workspace_id))
        return
    try:
        refused = await workers.code.between_turns(
            partial(_discarded, ask, workers, workspace)
        )
    except asyncio.CancelledError:
        _log.warning(
            "A discard of workspace %s was ended, before it began or part way.",
            workspace_id,
        )
        raise
    if refused is None:
        await connection.answer_discard(DISCARDED.format(workspace_id=workspace_id))
    else:
        await connection.refuse(refused)


async def state_of(
    workspace: Workspace, workspace_id: str
) -> WorkspaceState | None | Failure:
    """Give the state the list of workspaces gives the copy, or None if it has none.

    A discarded copy's newest save may be gone from git by now, so its
    state is read first, and its save is never asked for.
    """
    infos = await workspace.workspaces()
    if isinstance(infos, Failure):
        return infos
    found: list[WorkspaceState] = [
        info.state for info in infos if info.workspace_id == workspace_id
    ]
    return found[0] if found else None


def save_seen(newest: Snapshot | None) -> tuple[str | None, str | None]:
    """Give the commit and the problem that tell one newest save from another.

    Both are None when the copy has no save. A save has a commit, or a
    problem when it did not go through, never both.
    """
    return (None, None) if newest is None else (newest.commit, newest.problem)


async def _discarded(
    ask: DiscardAsk, workers: WorkerLanes, workspace: Workspace
) -> str | None:
    # Gives why the copy was not discarded, or None once it is.
    workspace_id = ask.workspace
    holder = workers.holders().get(workspace_id)
    if holder is not None:
        return HELD.format(workspace_id=workspace_id, session_id=holder)
    state = await state_of(workspace, workspace_id)
    if isinstance(state, Failure):
        return _failed(workspace_id, state)
    # A copy already discarded has nothing left a run could have saved:
    # discarding it again finishes what a cut-off discard left.
    if state != "discarded":
        newest = await workspace.newest(workspace_id)
        if isinstance(newest, Failure):
            return _failed(workspace_id, newest)
        if save_seen(newest) != (ask.commit, ask.problem):
            return SAVED_SINCE.format(workspace_id=workspace_id)
    failed = await workspace.discard(workspace_id)
    return None if failed is None else _failed(workspace_id, failed)


def _failed(workspace_id: str, failure: Failure) -> str:
    _log.warning("Workspace %s was not discarded: %s", workspace_id, failure.kind)
    return failure.message
