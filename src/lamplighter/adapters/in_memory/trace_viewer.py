"""A trace viewer that holds the spans a test names."""

from lamplighter.ports import Failure


class InMemoryTraceViewer:
    """Holds the span ids in `held`, which a test may change. Satisfies TraceViewer.

    Every span it holds is in the one chat whose page is `page`.

    With `down` set, every answer is that failure.
    """

    def __init__(self) -> None:
        self.held: set[str] = set()
        self.page = "/projects/made-up=/sessions/made-up="
        self.down: Failure | None = None

    async def holds(self, span_id: str) -> bool | Failure:
        """Say whether the span is held, or fail as the test asked."""
        return span_id in self.held if self.down is None else self.down

    async def chat_page(self, span_id: str) -> str | None | Failure:
        """Give the one page, or None for a span not held, or fail as asked."""
        held = await self.holds(span_id)
        if isinstance(held, Failure):
            return held
        return self.page if held else None
