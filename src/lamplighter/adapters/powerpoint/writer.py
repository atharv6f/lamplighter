"""Slides as a PowerPoint file, box for box where the app shows them."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportPrivateUsage=false, reportUnknownArgumentType=false

from io import BytesIO
from itertools import islice
from typing import Any
from xml.sax.saxutils import quoteattr

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn

from lamplighter.adapters.powerpoint.chart import add_chart
from lamplighter.adapters.powerpoint.table import add_table
from lamplighter.adapters.powerpoint.words import (
    add_mark,
    bare_frame,
    clean,
    color,
    fill_paragraph,
    points,
    units,
)
from lamplighter.ports import (
    ChartSpot,
    LaidOutSlide,
    LaidOutSlides,
    ListSpot,
    ShapeSpot,
    SlideSection,
    Spot,
    TableSpot,
    TextRun,
    TextSpot,
)

_WIDTH = 1920
_HEIGHT = 1080
# The library's own empty deck: its layout with a title and nothing else.
_TITLE_ONLY = 5
_CLEAR = 1
_LATER = "http://schemas.microsoft.com/office/powerpoint/2010/main"
_SECTIONS = "{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"
# The library raises for a longer one.
_MOST_TITLE = 255


class PowerPointFile:
    """Writes laid out slides as a .pptx file."""

    def write(
        self,
        title: str,
        slides: LaidOutSlides,
        notes: tuple[str, ...],
        sections: tuple[SlideSection, ...] = (),
    ) -> bytes:
        """Give the file's bytes."""
        deck = Presentation()
        deck.slide_width, deck.slide_height = units(_WIDTH), units(_HEIGHT)
        deck.core_properties.title = clean(title)[:_MOST_TITLE]
        deck.core_properties.author = "Lamplighter"
        for slide, said in zip(slides.slides, notes, strict=True):
            _add_slide(deck, slide, said)
        if sections:
            _add_sections(deck, sections)
        file = BytesIO()
        deck.save(file)
        return file.getvalue()


def _add_sections(deck: Any, sections: tuple[SlideSection, ...]) -> None:
    # The library knows no sections. PowerPoint keeps them in the part of the file
    # that is for what came later than the format.
    ids = iter(each.slide_id for each in deck.slides)
    listed = "".join(
        f"<p14:section name={quoteattr(clean(section.name))}"
        f' id="{{00000000-0000-4000-8000-{number:012X}}}"><p14:sldIdLst>'
        + "".join(f'<p14:sldId id="{each}"/>' for each in islice(ids, section.slides))
        + "</p14:sldIdLst></p14:section>"
        for number, section in enumerate(sections, 1)
    )
    held = parse_xml(
        f'<p:ext {nsdecls("p")} uri="{_SECTIONS}">'
        f'<p14:sectionLst xmlns:p14="{_LATER}">{listed}</p14:sectionLst></p:ext>'
    )
    whole = deck.part._element
    if whole.find(qn("p:extLst")) is None:
        whole.append(parse_xml(f"<p:extLst {nsdecls('p')}/>"))
    whole.find(qn("p:extLst")).append(held)


def _add_slide(deck: Any, slide: LaidOutSlide, notes: str) -> None:
    made = deck.slides.add_slide(deck.slide_layouts[_TITLE_ONLY])
    made.background.fill.solid()
    made.background.fill.fore_color.rgb = color(slide.background)
    shapes = made.shapes
    title = shapes.title
    headings = [i for i, item in enumerate(slide.items) if _is_heading(item)]
    for i, item in enumerate(slide.items):
        match item:
            case ShapeSpot():
                _add_shape(shapes, item)
            case TextSpot():
                if i in headings[:1]:
                    # Last in the list of shapes is in front, so it moves there.
                    shapes._spTree.remove(title._element)
                    shapes._spTree.append(title._element)
                    _fill_text(title, item)
                else:
                    _fill_text(shapes.add_textbox(0, 0, 0, 0), item)
            case ListSpot():
                _add_list(shapes, item)
            case TableSpot():
                add_table(shapes, item)
            case ChartSpot():
                add_chart(shapes, item)
    if not headings:
        shapes._spTree.remove(title._element)
    if notes:
        lines = (clean(line) for line in notes.split("\n"))
        made.notes_slide.notes_text_frame.text = "\n".join(lines)


