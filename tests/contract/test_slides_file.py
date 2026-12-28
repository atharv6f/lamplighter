"""What a program that opens the file finds in it: real text, tables and charts."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false

from dataclasses import replace
from io import BytesIO
from typing import Any
from zipfile import ZipFile

import pytest
from pptx import Presentation
from pptx.enum.chart import XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE

from lamplighter.adapters.powerpoint import PowerPointFile
from lamplighter.ports import (
    Align,
    CellSpot,
    ChartSpot,
    LaidOutSlide,
    LaidOutSlides,
    ListItemSpot,
    ListSpot,
    ShapeSpot,
    SlideItem,
    SlidesFile,
    Spot,
    TableSpot,
    TextRun,
    TextSpot,
)
from tests.artifact_kit import part_id

SPOT = Spot(120, 100, 600, 80)
UNITS = 6_350


@pytest.fixture
def writer() -> SlidesFile:
    """Give the one writer there is."""
    return PowerPointFile()


def words(text: str, color: str = "1a2b3c") -> TextRun:
    """Give a run of plain words."""
    return TextRun(text, 60, False, False, color, "Georgia", 0)


def heading(*runs: TextRun, spot: Spot = SPOT) -> TextSpot:
    """Give a heading at the left."""
    return TextSpot(part_id(3), spot, spot.width, True, "left", 66, runs)


def chart(names: tuple[str, ...], values: tuple[float, ...]) -> ChartSpot:
    """Give a line chart."""
    color = "1a2b3c"
    return ChartSpot(
        part_id(4), SPOT, "line", names, values, "ffd400", color, 28, "Georgia"
    )


def cell(row: int, column: int, text: str, wide: int = 1) -> CellSpot:
    """Give a cell with a line under it."""
    runs = (words(text),)
    return CellSpot(
        row, column, 1, wide, "right", "ffffff", "cccccc", 2, (10, 20), runs
    )


def shapes(writer: SlidesFile, *items: SlideItem) -> Any:
    """Give the things on a file's one slide, as a program reads them."""
    slides = LaidOutSlides((LaidOutSlide(part_id(2), "fff4e5", items, ()),))
    deck = Presentation(BytesIO(writer.write("Bakery", slides, ("",))))
    return list(deck.slides[0].shapes)


def test_the_file_has_each_slide_with_its_color_title_and_notes(
    writer: SlidesFile,
) -> None:
    slides = LaidOutSlides(
        tuple(
            LaidOutSlide(part_id(n), color, (heading(words(f"Slide {n}")),), ())
            for n, color in ((1, "fff4e5"), (2, "000000"))
        )
    )
    deck: Any = Presentation(
        BytesIO(writer.write("Bakery", slides, ("Say hello.\nThen wait.", "")))
    )
    assert deck.core_properties.title == "Bakery"
    assert (deck.slide_width, deck.slide_height) == (1920 * UNITS, 1080 * UNITS)
    first, second = deck.slides
    assert str(first.background.fill.fore_color.rgb) == "FFF4E5"
    assert [each.shapes.title.text_frame.text for each in (first, second)] == [
        "Slide 1",
        "Slide 2",
    ]
    assert first.notes_slide.notes_text_frame.text == "Say hello.\nThen wait."
    assert not second.has_notes_slide


def test_text_keeps_its_place_letters_and_breaks(writer: SlidesFile) -> None:
    bold = TextRun("noon", 72, True, True, "ffd400", "Avenir Next", 4)
    (made,) = shapes(writer, heading(words("Sold by "), bold, words("\n"), words("!")))
    assert (made.left, made.top) == (120 * UNITS, 100 * UNITS)
    assert made.width > 600 * UNITS
    paragraph = made.text_frame.paragraphs[0]
    assert paragraph.text == "Sold by noon\v!"
    run = paragraph.runs[1]
    assert (run.font.size.pt, run.font.bold, run.font.italic) == (36, True, True)
    assert (run.font.name, str(run.font.color.rgb)) == ("Avenir Next", "FFD400")
    assert run._r.rPr.get("spc") == "200"


