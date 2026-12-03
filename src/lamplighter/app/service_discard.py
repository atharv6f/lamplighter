"""The service's side of `lamplighter code discard`: the copy goes, in the coding lane.

The coding lane runs every write the service makes in a copy or its
stage, so the discard waits for that lane's turn to end and no run works
in a copy while one goes. Which runs hold a copy is read again there,
since a run may have taken it since the command asked.
"""

import logging
from functools import partial

from lamplighter.adapters.socket_terminal import DiscardAsk, TerminalConnection
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.ports import Workspace, is_id

BAD_ID = "The workspace id {workspace_id!r} breaks the id rule."
DISCARDED = "Workspace {workspace_id} is discarded."
HELD = (
    "Workspace {workspace_id} is held by the open run of session {session_id}."
    " Discard it once that run ends."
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
    """Discard the copy `ask` names, unless an open run holds it, and say how it went.

    A refusal or a failure is said to the chat, which then closes, and a
    failure is logged with its kind too. The service goes on: a discard
    cut off part way is finished by the next one, as the workspace
    promises.
    """
    workspace_id = ask.workspace
    if not is_id(workspace_id):
        await connection.refuse(BAD_ID.format(workspace_id=workspace_id))
        return
    refused = await workers.code.between_turns(
        partial(_discarded, workspace_id, workers, workspace)
    )
    if refused is None:
        await connection.answer_discard(DISCARDED.format(workspace_id=workspace_id))
    else:
        await connection.refuse(refused)


async def _discarded(
    workspace_id: str, workers: WorkerLanes, workspace: Workspace
) -> str | None:
    # Gives why the copy was not discarded, or None once it is.
    holder = workers.holders().get(workspace_id)
    if holder is not None:
        return HELD.format(workspace_id=workspace_id, session_id=holder)
    failed = await workspace.discard(workspace_id)
    if failed is None:
        return None
    _log.warning("Workspace %s was not discarded: %s", workspace_id, failed.kind)
    return failed.message
