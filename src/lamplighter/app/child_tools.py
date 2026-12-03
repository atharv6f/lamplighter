"""The tools of each sub-run's child in this process, built once and let go once."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from lamplighter.ports import ChildStart, Failure, ToolProvider


@dataclass(frozen=True)
class OpenedChild:
    """A child's tools, and how to let go of what was built for them."""

    tools: ToolProvider
    close: Callable[[], Awaitable[None]]


type OpenChild = Callable[[ChildStart], Awaitable[OpenedChild | Failure]]


def by_kind(builders: Mapping[str, OpenChild]) -> OpenChild:
    """Give the builder that builds each child's tools with its kind's builder.

    A kind with no builder here, such as a reader in a process with no
    browser, gets a failure, and its parent's call says so.
    """

    async def open_child(start: ChildStart) -> OpenedChild | Failure:
        builder = builders.get(start.kind)
        if builder is None:
            return Failure(
                kind="unavailable",
                effect="none",
                message=f"No tools for a {start.kind} sub-run are built here.",
                source="child_tools",
            )
        return await builder(start)

    return open_child


class ChildToolsMap:
    """Keeps each open child's tools by its session. Satisfies ChildTools.

    It builds nothing itself: `open_child` is made in `main.py`, the one
    place that builds adapters. A child's tools are kept until `close`,
    so the carry's `open` on each pass gives the same tools, and a
    browser the child holds is kept across its questions.
    """

    def __init__(self, open_child: OpenChild) -> None:
        """Build each child's tools with `open_child`, on its first `open`."""
        self._open_child = open_child
        self._open: dict[str, OpenedChild] = {}

    async def open(self, start: ChildStart) -> ToolProvider | Failure:
        """Give the child's tools, built now if this process has none for it."""
        kept = self._open.get(start.child_session_id)
        if kept is not None:
            return kept.tools
        opened = await self._open_child(start)
        if isinstance(opened, Failure):
            return opened
        self._open[start.child_session_id] = opened
        return opened.tools

    async def close(self, child_session_id: str) -> None:
        """Let go of the child's tools, if this process holds any."""
        opened = self._open.pop(child_session_id, None)
        if opened is not None:
            await opened.close()

    async def close_all(self) -> None:
        """Let go of every child's tools this process still holds."""
        for child_session_id in list(self._open):
            await self.close(child_session_id)
