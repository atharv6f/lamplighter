"""The port that lays slides out as they are shown, and says where everything is.

Only a program that draws a page knows where a text ends. The checks before
"done" and the PowerPoint file both need that.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure

type ChartKind = Literal["bar", "line"]
type Align = Literal["left", "center", "right"]
# Text that ends outside the slide, or that a box cuts off. Two boxes with
# words on each other. Text too near in color to what lies behind it. Text
# too small to read from a chair. Text under something that hides it.
type SlideFaultKind = Literal[
    "off_slide", "cut_off", "overlap", "unreadable", "small", "covered"
]


@dataclass(frozen=True, slots=True)
class Spot:
    """Where something is on a slide of 1920 by 1080, in its own pixels."""

    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True, slots=True)
class TextRun:
    """Some text in one style. A line break is a run whose text is a line feed.

    A color is six hex digits, already mixed with what lies under it.
    """

    text: str
    size: float
    bold: bool
    italic: bool
    color: str
    font: str
    spacing: float


@dataclass(frozen=True, slots=True)
class ShapeSpot:
    """A colored block or an outline. `fill` or `edge` is None when it has none."""

    spot: Spot
    fill: str | None
    edge: str | None
    edge_width: float
    corner: float


@dataclass(frozen=True, slots=True)
class TextSpot:
    """A heading or a text. `line` is the height of one line.

    `ink` is how wide its letters are, which `spot` can be far wider than.
    """

    part_id: str
    spot: Spot
    ink: float
    heading: bool
    align: Align
    line: float
    runs: tuple[TextRun, ...]


@dataclass(frozen=True, slots=True)
class ListItemSpot:
    """One item of a list, and the room between it and the next one."""

    runs: tuple[TextRun, ...]
    gap: float


@dataclass(frozen=True, slots=True)
class ListSpot:
    """A list with its own dots or numbers. `indent` is the room for them."""

    part_id: str
    spot: Spot
    numbered: bool
    line: float
    indent: float
    items: tuple[ListItemSpot, ...]


@dataclass(frozen=True, slots=True)
class CellSpot:
    """One cell of a table: its place in the grid, and how it looks.

    `rule` is the color of the line under it, or None, and `padding` the
    room at its left and right.
    """

    row: int
    column: int
    row_span: int
    column_span: int
    align: Align
    fill: str | None
    rule: str | None
    rule_width: float
    padding: tuple[float, float]
    runs: tuple[TextRun, ...]


@dataclass(frozen=True, slots=True)
class TableSpot:
    """A table: the width of each column, the height of each row, the cells."""

    part_id: str
    spot: Spot
    columns: tuple[float, ...]
    rows: tuple[float, ...]
    cells: tuple[CellSpot, ...]


@dataclass(frozen=True, slots=True)
class ChartSpot:
    """A chart: its numbers by name, and its colors and letters."""

    part_id: str
    spot: Spot
    kind: ChartKind
    names: tuple[str, ...]
    values: tuple[float, ...]
    color: str
    label_color: str
    label_size: float
    label_font: str


type SlideItem = ShapeSpot | TextSpot | ListSpot | TableSpot | ChartSpot


@dataclass(frozen=True, slots=True)
class SlideFault:
    """Something wrong with a box as it is shown.

    `words` are its first words. For `unreadable`, `color` lies on `behind`
    with `contrast`, and needs at least `needs`. For `overlap`, `behind` is
    the first words of the other box.
    """

    kind: SlideFaultKind
    part_id: str
    words: str
    color: str = ""
    behind: str = ""
    contrast: float = 0
    needs: float = 0


@dataclass(frozen=True, slots=True)
class LaidOutSlide:
    """One slide as it is shown, its items from the back to the front."""

    part_id: str
    background: str
    items: tuple[SlideItem, ...]
    faults: tuple[SlideFault, ...]


@dataclass(frozen=True, slots=True)
class LaidOutSlides:
    """Every slide of an artifact, in order."""

    slides: tuple[LaidOutSlide, ...]


class SlidesLayout(Protocol):
    """Lays out one version of slides.

    `tab` is the tab the slides are in, or None for an artifact without tabs.

    Callers can rely on this:

    - `lay_out` gives every slide of that version, in order, as the app
      shows it, or a Failure. It never leaves a slide out in silence.
    - The same version gives the same result on the same Mac, so a call may
      be made again. It changes nothing.
    - A Failure is `unavailable` when nothing that can draw a page is
      there, such as when the app is closed, `timeout` when it gave no
      answer in time, and `invalid_input` when there is no such version,
      or when what came back is not a layout.
    - An expected failure is never raised, and a cancelled call leaves
      nothing waiting.
    """

    async def lay_out(
        self, artifact_id: str, version: int, tab: str | None
    ) -> LaidOutSlides | Failure:
        """Give where everything is on every slide."""
        ...
