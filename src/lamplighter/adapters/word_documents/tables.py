"""A table as Word keeps one: as wide as the text, with thin lines between the rows."""

# lxml, which python-docx builds on, comes without types.
# pyright: reportUnknownMemberType=false, reportPrivateUsage=false
# pyright: reportUnknownVariableType=false

from collections.abc import Sequence
from typing import cast

from docx.document import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Emu
from docx.table import Table

from lamplighter.adapters.word_documents.styles import (
    TABLE_NAMES,
    TABLE_TEXT,
    line_color,
)
from lamplighter.adapters.word_documents.words import saved_runs, write_words
from lamplighter.ports import ArtifactPart, JsonValue, Look

_SIDES = {"right": WD_ALIGN_PARAGRAPH.RIGHT, "center": WD_ALIGN_PARAGRAPH.CENTER}
# A column of long texts gets this many times the room of a column of short
# ones, and no more, so that the short one stays readable.
_NARROWEST = 8
_WIDEST = 40


def add_table(file: Document, part: ArtifactPart, look: Look, wide: Emu) -> Table:
    """Add the table, with its first row said again on every page."""
    lines = [_items(part.body["columns"]), *map(_items, _items(part.body["rows"]))]
    sides = [str(side) for side in _items(part.settings.get("align", []))]
    # Making a cell looks at the whole table, so the cells are taken row by row.
    table = file.add_table(len(lines), len(lines[0]))
    table.autofit = False
    _set_lines(table, line_color(look))
    widths = _widths(lines, wide)
    _set_width(table, sum(widths))
    for column, width in zip(table.columns, widths, strict=True):
        column.width = width
    for number, (row, cells) in enumerate(zip(table.rows, lines, strict=True)):
        for at, (cell, runs) in enumerate(zip(row.cells, cells, strict=True)):
            cell.width = widths[at]
            (paragraph,) = cell.paragraphs
            paragraph.style = TABLE_TEXT if number else TABLE_NAMES
            if at < len(sides) and sides[at] in _SIDES:
                paragraph.alignment = _SIDES[sides[at]]
            write_words(paragraph, runs)
        marks = row._tr.get_or_add_trPr()
        marks.append(parse_xml(f"<w:cantSplit {nsdecls('w')}/>"))
        if not number:
            marks.append(parse_xml(f"<w:tblHeader {nsdecls('w')}/>"))
    return table


def _items(value: JsonValue) -> Sequence[JsonValue]:
    return cast("Sequence[JsonValue]", value)


def _widths(lines: Sequence[Sequence[JsonValue]], wide: Emu) -> list[Emu]:
    """Share the width out by the longest text of each column."""
    longest = [
        min(max(_NARROWEST, *map(_length, column)), _WIDEST)
        for column in zip(*lines, strict=True)
    ]
    return [Emu(wide * length // sum(longest)) for length in longest]


def _length(runs: JsonValue) -> int:
    return sum(len(str(run["text"])) for run in saved_runs(runs))


def _set_width(table: Table, width: int) -> None:
    # Finder's preview takes no notice of the columns' own widths, and squeezes a
    # table that doesn't say its whole width.
    (whole,) = table._tbl.tblPr.findall(qn("w:tblW"))
    whole.set(qn("w:type"), "dxa")
    whole.set(qn("w:w"), str(Emu(width).twips))


def _set_lines(table: Table, color: str) -> None:
    line = f'w:val="single" w:sz="4" w:space="0" w:color="{color[1:]}"'
    # Word calls a file damaged when these stand in another order.
    look = table._tbl.tblPr
    look.insert_element_before(
        parse_xml(
            f"<w:tblBorders {nsdecls('w')}><w:bottom {line}/><w:insideH {line}/>"
            "</w:tblBorders>"
        ),
        "w:tblLayout",
    )
    # The first column starts where the text does.
    look.insert_element_before(
        parse_xml(
            f'<w:tblCellMar {nsdecls("w")}><w:left w:w="0" w:type="dxa"/>'
            '<w:right w:w="160" w:type="dxa"/></w:tblCellMar>'
        ),
        "w:tblLook",
    )
