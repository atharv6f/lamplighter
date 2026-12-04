"""One copy's line of the list of workspaces, read by its id."""

from lamplighter.ports import Failure, Workspace, WorkspaceInfo


async def info_of(
    workspace: Workspace, workspace_id: str
) -> WorkspaceInfo | None | Failure:
    """Give the copy's state, request and marks as the list gives them, or None.

    None means no record and no folder has that id. The port reads one
    copy's record only through the whole list, which is short: one line
    per copy you have not discarded or that is discarded and kept.
    """
    infos = await workspace.workspaces()
    if isinstance(infos, Failure):
        return infos
    found = [info for info in infos if info.workspace_id == workspace_id]
    return found[0] if found else None
