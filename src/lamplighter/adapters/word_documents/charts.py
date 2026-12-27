"""A chart as Word keeps one: drawn by Word, with its numbers in a small Excel file."""

# lxml, which python-docx builds on, and XlsxWriter come without types.
# pyright: reportUnknownMemberType=false, reportPrivateUsage=false
# pyright: reportMissingTypeStubs=false, reportArgumentType=false

import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import cast

from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Emu, Inches
from docx.text.paragraph import Paragraph
from xlsxwriter import Workbook

from lamplighter.adapters.word_documents.styles import line_color, mixed
from lamplighter.adapters.word_documents.words import clean, quoted
from lamplighter.ports import JsonObject, JsonValue, Look

_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_CHART_TYPE = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
_BOOK_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_HEIGHT = Inches(2.6)
_TAB = "Numbers"
# Any day will do, and always the same one, so that a document gives the same
# bytes each time.
_MADE = datetime(2000, 1, 1)
_NAMES, _VALUES = 111, 222


@dataclass(frozen=True)
class _Chart:
    """What a chart shows: a number for each name, in each series."""

    is_bars: bool
    title: str
    corner: str
    series: tuple[str, ...]
    names: tuple[str, ...]
    rows: tuple[tuple[float, ...], ...]


def add_chart(
    paragraph: Paragraph, body: JsonObject, look: Look, count: int, wide: Emu
) -> None:
    """Draw the chart in the paragraph. `count` is its number in the file."""
    chart = _chart(body)
    package = paragraph.part.package
    book = Part(
        PackURI(f"/word/embeddings/chart{count}.xlsx"),
        _BOOK_TYPE,
        _workbook(chart),
        package,
    )
    drawing = Part(PackURI(f"/word/charts/chart{count}.xml"), _CHART_TYPE, b"", package)
    numbers = drawing.relate_to(book, f"{_OFFICE}/package")
    drawing._blob = _chart_text(chart, look, numbers).encode()
    related = paragraph.part.relate_to(drawing, f"{_OFFICE}/chart")
    told = quoted(_told(chart))
    paragraph.add_run()._element.append(
        parse_xml(
            f"<w:drawing {nsdecls('w', 'wp', 'a', 'c', 'r')}>"
            '<wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{wide}" cy="{_HEIGHT}"/>'
            f'<wp:docPr id="{count}" name="Chart {count}" descr={told}/>'
            '<wp:cNvGraphicFramePr/><a:graphic><a:graphicData uri="'
            'http://schemas.openxmlformats.org/drawingml/2006/chart">'
            f'<c:chart r:id="{related}"/></a:graphicData></a:graphic>'
            "</wp:inline></w:drawing>"
        )
    )


def _chart(body: JsonObject) -> _Chart:
    rows = [cast("Sequence[JsonValue]", row) for row in _items(body["rows"])]
    corner, *series = [clean(str(name)) for name in _items(body["columns"])]
    return _Chart(
        body["type"] == "bar",
        clean(str(body.get("title", ""))),
        corner,
        tuple(series),
        tuple(clean(str(row[0])) for row in rows),
        tuple(tuple(cast("Sequence[float]", row[1:])) for row in rows),
    )


def _items(value: JsonValue) -> Sequence[JsonValue]:
    return cast("Sequence[JsonValue]", value)


def _told(chart: _Chart) -> str:
    """Give the chart in words, for a reader that can't see it."""
    rows = [
        f"{name}: {', '.join(map(_number, row))}"
        for name, row in zip(chart.names, chart.rows, strict=True)
    ]
    return ". ".join(filter(None, (chart.title, ", ".join(chart.series), *rows)))


def _number(value: float) -> str:
    return f"{value:,}"


def _workbook(chart: _Chart) -> bytes:
    """Give the numbers as the Excel file that Word opens for "Edit Data"."""
    out = io.BytesIO()
    file = Workbook(out, {"in_memory": True})
    file.set_properties({"created": _MADE})
    sheet = file.add_worksheet(_TAB)
    for column, name in enumerate((chart.corner, *chart.series)):
        sheet.write_string(0, column, name)
    for row, (name, values) in enumerate(zip(chart.names, chart.rows, strict=True), 1):
        sheet.write_string(row, 0, name)
        for column, value in enumerate(values, 1):
            sheet.write_number(row, column, value)
    file.close()
    return out.getvalue()


def _chart_text(chart: _Chart, look: Look, numbers: str) -> str:
    colors = (
        look.accent,
        look.text,
        mixed(look.accent, look.page, 0.45),
        mixed(look.text, look.page, 0.45),
    )
    series = "".join(
        _series(chart, at, color)
        for at, color in zip(range(len(chart.series)), colors, strict=False)
    )
    sides = f'<c:axId val="{_NAMES}"/><c:axId val="{_VALUES}"/>'
    if chart.is_bars:
        drawn = (
            '<c:barChart><c:barDir val="col"/><c:grouping val="clustered"/>'
            f'<c:varyColors val="0"/>{series}<c:gapWidth val="90"/>{sides}</c:barChart>'
        )
    else:
        drawn = (
            '<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>'
            f'{series}<c:marker val="1"/>{sides}</c:lineChart>'
        )
    several = len(chart.series) > 1
    legend = '<c:legend><c:legendPos val="t"/><c:overlay val="0"/></c:legend>'
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f"<c:chartSpace {nsdecls('c', 'a', 'r')}>"
        '<c:roundedCorners val="0"/><c:chart>'
        f'<c:autoTitleDeleted val="1"/><c:plotArea><c:layout/>{drawn}'
        f"{_sides(chart, look)}</c:plotArea>{legend if several else ''}"
        '<c:plotVisOnly val="1"/></c:chart>'
        "<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>"
        f"{_letters(look)}"
        f'<c:externalData r:id="{numbers}"><c:autoUpdate val="0"/></c:externalData>'
        "</c:chartSpace>"
    )


