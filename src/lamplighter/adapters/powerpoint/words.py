"""Words in a PowerPoint file: colors, sizes, letters and lines."""

# pyright: reportUnknownMemberType=false, reportPrivateUsage=false

import unicodedata
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Emu, Pt

from lamplighter.ports import Align, TextRun

if TYPE_CHECKING:
    from pptx.text.text import TextFrame, _Paragraph  # pyright: ignore

# A slide is 1920 pixels wide and 960 points, and a point is 12,700 of the
# file's own units.
_UNITS_A_PIXEL = 6_350
_PIXELS_A_POINT = 2
_ALIGNS: dict[Align, PP_ALIGN] = {
    "left": PP_ALIGN.LEFT,
    "center": PP_ALIGN.CENTER,
    "right": PP_ALIGN.RIGHT,
}


def units(pixels: float) -> Emu:
    """Give a length on the slide in the file's units."""
    return Emu(round(pixels * _UNITS_A_PIXEL))


def points(pixels: float) -> Pt:
    """Give a size of letters or of a line in points, to a tenth."""
    return Pt(round(max(pixels, 2) / _PIXELS_A_POINT, 1))


def color(hexes: str) -> RGBColor:
    """Give a color from its six hex digits."""
    return RGBColor.from_string(hexes.upper())


def clean(text: str) -> str:
    """Give a text without the characters a file of this kind can't hold."""
    return "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cs", "Cn"))


def add_mark(parent: Any, name: str) -> Any:
    """Add an element that the library has no call for, and give it."""
    made = OxmlElement(name)
    parent.append(made)
    return made


def bare_frame(frame: "TextFrame") -> None:
    """Take off the room a text box keeps at its edges, which a slide has not."""
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Emu(0)
    frame.margin_top = frame.margin_bottom = Emu(0)
    frame.vertical_anchor = MSO_ANCHOR.TOP


def fill_paragraph(
    paragraph: "_Paragraph", runs: Sequence[TextRun], align: Align
) -> None:
    """Write runs into an empty paragraph."""
    paragraph.alignment = _ALIGNS[align]
    for run in runs:
        if run.text == "\n":
            paragraph.add_line_break()
            continue
        written = paragraph.add_run()
        written.text = clean(run.text)
        font = written.font
        font.size = points(run.size)
        font.bold = run.bold
        font.italic = run.italic
        font.name = clean(run.font) or None
        font.color.rgb = color(run.color)
        if run.spacing:
            # In hundredths of a point. The library has no name for it.
            spacing = str(round(run.spacing / _PIXELS_A_POINT * 100))
            written._r.get_or_add_rPr().set("spc", spacing)