def _is_heading(item: object) -> bool:
    return isinstance(item, TextSpot) and item.heading


def _add_shape(shapes: Any, shape: ShapeSpot) -> None:
    round_corners = shape.corner > _CLEAR
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if round_corners else MSO_SHAPE.RECTANGLE
    made = shapes.add_shape(kind, 0, 0, 0, 0)
    _place(made, shape.spot)
    # The empty deck's style gives every shape a shadow.
    made._element.remove(made._element.find(qn("p:style")))
    shorter = min(shape.spot.width, shape.spot.height)
    if round_corners and shorter > 0:
        made.adjustments[0] = min(0.5, shape.corner / shorter)
    if shape.fill is None:
        made.fill.background()
    else:
        made.fill.solid()
        made.fill.fore_color.rgb = color(shape.fill)
    if shape.edge is None:
        made.line.fill.background()
    else:
        made.line.color.rgb = color(shape.edge)
        made.line.width = units(shape.edge_width)


def _fill_text(made: Any, text: TextSpot) -> None:
    _place(made, _with_room(text))
    bare_frame(made.text_frame)
    paragraph = made.text_frame.paragraphs[0]
    paragraph.line_spacing = points(text.line)
    fill_paragraph(paragraph, text.runs, text.align)


def _with_room(text: TextSpot) -> Spot:
    # Another program's letters can be wider. A line that just fits here
    # would break there, onto what stands below it. So one line gets a third
    # more room than its letters take and a longer text a little, on the side
    # it doesn't start from. Telling a box never to break isn't enough:
    # LibreOffice then centers it. A box that has that room stays as it is,
    # and none grows past the slide's edge.
    spot = text.spot
    one_line = spot.height < text.line * 1.6
    wanted = text.ink * 1.35 if one_line else spot.width * 1.02
    extra = max(wanted + 4 - spot.width, 0)
    left, right = max(spot.x, 0), max(_WIDTH - spot.x - spot.width, 0)
    if text.align == "center":
        extra = min(extra, 2 * left, 2 * right)
        return Spot(spot.x - extra / 2, spot.y, spot.width + extra, spot.height)
    if text.align == "right":
        extra = min(extra, left)
        return Spot(spot.x - extra, spot.y, spot.width + extra, spot.height)
    return Spot(spot.x, spot.y, spot.width + min(extra, right), spot.height)


def _add_list(shapes: Any, entries: ListSpot) -> None:
    made = shapes.add_textbox(0, 0, 0, 0)
    _place(made, entries.spot)
    bare_frame(made.text_frame)
    for i, entry in enumerate(entries.items):
        frame = made.text_frame
        paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        paragraph.line_spacing = points(entries.line)
        if i + 1 < len(entries.items) and entry.gap > 0:
            paragraph.space_after = points(entry.gap)
        _set_mark(paragraph, entries, entry.runs)
        fill_paragraph(paragraph, entry.runs, "left")


def _set_mark(paragraph: Any, entries: ListSpot, runs: tuple[TextRun, ...]) -> None:
    # The library has no name for a list's own dots and numbers.
    size = max((run.size for run in runs), default=30)
    indent = int(units(entries.indent or size * 1.1))
    properties = paragraph._p.get_or_add_pPr()
    properties.set("marL", str(indent))
    properties.set("indent", str(-indent))
    if entries.numbered:
        mark = add_mark(properties, "a:buAutoNum")
        mark.set("type", "arabicPeriod")
    else:
        add_mark(properties, "a:buChar").set("char", "•")


def _place(made: Any, spot: Spot) -> None:
    made.left, made.top = units(spot.x), units(spot.y)
    made.width, made.height = units(max(spot.width, 1)), units(max(spot.height, 1))
