"""The child tools of a caller that offers no sub-run: none can be opened."""

from lamplighter.ports import ChildStart, Failure, ToolProvider


class NoChildTools:
    """Builds no child's tools. Satisfies ChildTools.

    A run is offered a sub-run only when its caller can build the child's
    tools, so a caller that offers none leaves this in place.
    """

    async def open(self, start: ChildStart) -> ToolProvider | Failure:
        """Give the failure that no child's tools are built here."""
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"No tools for a {start.kind} sub-run are built here.",
            source="NoChildTools",
        )

    async def close(self, child_session_id: str) -> None:
        """Do nothing: nothing was opened."""
        del child_session_id


NO_CHILD_TOOLS = NoChildTools()