@pytest.mark.parametrize(
    ("spot", "ink", "align", "left", "width"),
    [
        # A short text has room enough in a wide box.
        (Spot(120, 100, 1680, 66), 300, "left", 120, 1680),
        # One that fills its box gets a third more, away from where it starts.
        (Spot(120, 100, 600, 66), 600, "left", 120, 814),
        (Spot(1200, 100, 600, 66), 600, "right", 986, 814),
        # No box reaches past the slide.
        (Spot(120, 100, 1680, 66), 1600, "left", 120, 1800),
        (Spot(120, 100, 1680, 66), 1600, "right", 0, 1800),
        (Spot(120, 100, 1740, 66), 1700, "center", 60, 1860),
        # A long text gets a little.
        (Spot(120, 100, 600, 400), 600, "left", 120, 616),
    ],
)
def test_a_text_has_room_for_wider_letters_but_not_past_the_slide(
    writer: SlidesFile, spot: Spot, ink: float, align: Align, left: int, width: int
) -> None:
    text = TextSpot(part_id(3), spot, ink, False, align, 66, (words("9/10"),))
    (made,) = shapes(writer, text)
    assert made.left / UNITS == pytest.approx(left, abs=1)
    assert made.width / UNITS == pytest.approx(width, abs=1)


def test_a_centered_text_stays_in_its_middle(writer: SlidesFile) -> None:
    text = TextSpot(part_id(3), SPOT, 600, False, "center", 66, (words("9/10"),))
    (made,) = shapes(writer, text)
    assert abs((made.left + made.width / 2) - 420 * UNITS) < UNITS


def test_what_is_in_front_on_the_slide_is_in_front_in_the_file(
    writer: SlidesFile,
) -> None:
    block = ShapeSpot(SPOT, "ffd400", None, 0, 12)
    outline = ShapeSpot(SPOT, None, "1a2b3c", 4, 0)
    made = shapes(writer, block, heading(words("On the block")), outline)
    assert [each.has_text_frame and each.text_frame.text for each in made] == [
        "",
        "On the block",
        "",
    ]
    assert str(made[0].fill.fore_color.rgb) == "FFD400"
    assert str(made[2].line.color.rgb) == "1A2B3C"


@pytest.mark.parametrize(("numbered", "mark"), [(True, "buAutoNum"), (False, "buChar")])
def test_a_list_is_one_box_with_real_marks(
    writer: SlidesFile, numbered: bool, mark: str
) -> None:
    items = tuple(ListItemSpot((words(each),), 8) for each in ("Rye", "Oat"))
    (made,) = shapes(writer, ListSpot(part_id(3), SPOT, numbered, 40, 30, items))
    paragraphs = made.text_frame.paragraphs
    assert [each.text for each in paragraphs] == ["Rye", "Oat"]
    assert all(mark in each._p.xml for each in paragraphs)


def test_a_table_is_a_table_with_its_own_lines_and_wide_cells(
    writer: SlidesFile,
) -> None:
    cells = (cell(0, 0, "Costs", wide=2), cell(1, 0, "Oven"), cell(1, 1, "900"))
    table = TableSpot(part_id(3), SPOT, (400, 200), (40, 40), cells)
    (made,) = shapes(writer, table)
    assert [each.width for each in made.table.columns] == [400 * UNITS, 200 * UNITS]
    assert made.table.cell(0, 0).is_merge_origin
    assert made.table.cell(1, 1).text_frame.text == "900"
    lines = made.table.cell(1, 1)._tc.tcPr.xml
    assert "CCCCCC" in lines and lines.index("a:lnB") < lines.index("FFFFFF")


def test_wide_cells_that_lie_on_each_other_still_make_a_file(
    writer: SlidesFile,
) -> None:
    cells = (cell(0, 0, "One", wide=2), cell(0, 1, "Two", wide=2))
    table = TableSpot(part_id(3), SPOT, (200, 200, 200), (40,), cells)
    assert shapes(writer, table)[0].table.cell(0, 0).text_frame.text == "One"


def test_a_chart_is_a_chart_with_its_numbers_in_it(writer: SlidesFile) -> None:
    (made,) = shapes(writer, chart(("Aug", "Sep"), (12, 19.5)))
    (plot,) = made.chart.plots
    assert list(plot.categories) == ["Aug", "Sep"]
    assert list(plot.series[0].values) == [12, 19.5]
    assert made.chart.value_axis.minimum_scale == 0


def test_a_chart_below_zero_shows_all_of_it(writer: SlidesFile) -> None:
    (made,) = shapes(writer, chart(("Aug", "Sep"), (-12, 19)))
    assert made.chart.value_axis.minimum_scale is None


def test_a_chart_with_no_numbers_is_left_out(writer: SlidesFile) -> None:
    assert shapes(writer, chart((), ())) == []


