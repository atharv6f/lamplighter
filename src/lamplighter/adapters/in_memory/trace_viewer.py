"""A trace viewer that holds the spans a test names."""

from lamplighter.ports import Failure


class InMemoryTraceViewer:
    """Holds the span ids in `held`, which a test may change. Satisfies TraceViewer.

    With `down` set, every answer is that failure.
    """

    def __init__(self) -> None:
        self.held: set[str] = set()
        self.down: Failure | None = None

    async def holds(self, span_id: str) -> bool | Failure:
        """Say whether the span is held, or fail as the test asked."""
        return span_id in self.held if self.down is None else self.down
