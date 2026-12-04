"""What the service does with the copies as it starts, before either lane runs."""

import logging
from collections.abc import Mapping, Sequence

from lamplighter.ports import Failure, Workspace, WorkspaceInfo

UNUSED = (
    "Workspace {workspace_id} of {repo} is not in use by any run."
    " lamplighter code list shows it."
)
_log = logging.getLogger(__name__)


async def end_left_processes(
    workspace: Workspace, infos: Sequence[WorkspaceInfo]
) -> None:
    """End what the last service's commands left behind each copy's wall.

    No run is going yet, so every process still behind a wall was left
    there, even in a copy an open run holds. A discarded copy's own
    discard ends its processes. A failure is logged, and the next turn in
    that copy tries again.
    """
    for info in infos:
        if info.state == "discarded":
            continue
        ended = await workspace.end_processes(info.workspace_id)
        if isinstance(ended, Failure):
            _log.warning(
                "Processes left in workspace %s: %s", info.workspace_id, ended.message
            )


async def finish_discards(workspace: Workspace, infos: Sequence[WorkspaceInfo]) -> None:
    """Run each discarded copy's discard again, to finish what a kill cut off.

    A discard that is done does nothing more. One that fails is logged,
    and the next start tries it again.
    """
    for info in infos:
        if info.state != "discarded":
            continue
        discarded = await workspace.discard(info.workspace_id)
        if isinstance(discarded, Failure):
            _log.warning(
                "The discard of workspace %s could not be finished: %s",
                info.workspace_id,
                discarded.message,
            )


def log_unused(infos: Sequence[WorkspaceInfo], holders: Mapping[str, str]) -> int:
    """Log each ready copy no open run holds, and give how many there are.

    Nothing is removed: a copy waits, with its saves, for a session to
    carry on in it or for you to discard it.
    """
    unused = [
        info
        for info in infos
        if info.state == "ready" and info.workspace_id not in holders
    ]
    for info in unused:
        _log.info(UNUSED.format(workspace_id=info.workspace_id, repo=info.repo))
    return len(unused)
