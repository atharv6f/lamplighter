"""What the capability `improvement` is given: the `loop` commands' parts, per call."""

from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.loop_parts import LoopParts
from lamplighter.ports import Failure


@dataclass(frozen=True)
class LoopBuilt:
    """What `app/main.py` builds for the improvement calls.

    `loop()` builds the parts the `loop` commands run on, or says why it
    cannot, such as a bench settings file that does not read. It is built
    again at each call, as each command builds it at its start.
    """

    loop: Callable[[], LoopParts | Failure]


@dataclass(frozen=True)
class ImprovementParts:
    """The improvement calls' parts: the `loop` commands' own, built at each call."""

    loop: Callable[[], LoopParts | Failure]


def wire_improvement(sources: WireSources) -> ImprovementParts | None:
    """Give the parts in the running service that `app/main.py` built them for.

    The reader serves no improvement call: its acts all write, and its
    reads come with the service.
    """
    built = sources.built.find(LoopBuilt)
    if sources.service is None or built is None:
        return None
    return ImprovementParts(built.loop)