def _letters(look: Look) -> str:
    font = f'<a:latin typeface="{look.text_font}"/>'
    # In hundredths of a point.
    size = round(look.text_size * 80)
    return (
        f'<c:txPr><a:bodyPr/><a:p><a:pPr><a:defRPr sz="{size}">'
        f"{_fill(look.quiet)}{font}</a:defRPr></a:pPr>"
        '<a:endParaRPr lang="en-US"/></a:p></c:txPr>'
    )


def _fill(color: str) -> str:
    return f'<a:solidFill><a:srgbClr val="{color[1:]}"/></a:solidFill>'


def _series(chart: _Chart, at: int, color: str) -> str:
    column = "BCDE"[at]
    last = len(chart.rows) + 1
    names = "".join(
        f'<c:pt idx="{row}"><c:v>{_text(name)}</c:v></c:pt>'
        for row, name in enumerate(chart.names)
    )
    values = "".join(
        f'<c:pt idx="{row}"><c:v>{value[at]}</c:v></c:pt>'
        for row, value in enumerate(chart.rows)
    )
    count = f'<c:ptCount val="{len(chart.rows)}"/>'
    if chart.is_bars:
        look = f"<c:spPr>{_fill(color)}</c:spPr>" + '<c:invertIfNegative val="0"/>'
        labels = _labels(chart) if len(chart.series) == 1 else ""
    else:
        look = (
            f'<c:spPr><a:ln w="25400" cap="rnd">{_fill(color)}<a:round/></a:ln>'
            "</c:spPr>"
            '<c:marker><c:symbol val="circle"/><c:size val="6"/>'
            f"<c:spPr>{_fill(color)}<a:ln><a:noFill/></a:ln></c:spPr></c:marker>"
        )
        labels = ""
    end = "" if chart.is_bars else '<c:smooth val="0"/>'
    return (
        f'<c:ser><c:idx val="{at}"/><c:order val="{at}"/>'
        f"<c:tx><c:strRef><c:f>{_TAB}!${column}$1</c:f><c:strCache>"
        f'<c:ptCount val="1"/><c:pt idx="0"><c:v>{_text(chart.series[at])}</c:v></c:pt>'
        f"</c:strCache></c:strRef></c:tx>{look}{labels}"
        f"<c:cat><c:strRef><c:f>{_TAB}!$A$2:$A${last}</c:f>"
        f"<c:strCache>{count}{names}</c:strCache></c:strRef></c:cat>"
        f"<c:val><c:numRef><c:f>{_TAB}!${column}$2:${column}${last}</c:f>"
        f"<c:numCache><c:formatCode>General</c:formatCode>{count}{values}"
        f"</c:numCache></c:numRef></c:val>{end}</c:ser>"
    )


def _labels(chart: _Chart) -> str:
    """Give the number on each bar."""
    return (
        f'<c:dLbls>{_number_look(chart)}<c:dLblPos val="outEnd"/>'
        '<c:showLegendKey val="0"/><c:showVal val="1"/><c:showCatName val="0"/>'
        '<c:showSerName val="0"/><c:showPercent val="0"/><c:showBubbleSize val="0"/>'
        "</c:dLbls>"
    )


def _number_look(chart: _Chart) -> str:
    # With places that may be missing, Word would write "1,200." for 1200. A
    # small whole number may have a half between two lines.
    values = [abs(value) for row in chart.rows for value in row]
    are_whole = all(float(value).is_integer() for value in values)
    look = "#,##0" if are_whole and max(values) >= 10 else "General"
    return f'<c:numFmt formatCode="{look}" sourceLinked="0"/>'


def _text(words: str) -> str:
    return words.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _sides(chart: _Chart, look: Look) -> str:
    """Give the names along the bottom, and the numbers with a thin line at each."""
    line = f'<c:spPr><a:ln w="6350">{_fill(line_color(look))}</a:ln></c:spPr>'
    none = "<c:spPr><a:ln><a:noFill/></a:ln></c:spPr>"
    ticks = '<c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
    way = '<c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/>'
    return (
        f'<c:catAx><c:axId val="{_NAMES}"/>{way}<c:axPos val="b"/>{ticks}'
        f'<c:tickLblPos val="low"/>{line}<c:crossAx val="{_VALUES}"/>'
        '<c:crosses val="autoZero"/></c:catAx>'
        f'<c:valAx><c:axId val="{_VALUES}"/>{way}<c:axPos val="l"/>'
        f"<c:majorGridlines>{line}</c:majorGridlines>"
        f"{_number_look(chart)}{ticks}"
        f'<c:tickLblPos val="nextTo"/>{none}<c:crossAx val="{_NAMES}"/>'
        '<c:crosses val="autoZero"/></c:valAx>'
    )
