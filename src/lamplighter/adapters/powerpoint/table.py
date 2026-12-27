"""A table in a PowerPoint file, with the slide's own colors and lines."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportPrivateUsage=false, reportUnknownArgumentType=false

from typing import Any

from pptx.enum.text import MSO_ANCHOR
from pptx.util import Emu

from lamplighter.adapters.powerpoint.words import add_mark, color, fill_paragraph, units
from lamplighter.ports import CellSpot, TableSpot

_SIDES = ("a:lnL", "a:lnR", "a:lnT", "a:lnB")


def add_table(shapes: Any, table: TableSpot) -> None:
    """Put a table on a slide."""
    spot = table.spot
    graphic = shapes.add_table(
        len(table.rows),
        len(table.columns),
        units(spot.x),
        units(spot.y),
        units(spot.width),
        units(spot.height),
    )
    made = graphic.table
    # PowerPoint would paint its own blue header and stripes.
    made.first_row = made.horz_banding = False
    for column, width in zip(made.columns, table.columns, strict=True):
        column.width = units(width)
    for row, height in zip(made.rows, table.rows, strict=True):
        row.height = units(height)
    for cell in table.cells:
        _fill_cell(made, cell)


def _fill_cell(made: Any, cell: CellSpot) -> None:
    target = made.cell(cell.row, cell.column)
    _merge(made, cell)
    target.vertical_anchor = MSO_ANCHOR.MIDDLE
    target.margin_left, target.margin_right = (units(each) for each in cell.padding)
    target.margin_top = target.margin_bottom = Emu(0)
    fill_paragraph(target.text_frame.paragraphs[0], cell.runs, cell.align)
    # The lines come before the fill in the file, or PowerPoint calls it broken.
    _draw_lines(target._tc.get_or_add_tcPr(), cell)
    if cell.fill is None:
        target.fill.background()
    else:
        target.fill.solid()
        target.fill.fore_color.rgb = color(cell.fill)


def _merge(made: Any, cell: CellSpot) -> None:
    rows = range(cell.row, cell.row + cell.row_span)
    columns = range(cell.column, cell.column + cell.column_span)
    covered = [made.cell(row, column) for row in rows for column in columns]
    # A page may lay two wide cells over each other. A file can't.
    if len(covered) > 1 and not any(
        each.is_merge_origin or each.is_spanned for each in covered
    ):
        covered[0].merge(covered[-1])


def _draw_lines(properties: Any, cell: CellSpot) -> None:
    # The library has no way to set a cell's lines. Without them named, the
    # table's style draws white ones.
    for side in _SIDES:
        line = add_mark(properties, side)
        if side == "a:lnB" and cell.rule is not None and cell.rule_width > 0:
            line.set("w", str(int(units(cell.rule_width))))
            paint = add_mark(line, "a:solidFill")
            add_mark(paint, "a:srgbClr").set("val", cell.rule.upper())
        else:
            line.set("w", "0")
            add_mark(line, "a:noFill")
