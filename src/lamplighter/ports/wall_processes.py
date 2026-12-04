"""The port that ends the processes a command left behind a coding wall."""

from typing import Protocol

from lamplighter.ports.failure import Failure

# How long `end` looks again for processes still there.
END_WITHIN_S = 5.0


class WallProcesses(Protocol):
    """Ends every process left in one coding wall, found by the wall's marker.

    A command can start a process that leaves its group, which the
    executor's kill does not reach. Each coding wall has a marker file that
    only processes behind that wall may read, so they can be found by it.

    Callers can rely on this:

    - `end(marker)` kills, with SIGKILL, every process behind the wall that
      `marker` belongs to, and looks again until none is left, for at most
      `END_WITHIN_S` seconds. A process outside every sandbox, behind
      another wall, or in another program's sandbox is never touched.
    - It gives None once none is left, and at once for a wall behind which
      no command has started. It gives `unavailable` when some are
      still there at the end, or when this machine cannot tell which
      processes are behind the wall.
    """

    async def end(self, marker: str) -> None | Failure:
        """Kill every process behind the wall that `marker` belongs to."""
        ...
