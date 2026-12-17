"""The service's side of `lamplighter code --workspace`: a copy for a new session.

The checks here tell you at once why a copy cannot be had. The coding
lane checks again which run holds the copy when the first line's turn
starts, and then waits for a run that took the copy since.
"""

import logging
from collections.abc import Mapping

from lamplighter.app.copy_info import info_of
from lamplighter.ports import Failure, Workspace, WorkspaceAsk, is_id

NOT_MADE = "Workspace {workspace_id} was not made by the harness."
DISCARDED = "Workspace {workspace_id} was discarded."
UNFINISHED = (
    "Workspace {workspace_id} was never finished, so it has no request to carry on."
)
PRIVATE = (
    "Workspace {workspace_id} is private, so only a private session may work"
    " in it: add --private."
)
NOT_PRIVATE = (
    "Workspace {workspace_id} is not private. A private session would mark it"
    " private for good, and with it every session that works in it, so one"
    " started on Telegram could no longer answer there: leave out --private."
)
HELD = (
    "Workspace {workspace_id} is held by the open run of session {session_id}."
    " Carry that session on where it was started, or ask again once its run"
    " ends."
)
RUNS_NOT_READ = (
    "No coding chat starts in a copy until the service has read which runs"
    " hold the copies. Try again in a moment."
)
BAD_ID = "The workspace id {workspace_id!r} breaks the id rule."
_log = logging.getLogger(__name__)


async def copy_ask(
    workspace: Workspace,
    holders: Mapping[str, str],
    workspace_id: str,
    private: bool,
) -> WorkspaceAsk | str:
    """Give the ask for the copy as its record has it, or why a new session cannot.

    `holders` gives, by copy, the session whose open run holds it. The copy
    must be ready, not held by a run, and private just when the session
    is. A failure to read the copies is logged and said.
    """
    if not is_id(workspace_id):
        return BAD_ID.format(workspace_id=workspace_id)
    info = await info_of(workspace, workspace_id)
    if isinstance(info, Failure):
        _log.warning("The copy %s could not be read: %s", workspace_id, info.kind)
        return info.message
    if info is None:
        return NOT_MADE.format(workspace_id=workspace_id)
    if info.state == "discarded":
        return DISCARDED.format(workspace_id=workspace_id)
    if info.request is None:
        return UNFINISHED.format(workspace_id=workspace_id)
    if info.private and not private:
        return PRIVATE.format(workspace_id=workspace_id)
    if private and not info.private:
        # A run of a private session marks its copy private, and the mark
        # is never taken off, so it would reach the copy's other sessions.
        return NOT_PRIVATE.format(workspace_id=workspace_id)
    holder = holders.get(workspace_id)
    if holder is not None:
        return HELD.format(workspace_id=workspace_id, session_id=holder)
    return WorkspaceAsk(workspace_id, info.request)
