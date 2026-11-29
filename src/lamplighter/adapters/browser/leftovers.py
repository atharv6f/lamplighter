"""What a close could not remove, kept for the process so it is tried again."""

from typing import Literal

from lamplighter.adapters.browser.docker_runner import DockerRunner

type Kind = Literal["container", "network"]


def removal(kind: Kind, name: str) -> list[str]:
    """Give the Docker words that remove a container or a network by its name.

    Each succeeds when the thing is already gone, so a leftover that the
    sweep, or `--rm`, removed first is not kept for ever. `docker rm -f`
    does that by itself, and `docker network rm` does it with `-f`.
    """
    match kind:
        case "container":
            return ["rm", "-f", name]
        case "network":
            return ["network", "rm", "-f", name]


class Leftovers:
    """The containers and networks a close of this process failed to remove.

    `main.py` makes one for the process and gives it to every reader, so a
    service that runs for weeks does not pile up networks until Docker's
    address pool runs out. Each start calls `retry` first.
    """

    def __init__(self) -> None:
        """Start with nothing left over."""
        self._held: set[tuple[Kind, str]] = set()

    def add(self, kind: Kind, name: str) -> None:
        """Keep one thing a removal failed on."""
        self._held.add((kind, name))

    def held(self) -> frozenset[tuple[Kind, str]]:
        """Give what is kept now."""
        return frozenset(self._held)

    async def retry(self, docker: DockerRunner) -> None:
        """Try each removal again, containers first, and keep the ones that fail."""
        # "container" sorts before "network", and a network still holds a
        # container that is not yet removed.
        for kind, name in sorted(self._held):
            if (await docker.run(removal(kind, name))).ok:
                self._held.discard((kind, name))
