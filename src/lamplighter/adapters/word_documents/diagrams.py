"""A diagram as Word's own shapes, in one group that can be changed in Word."""

# lxml, which python-docx builds on, comes without types.
# pyright: reportUnknownMemberType=false, reportPrivateUsage=false

import io
from collections.abc import Iterator
from dataclasses import dataclass
from xml.sax.saxutils import escape

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Emu, Pt
from docx.text.paragraph import Paragraph

from lamplighter.adapters.word_documents.words import clean, quoted
from lamplighter.ports import DrawnArrow, DrawnBox, LaidOutDiagram

# Finder's preview says it can read a group of shapes, and pulls it apart. It doesn't
# know the names Word added in 2015 (w16se), so shapes that ask for those are Word's
# alone and every other program takes the picture.
_OFFICE = "http://schemas.microsoft.com/office/word/2010/"
_SHAPES = (
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    f'xmlns:wpg="{_OFFICE}wordprocessingGroup" '
    f'xmlns:wps="{_OFFICE}wordprocessingShape" '
    'xmlns:w16se="http://schemas.microsoft.com/office/word/2015/wordml/symex"'
)
# The app counts in the web's pixels, of which 96 are an inch.
_PIXEL = Pt(0.75)
# A diagram taller than this is drawn smaller, so it stays on one page.
_TALLEST = Pt(560)
_EDGE = Pt(0.9)
_LINE = Pt(1.1)


def add_diagram(
    paragraph: Paragraph, drawn: LaidOutDiagram, font: str, number: int, wide: Emu
) -> None:
    """Draw the diagram in the paragraph. No other drawing has its `number`."""
    scale = min(_PIXEL, wide / drawn.width, _TALLEST / drawn.height)
    shapes = _Shapes(scale, font)
    needs = "wpg" if drawn.picture is None else "wpg w16se"
    either = parse_xml(
        f"<mc:AlternateContent {nsdecls('w', 'wp', 'a')} {_SHAPES}>"
        f'<mc:Choice Requires="{needs}">{_group(drawn, shapes, number)}</mc:Choice>'
        "</mc:AlternateContent>"
    )
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    if drawn.picture is not None:
        # For a program that can't read the shapes.
        width, height = shapes.long(drawn.width), shapes.long(drawn.height)
        picture = run.part.new_pic_inline(
            io.BytesIO(drawn.picture), Emu(width), Emu(height)
        )
        # Only one of the two is ever shown, so they share the number.
        picture.docPr.id = number
        fallback = parse_xml(
            f"<mc:Fallback {nsdecls('w')} {_SHAPES}><w:drawing/></mc:Fallback>"
        )
        fallback[0].append(picture)
        either.append(fallback)
    run._element.append(either)


def _group(drawn: LaidOutDiagram, shapes: "_Shapes", number: int) -> str:
    width, height = shapes.long(drawn.width), shapes.long(drawn.height)
    return (
        '<w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{width}" cy="{height}"/>'
        f'<wp:docPr id="{number}" name="Diagram {number}" '
        f"descr={quoted(_told(drawn))}/>"
        "<wp:cNvGraphicFramePr/><a:graphic>"
        f'<a:graphicData uri="{_OFFICE}wordprocessingGroup"><wpg:wgp>'
        "<wpg:cNvGrpSpPr/><wpg:grpSpPr><a:xfrm>"
        f'<a:off x="0" y="0"/><a:ext cx="{width}" cy="{height}"/>'
        f'<a:chOff x="0" y="0"/><a:chExt cx="{width}" cy="{height}"/>'
        f"</a:xfrm></wpg:grpSpPr>{''.join(shapes.all_of(drawn))}"
        "</wpg:wgp></a:graphicData></a:graphic></wp:inline></w:drawing>"
    )


def _told(drawn: LaidOutDiagram) -> str:
    """Give the words in it, for a reader that can't see it."""
    boxes = (item for item in drawn.items if isinstance(item, DrawnBox))
    return ". ".join(" ".join(box.lines) for box in boxes if box.lines)


