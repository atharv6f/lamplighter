"""The port that places a document's diagrams, as the app draws them.

A diagram says only what leads to what. Where everything stands is worked out
in one place, the app, so a file looks as the page does.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.artifact_library import ArtifactPart
from lamplighter.ports.failure import Failure


@dataclass(frozen=True, slots=True)
class DrawnBox:
    """A rectangle with words in it, or either one alone.

    A color is six hex digits. `fill` and `edge` are None for none, and
    `lines` are the words as they break. Words at the left are a group's name.
    """

    x: float
    y: float
    width: float
    height: float
    corner: float
    fill: str | None
    edge: str | None
    lines: tuple[str, ...]
    color: str
    size: float
    at_left: bool


@dataclass(frozen=True, slots=True)
class DrawnArrow:
    """A line through at least two points. A dotted one has no tip."""

    points: tuple[tuple[float, float], ...]
    color: str
    dotted: bool


@dataclass(frozen=True, slots=True)
class LaidOutDiagram:
    """One diagram, its items from the back to the front, in its own units.

    `picture` is a PNG of it, or None when there was no room for one.
    """

    width: float
    height: float
    items: tuple[DrawnBox | DrawnArrow, ...]
    picture: bytes | None = None


def needs_places(part: ArtifactPart) -> bool:
    """Say whether a part is a diagram that can be drawn, so it needs a layout.

    One that can't be drawn is shown as it was written.
    """
    return part.kind == "diagram" and "broken" not in part.body


class DiagramLayout(Protocol):
    """Places the diagrams of one version of a document.

    `tab` is the tab the document is in, or None for an artifact without tabs.

    Callers can rely on this:

    - `lay_out` gives every diagram that can be drawn, by the id of its part,
      or a Failure.
    - The same version gives the same places, so a call may be made again. It
      changes nothing.
    - A Failure is `unavailable` when the app is closed or could not do it,
      `timeout` when it gave no answer in time, and `invalid_input` when what
      came back is no layout.
    - An expected failure is never raised, and a cancelled call leaves nothing
      waiting.
    """

    async def lay_out(
        self, artifact_id: str, version: int, tab: str | None
    ) -> Mapping[str, LaidOutDiagram] | Failure:
        """Give where everything in each diagram stands."""
        ...
