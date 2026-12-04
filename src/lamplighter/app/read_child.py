"""Builds the tools of a sub-run's child that only reads: four tools of its parent's."""

from lamplighter.app.child_tools import OpenChild, OpenedChild
from lamplighter.app.only_tools import OnlyTools
from lamplighter.core import EXPLORE, READ_TOOLS, REVIEW
from lamplighter.ports import ChildStart, Failure, ToolProvider

_SOURCE = "read_child"


def read_only_child(tools: ToolProvider) -> OpenChild:
    """Give the builder of a child's tools that only read: the read tools of `tools`.

    `tools` are the parent session's own, so the child reads the same work
    folder through the same wall, and is offered only tools that read.
    Behind the Mac's wall, which holds read_only_shell to reading, it can
    write none of the folder; a bench trial's container wall does not, as
    for the parent. A reviewer's parent works in a copy, so it reads the
    copy. The tools hold nothing of their own, so there is nothing to let
    go of.
    """

    async def open_child(start: ChildStart) -> OpenedChild | Failure:
        if start.kind not in (EXPLORE, REVIEW):
            return Failure(
                kind="unavailable",
                effect="none",
                message=f"No tools for a {start.kind} sub-run are built here.",
                source=_SOURCE,
            )
        return OpenedChild(OnlyTools(tools, READ_TOOLS), _nothing_to_close)

    return open_child


async def _nothing_to_close() -> None:
    return None
