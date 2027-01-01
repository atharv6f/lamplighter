"""The styles of a Word file, made from a document's look.

They are Word's own styles by name, so the reader can change the look of the
whole file in Word, and its list of headings works.
"""

# lxml, which python-docx builds on, comes without types.
# pyright: reportUnknownMemberType=false, reportPrivateUsage=false
# pyright: reportUnknownVariableType=false

from collections.abc import Iterable
from dataclasses import dataclass

from docx.document import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn

from lamplighter.adapters.word_documents.words import CODE_STYLE, LINK_STYLE
from lamplighter.ports import Look

TITLE = "Title"
ITEM = "List Paragraph"
NOTE = "Note"
QUOTE = "Quote"
CODE = "Code"
CAPTION = "Caption"
TAB = "Tab name"
TABLE_TEXT = "Table text"
TABLE_NAMES = "Table names"

_CODE_FONT = "Menlo"
# The space after a paragraph, as a part of the text's size.
_ROOM = {"tight": 0.5, "normal": 0.8, "airy": 1.2}
_LINE_HEIGHT = 1.3


@dataclass(frozen=True)
class _Style:
    """What one style sets. Sizes and spaces are in points."""

    name: str
    font: str
    size: float
    color: str
    before: float = 0
    after: float = 0
    bold: bool = False
    level: int | None = None
    # A line or a shade beside the text, as Word writes it.
    beside: str = ""


def mixed(over: str, under: str, share: float) -> str:
    """Give the color that `share` of one over another looks like."""
    pairs = zip(_channels(over), _channels(under), strict=True)
    return "#" + "".join(f"{round(a * share + b * (1 - share)):02x}" for a, b in pairs)


def _channels(color: str) -> tuple[int, ...]:
    return tuple(bytes.fromhex(color[1:]))


def room(look: Look) -> float:
    """Give the space after a paragraph, in points."""
    return _ROOM[look.spacing] * look.text_size


def line_color(look: Look) -> str:
    """Give the color of the thin lines, in a table and between sections."""
    return mixed(look.text, look.page, 0.12)


def set_styles(file: Document, look: Look) -> None:
    """Give the file the look's fonts, sizes, colors and spacing."""
    for style in (*_headings(look), *_texts(look)):
        _set(file, style)
    _set_mark(file, LINK_STYLE, f'{_color(look.accent)}<w:u w:val="single"/>')
    code = f"{_fonts(_CODE_FONT)}{_size(look.text_size * 0.92)}"
    _set_mark(file, CODE_STYLE, code)
    if look.page != "#ffffff":
        _set_page_color(file, look.page)


def _headings(look: Look) -> list[_Style]:
    space = room(look)
    # Under the title, each level is a smaller step above the text's size.
    above = max(look.heading_size - look.text_size, 0)
    sizes = [look.text_size + above * step for step in (1, 0.4, 0.15, 0)]
    title = _Style(TITLE, look.heading_font, sizes[0], look.text, 0, space)
    return [
        title,
        *(
            _Style(
                f"Heading {level}",
                look.heading_font,
                size,
                look.text,
                2 * space,
                space / 2,
                bold=level == 4,
                level=level,
            )
            for level, size in enumerate(sizes, 1)
        ),
    ]


def _texts(look: Look) -> list[_Style]:
    font, size, text, quiet = look.text_font, look.text_size, look.text, look.quiet
    space = room(look)
    shade = _shaded(mixed(text, look.page, 0.05))
    side = _borders(("left",), line_color(look), 16)
    return [
        _Style("Normal", font, size, text, 0, space),
        _Style(ITEM, font, size, text, 0, space / 3),
        _Style(NOTE, font, size, text, space, space * 1.5, beside=shade),
        _Style(QUOTE, font, size, quiet, 0, space, beside=side),
        _Style(CODE, _CODE_FONT, size * 0.88, text, space, space * 1.5, beside=shade),
        _Style(CAPTION, font, size, text, space, space / 3, bold=True),
        _Style(TAB, font, size * 0.88, quiet, 0, space, bold=True),
        _Style(TABLE_TEXT, font, size * 0.95, text, space / 3, space / 3),
        _Style(TABLE_NAMES, font, size * 0.88, quiet, space / 3, space / 3),
    ]


def _shaded(color: str) -> str:
    # A line of the shade's own color all round keeps the text off its edge.
    around = _borders(("top", "left", "bottom", "right"), color, 4)
    return f'{around}<w:shd w:val="clear" w:color="auto" w:fill="{color[1:]}"/>'


def _borders(sides: Iterable[str], color: str, eighths: int) -> str:
    lines = "".join(
        f'<w:{side} w:val="single" w:sz="{eighths}" w:space="8" w:color="{color[1:]}"/>'
        for side in sides
    )
    return f"<w:pBdr>{lines}</w:pBdr>"


def _set(file: Document, style: _Style) -> None:
    """Write one style anew, so nothing of Word's own colors and fonts stays."""
    names = [each.name for each in file.styles]
    if style.name not in names:
        file.styles.add_style(style.name, WD_STYLE_TYPE.PARAGRAPH)
    element = file.styles[style.name].element
    for name in ("w:pPr", "w:rPr"):
        for old in element.findall(qn(name)):
            element.remove(old)
    keep = "<w:keepNext/><w:keepLines/>" if style.level or style.name == CAPTION else ""
    level = f'<w:outlineLvl w:val="{style.level - 1}"/>' if style.level else ""
    inset = '<w:ind w:left="180" w:right="180"/>' if style.beside else ""
    element.append(
        parse_xml(
            f"<w:pPr {nsdecls('w')}>{keep}{style.beside}"
            f'<w:spacing w:before="{round(style.before * 20)}" '
            f'w:after="{round(style.after * 20)}" '
            f'w:line="{round(240 * _LINE_HEIGHT)}" w:lineRule="auto"/>'
            f"{inset}{level}</w:pPr>"
        )
    )
    bold = "<w:b/>" if style.bold else '<w:b w:val="0"/>'
    element.append(
        parse_xml(
            f'<w:rPr {nsdecls("w")}>{_fonts(style.font)}{bold}<w:i w:val="0"/>'
            f"{_color(style.color)}{_size(style.size)}</w:rPr>"
        )
    )


def _set_mark(file: Document, name: str, marks: str) -> None:
    """Add a style for some words of a paragraph."""
    element = file.styles.add_style(name, WD_STYLE_TYPE.CHARACTER).element
    element.append(parse_xml(f"<w:rPr {nsdecls('w')}>{marks}</w:rPr>"))


def _fonts(name: str) -> str:
    scripts = ("ascii", "hAnsi", "eastAsia", "cs")
    return f"<w:rFonts {' '.join(f'w:{each}="{name}"' for each in scripts)}/>"


def _color(color: str) -> str:
    return f'<w:color w:val="{color[1:]}"/>'


def _size(points: float) -> str:
    # Word counts in half points.
    half = round(points * 2)
    return f'<w:sz w:val="{half}"/><w:szCs w:val="{half}"/>'


def _set_page_color(file: Document, color: str) -> None:
    """Color the page on the screen. Word prints it white, as it does any page."""
    file.element.insert(
        0, parse_xml(f'<w:background {nsdecls("w")} w:color="{color[1:]}"/>')
    )
    # Word wants it right after how far the page is zoomed.
    zoom = file.settings.element.find(qn("w:zoom"))
    zoom.addnext(parse_xml(f"<w:displayBackgroundShape {nsdecls('w')}/>"))