@pytest.mark.parametrize(
    "name",
    ["=1+1", "{=1+1}", "https://a.example/x", "mailto:a@b.example", "internal:A1"],
)
def test_a_name_from_outside_is_never_a_formula_or_a_link(
    writer: SlidesFile, name: str
) -> None:
    slides = LaidOutSlides(
        (LaidOutSlide(part_id(2), "ffffff", (chart((name, "Sep"), (1, 2)),), ()),)
    )
    with ZipFile(BytesIO(writer.write("Bakery", slides, ("",)))) as file:
        (sheet,) = (each for each in file.namelist() if each.endswith(".xlsx"))
        with ZipFile(BytesIO(file.read(sheet))) as inner:
            page = inner.read("xl/worksheets/sheet1.xml").decode()
    assert "<f>" not in page and "<hyperlink" not in page


def test_what_a_file_can_not_hold_is_left_out(writer: SlidesFile) -> None:
    (made,) = shapes(writer, heading(words("Bre\x00ad\x0b \ud800rye")))
    assert made.text_frame.text == "Bread rye"


def test_a_long_title_is_cut(writer: SlidesFile) -> None:
    file = writer.write("Bread " * 100, LaidOutSlides(()), ())
    assert len(Presentation(BytesIO(file)).core_properties.title) == 255


def test_a_chart_looks_as_it_does_on_the_slide(writer: SlidesFile) -> None:
    line, bars = (
        shapes(writer, replace(chart(("Aug", "Sep"), (12, 19.5)), kind=kind))[0].chart
        for kind in ("line", "bar")
    )
    for made in (line, bars):
        assert not made.has_legend and not made.has_title
        assert not made.value_axis.visible
        assert not made.value_axis.has_major_gridlines
        labels = made.plots[0].data_labels
        assert (labels.show_value, labels.number_format) == (True, "#,##0.###")
        assert not labels.number_format_is_linked
    assert line.plots[0].data_labels.position == XL_LABEL_POSITION.ABOVE
    assert bars.plots[0].data_labels.position == XL_LABEL_POSITION.OUTSIDE_END
    series = bars.plots[0].series[0]
    assert str(series.format.fill.fore_color.rgb) == "FFD400"
    assert not line.plots[0].series[0].smooth and not series.invert_if_negative


def test_whole_numbers_on_a_chart_have_no_point(writer: SlidesFile) -> None:
    (made,) = shapes(writer, chart(("Aug", "Sep"), (1200, 19)))
    assert made.chart.plots[0].data_labels.number_format == "#,##0"


def test_a_line_that_would_just_fit_does_not_wrap(writer: SlidesFile) -> None:
    long = replace(SPOT, height=400)
    one, many = (
        shapes(writer, heading(words("Sold by noon"), spot=spot))[0]
        for spot in (SPOT, long)
    )
    assert one.text_frame.word_wrap and many.text_frame.word_wrap
    assert one.width > 750 * UNITS
    assert 600 * UNITS < many.width < 630 * UNITS
    assert one.text_frame.margin_left == one.text_frame.margin_top == 0


def test_a_list_keeps_its_indent_and_its_gaps(writer: SlidesFile) -> None:
    items = tuple(ListItemSpot((words(each),), 8) for each in ("Rye", "Oat"))
    (made,) = shapes(writer, ListSpot(part_id(3), SPOT, False, 40, 30, items))
    first, last = (each._p.pPr for each in made.text_frame.paragraphs)
    assert (first.get("marL"), first.get("indent")) == (
        str(30 * UNITS),
        str(-30 * UNITS),
    )
    assert "spcAft" in first.xml and "spcAft" not in last.xml


def test_only_the_first_heading_is_the_title(writer: SlidesFile) -> None:
    plain = TextSpot(part_id(4), SPOT, 600, False, "left", 66, (words("Small"),))
    made = shapes(writer, plain, heading(words("One")), heading(words("Two")))
    assert [each.is_placeholder for each in made] == [False, True, False]


def test_a_block_has_round_corners_only_where_the_slide_has(
    writer: SlidesFile,
) -> None:
    square, round_one = shapes(
        writer,
        ShapeSpot(SPOT, "ffd400", None, 0, 0),
        ShapeSpot(SPOT, "ffd400", None, 0, 20),
    )
    assert square.auto_shape_type == MSO_SHAPE.RECTANGLE
    assert round_one.auto_shape_type == MSO_SHAPE.ROUNDED_RECTANGLE
    assert round_one.adjustments[0] == pytest.approx(0.25, abs=0.001)