@dataclass(frozen=True)
class _Shapes:
    """Writes each item as a shape. `scale` is Word's units in one of the app's."""

    scale: float
    font: str

    def long(self, length: float) -> int:
        return round(length * self.scale)

    def all_of(self, drawn: LaidOutDiagram) -> Iterator[str]:
        for item in drawn.items:
            yield self._box(item) if isinstance(item, DrawnBox) else self._arrow(item)

    def _box(self, box: DrawnBox) -> str:
        # Word takes the corner as a share of the shorter side, half at most.
        shorter = min(box.width, box.height)
        corner = round(min(box.corner / shorter, 0.5) * 100_000) if shorter else 0
        place = self._place(box.x, box.y, box.width, box.height)
        # A shape with words and no text box can't be typed in.
        kind = '<wps:cNvSpPr txBox="1"/>' if box.lines else "<wps:cNvSpPr/>"
        return (
            f"<wps:wsp>{kind}<wps:spPr>{place}"
            f'<a:prstGeom prst="roundRect"><a:avLst><a:gd name="adj" '
            f'fmla="val {corner}"/></a:avLst></a:prstGeom>'
            f"{_filled(box.fill)}{_edge(box.edge)}</wps:spPr>"
            f"{self._words(box)}"
            '<wps:bodyPr wrap="none" lIns="0" tIns="0" rIns="0" bIns="0" '
            'anchor="ctr"><a:noAutofit/></wps:bodyPr></wps:wsp>'
        )

    def _words(self, box: DrawnBox) -> str:
        if not box.lines:
            return ""
        side = "left" if box.at_left else "center"
        # Word counts in half points here.
        size = max(round(box.size * self.scale / Pt(0.5)), 2)
        font = quoted(self.font)
        look = (
            f"<w:rPr><w:rFonts w:ascii={font} w:hAnsi={font}/>"
            f'<w:color w:val="{box.color}"/><w:sz w:val="{size}"/></w:rPr>'
        )
        lines = "<w:br/>".join(
            f'<w:t xml:space="preserve">{_escaped(line)}</w:t>' for line in box.lines
        )
        return (
            "<wps:txbx><w:txbxContent><w:p><w:pPr>"
            '<w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/>'
            f'<w:jc w:val="{side}"/></w:pPr><w:r>{look}{lines}</w:r></w:p>'
            "</w:txbxContent></wps:txbx>"
        )

    def _arrow(self, arrow: DrawnArrow) -> str:
        across, down = zip(*arrow.points, strict=True)
        left, top = min(across), min(down)
        width, height = max(across) - left, max(down) - top
        first, *others = (
            f'<a:pt x="{self.long(x - left)}" y="{self.long(y - top)}"/>'
            for x, y in arrow.points
        )
        path = f"<a:moveTo>{first}</a:moveTo>" + "".join(
            f"<a:lnTo>{point}</a:lnTo>" for point in others
        )
        # A dotted line only says what a note is about.
        end = '<a:prstDash val="sysDot"/>' if arrow.dotted else ""
        tip = "" if arrow.dotted else '<a:tailEnd type="arrow" w="med" len="med"/>'
        return (
            f"<wps:wsp><wps:cNvSpPr/><wps:spPr>{self._place(left, top, width, height)}"
            "<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/>"
            '<a:rect l="0" t="0" r="r" b="b"/><a:pathLst>'
            f'<a:path w="{self.long(width)}" h="{self.long(height)}" fill="none">'
            f"{path}</a:path></a:pathLst></a:custGeom><a:noFill/>"
            f'<a:ln w="{_LINE}">{_filled(arrow.color)}{end}<a:round/>{tip}</a:ln>'
            "</wps:spPr><wps:bodyPr/></wps:wsp>"
        )

    def _place(self, x: float, y: float, width: float, height: float) -> str:
        return (
            f'<a:xfrm><a:off x="{self.long(x)}" y="{self.long(y)}"/>'
            f'<a:ext cx="{self.long(width)}" cy="{self.long(height)}"/></a:xfrm>'
        )


def _filled(color: str | None) -> str:
    if color is None:
        return "<a:noFill/>"
    return f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'


def _edge(color: str | None) -> str:
    return f'<a:ln w="{_EDGE}">{_filled(color)}</a:ln>'


def _escaped(text: str) -> str:
    # A bare "]]>" is no XML text either.
    return escape(clean(text))
