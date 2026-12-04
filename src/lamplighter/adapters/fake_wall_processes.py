"""Wall processes kept as made-up process ids, by the marker of their wall."""

from lamplighter.ports import Failure

_SOURCE = "WallProcesses/fake"


class FakeWallProcesses:
    """Keeps made-up processes behind made-up walls. Satisfies WallProcesses.

    `start(marker)` puts one in the wall of `marker`, and `undying` names
    walls whose processes no kill ends, to show the failure.
    """

    def __init__(self) -> None:
        """Start with no process in any wall."""
        self.running: dict[str, int] = {}
        self.undying: set[str] = set()
        self.ended: list[str] = []

    def start(self, marker: str) -> None:
        """Put one more process behind the wall of `marker`."""
        self.running[marker] = self.running.get(marker, 0) + 1

    async def end(self, marker: str) -> None | Failure:
        """End the processes of the wall of `marker`, but in an undying wall."""
        self.ended.append(marker)
        if marker in self.undying and self.running.get(marker):
            return Failure(
                kind="unavailable",
                effect="unknown",
                message=f"Processes behind the wall of {marker} are still running.",
                source=_SOURCE,
            )
        self.running.pop(marker, None)
        return None
