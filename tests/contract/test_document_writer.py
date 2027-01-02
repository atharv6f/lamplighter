"""The promises of the port that makes Word files, read back with python-docx."""

import asyncio
import io
import re
import zipfile
from dataclasses import replace
from itertools import count
from typing import Any

import docx
import openpyxl
import pytest
from docx.oxml.ns import qn
from PIL import Image

from lamplighter.adapters import WordDocuments
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    ArtifactAt,
    ArtifactHead,
    DocumentWriter,
    DrawnArrow,
    DrawnBox,
    Failure,
    JsonValue,
    LaidOutDiagram,
    Look,
    Unreadable,
)

LOOK = Look(
    "Green", "#f4f7f1", "#1d2b1f", "#6b7a6c", "#2f7d4f", "Georgia", "Verdana",
    24, 11, "airy", 0,
)  # fmt: skip
# The first time a file inside a zip can carry.
COMPATIBILITY = "http://schemas.openxmlformats.org/markup-compatibility/2006"
SHAPE = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
NO_TIME = (1980, 1, 1, 0, 0, 0)
MADE_AT = "2026-01-12T09:00:00.000000Z"
CHART = "```chart\ntype: bar\ntitle: Visits\nDay, Mine & yours\nSat, 1200\nSun, 95\n```"


@pytest.fixture
def writer() -> DocumentWriter:
    return WordDocuments()


def document(text: str) -> ArtifactAt:
    ids = (f"p-{number:012x}" for number in count(1))
    parts = MarkdownDocuments().read(text, lambda: next(ids))
    assert not isinstance(parts, Unreadable), parts
    head = ArtifactHead(
        "a-00000000000a", "document", "Boat <trip>", False, False, 1, "", MADE_AT, None
    )
    return with_edits(ArtifactAt(head, 1, LOOK, ()), parts)


def made(writer: DocumentWriter, text: str) -> bytes:
    return bytes_of(writer, document(text))


def bytes_of(writer: DocumentWriter, at: ArtifactAt) -> bytes:
    data = asyncio.run(writer.write(at, {}))
    assert isinstance(data, bytes), data
    return data


def read(writer: DocumentWriter, text: str) -> Any:
    return opened(made(writer, text))


def opened(data: bytes) -> Any:
    return docx.Document(io.BytesIO(data))


def inside(data: bytes, name: str) -> str:
    return zipfile.ZipFile(io.BytesIO(data)).read(name).decode()


def test_each_part_is_there_in_order_as_what_it_is(writer: DocumentWriter) -> None:
    text = (
        "# Trip\n\nOne.\n\n## Costs\n\n> [!NOTE]\n> Ask.\n\n> Said.\n\n```\nx = 1\n```"
    )
    file = read(writer, text)
    assert [(each.style.name, each.text) for each in file.paragraphs] == [
        ("Title", "Trip"),
        ("Normal", "One."),
        ("Heading 2", "Costs"),
        ("Note", "Ask."),
        ("Quote", "Said."),
        ("Code", "x = 1"),
    ]
    assert file.core_properties.title == ""
    assert file.core_properties.author == ""


def test_with_two_headings_of_the_highest_level_none_is_the_title(
    writer: DocumentWriter,
) -> None:
    file = read(writer, "# One\n\n# Two")
    assert [each.style.name for each in file.paragraphs] == ["Heading 1", "Heading 1"]


def test_words_keep_their_marks_and_their_links(writer: DocumentWriter) -> None:
    text = "a **b** *c* ~~d~~ `e` [f](https://made-up.example/?a=1&b=2)"
    (paragraph,) = read(writer, text).paragraphs
    runs = {run.text: run for run in paragraph.runs}
    assert runs["b"].bold and runs["c"].italic and runs["d"].font.strike
    assert runs["e"].style.name == "Code words"
    (link,) = paragraph.hyperlinks
    assert (link.text, link.address) == ("f", "https://made-up.example/?a=1&b=2")


def test_the_look_is_in_the_styles(writer: DocumentWriter) -> None:
    styles = read(writer, "# Trip").styles
    text, title = styles["Normal"].font, styles["Title"].font
    assert (text.name, text.size.pt, str(text.color.rgb)) == ("Verdana", 11, "1D2B1F")
    assert (title.name, title.size.pt) == ("Georgia", 24)


def test_a_list_counts_on_and_a_new_one_starts_anew(writer: DocumentWriter) -> None:
    text = "1. a\n2. b\n   - under\n3. c\n\nText.\n\n1. d\n\nText.\n\n7. e"
    file = read(writer, text)
    lists = {
        each.text: (each._p.pPr.numPr.numId.val, each._p.pPr.numPr.ilvl.val)
        for each in file.paragraphs
        if each._p.pPr.numPr is not None
    }
    assert lists["a"] == lists["b"] == lists["c"]
    assert lists["under"][1] == 1
    assert len({lists["a"][0], lists["under"][0], lists["d"][0], lists["e"][0]}) == 4
    numbering = inside(made(writer, text), "word/numbering.xml")
    first = re.search(
        rf'w:numId="{lists["e"][0]}".*?startOverride w:val="(\d+)"', numbering
    )
    assert first is not None and first[1] == "7"


def test_a_box_can_be_ticked_in_word(writer: DocumentWriter) -> None:
    body = inside(made(writer, "- [ ] a\n- [x] b"), "word/document.xml")
    assert re.findall(r'w14:checked w14:val="(\d)"', body) == ["0", "1"]


def test_a_table_is_a_table_with_its_sides(writer: DocumentWriter) -> None:
    file = read(writer, "| What | EUR |\n|---|---:|\n| Rope | **14** |\n| Map | 3 |")
    (table,) = file.tables
    cells = [[cell.text for cell in row.cells] for row in table.rows]
    assert cells == [["What", "EUR"], ["Rope", "14"], ["Map", "3"]]
    assert table.cell(1, 1).paragraphs[0].alignment == 2
    assert "w:tblHeader" in table.rows[0]._tr.xml
    assert "w:tblHeader" not in table.rows[1]._tr.xml


def test_a_table_says_that_it_is_as_wide_as_the_text(writer: DocumentWriter) -> None:
    file = read(writer, "| Who | Cups |\n|---|--:|\n| Noor | 3 |")
    (table,), (section,) = file.tables, file.sections
    wide = section.page_width - section.left_margin - section.right_margin
    (width,) = table._tbl.tblPr.findall(qn("w:tblW"))
    assert width.get(qn("w:type")) == "dxa"
    # The file counts in twentieths of a point, each 635 of python-docx's units.
    assert int(width.get(qn("w:w"))) == pytest.approx(wide / 635, abs=1)


def test_a_chart_is_drawn_by_word_with_its_numbers(writer: DocumentWriter) -> None:
    data = made(writer, f"{CHART}\n\n{CHART.replace('bar', 'line')}")
    bars, lines = (inside(data, f"word/charts/chart{n}.xml") for n in (1, 2))
    assert "<c:barChart>" in bars and "<c:lineChart>" in lines
    assert re.findall(r"<c:v>(.*?)</c:v>", bars) == [
        "Mine &amp; yours", "Sat", "Sun", "1200", "95",
    ]  # fmt: skip
    book = zipfile.ZipFile(io.BytesIO(data)).read("word/embeddings/chart1.xlsx")
    sheet: Any = openpyxl.load_workbook(io.BytesIO(book))["Numbers"]
    rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
    assert rows == [["Day", "Mine & yours"], ["Sat", 1200], ["Sun", 95]]
    assert 'descr="Visits. Mine &amp; yours. Sat: 1,200. Sun: 95"' in inside(
        data, "word/document.xml"
    )


def test_a_chart_that_cannot_be_drawn_stays_as_it_was_written(
    writer: DocumentWriter,
) -> None:
    file = read(writer, "```chart\ntype: pie\nSat, 3\n```")
    assert "type: pie" in file.paragraphs[0].text


def test_nothing_in_the_file_is_fetched(writer: DocumentWriter) -> None:
    text = f"![a](https://made-up.example/p.png)\n\n{CHART}"
    archive = zipfile.ZipFile(io.BytesIO(made(writer, text)))
    related = [
        archive.read(name).decode()
        for name in archive.namelist()
        if name.endswith(".rels")
    ]
    assert related and not any("External" in each for each in related)


def test_a_link_to_a_file_leads_nowhere(writer: DocumentWriter) -> None:
    data = with_runs(writer, [{"text": "Rope", "link": "file:///etc/hosts"}])
    (paragraph,) = docx.Document(io.BytesIO(data)).paragraphs
    assert (paragraph.text, paragraph.hyperlinks) == ("Rope", [])


def with_runs(writer: DocumentWriter, runs: JsonValue) -> bytes:
    at = document("Rope")
    part = replace(at.parts[0], body={"runs": runs})
    data = asyncio.run(writer.write(replace(at, parts=(part,)), {}))
    assert isinstance(data, bytes), data
    return data


def test_a_sign_a_file_cannot_hold_does_not_break_it(writer: DocumentWriter) -> None:
    data = with_runs(writer, [{"text": "Ro\x0bpe"}])
    assert docx.Document(io.BytesIO(data)).paragraphs[0].text == "Rope"


def test_a_list_starts_where_the_document_has_it(writer: DocumentWriter) -> None:
    data = made(writer, "0. Boil\n1. Eat")
    with zipfile.ZipFile(io.BytesIO(data)) as inside:
        numbers = inside.read("word/numbering.xml").decode()
    assert '<w:startOverride w:val="0"/>' in numbers


def test_the_same_version_gives_the_same_bytes(writer: DocumentWriter) -> None:
    text = f"# Trip\n\n- a\n\n{CHART}"
    first = made(writer, text)
    assert first == made(writer, text)
    # The title and the time are the artifact's own now, not the version's.
    at = document(text)
    later = replace(at.head, title="Tour", version=2, changed_at="2026-02-01T09:00:00Z")
    assert first == bytes_of(writer, replace(at, head=later))
    # Two files made in one second would be the same even with the time in them.
    with zipfile.ZipFile(io.BytesIO(first)) as inside:
        assert b"dcterms:" not in inside.read("docProps/core.xml")
        assert {each.date_time for each in inside.infolist()} == {NO_TIME}


DIAGRAM = '```diagram\ntitle: Way\n{"boxes": [{"id": "a", "text": "A"}]}\n```'
DRAWN = LaidOutDiagram(
    400,
    100,
    (
        DrawnBox(0, 0, 400, 100, 9, "f3f4f4", None, (), "6b6e70", 12, False),
        DrawnBox(4, 2, 60, 14, 0, None, None, ("Hall",), "6b6e70", 12, True),
        DrawnArrow(((110, 50), (150, 20), (200, 50)), "6b6e70", False),
        DrawnArrow(((300, 90), (300, 60)), "6b6e70", True),
        DrawnBox(
            10, 30, 100, 40, 6, "ffffff", "c0c1c1", ("Send <it>", "back"),
            "2b2d2e", 14, False,
        ),
    ),
)  # fmt: skip


def with_diagram(
    writer: DocumentWriter, drawn: LaidOutDiagram, text: str = DIAGRAM
) -> bytes:
    at = document(text)
    places = {part.part_id: drawn for part in at.parts if part.kind == "diagram"}
    data = asyncio.run(writer.write(at, places))
    assert isinstance(data, bytes), data
    return data


def test_a_diagram_is_words_own_shapes(writer: DocumentWriter) -> None:
    data = with_diagram(writer, DRAWN)
    body = opened(data).element.body
    shapes = body.findall(f".//{{{SHAPE}}}wsp")
    assert len(shapes) == 5
    texts = ["".join(each.text for each in shape.iter(qn("w:t"))) for shape in shapes]
    assert texts == ["", "Hall", "", "", "Send <it>back"]
    # Only the arrow that isn't dotted has a tip.
    assert len(list(body.iter(qn("a:tailEnd")))) == 1
    assert data == with_diagram(writer, DRAWN)


@pytest.mark.parametrize(("width", "height"), [(4_000, 100), (100, 4_000)])
def test_a_large_diagram_fits_on_a_page(
    writer: DocumentWriter, width: float, height: float
) -> None:
    data = with_diagram(writer, LaidOutDiagram(width, height, DRAWN.items))
    file = opened(data)
    (extent,) = file.element.body.iter(qn("wp:extent"))
    assert int(extent.get("cx")) <= 6 * 914_400
    assert int(extent.get("cy")) <= 8 * 914_400


def test_everything_stands_where_the_app_put_it(writer: DocumentWriter) -> None:
    box = DrawnBox(30, 20, 90, 40, 6, "ffffff", "aa0011", ("In",), "111111", 14, False)
    # It goes to the left and up.
    arrow = DrawnArrow(((80, 60), (80, 40), (10, 5)), "6b6e70", False)
    data = with_diagram(writer, LaidOutDiagram(200, 100, (box, arrow)))
    first, second = opened(data).element.body.findall(f".//{{{SHAPE}}}wsp")
    assert pixels(first) == [(30, 20), (90, 40)]
    assert [each.get("val") for each in first.iter(qn("a:srgbClr"))] == [
        "ffffff",
        "aa0011",
    ]
    assert pixels(second) == [(10, 5), (70, 55), (70, 55), (70, 35), (0, 0)]


def pixels(shape: Any) -> list[tuple[int, int]]:
    """Give the place, the size and the points of a shape, in the app's pixels."""
    pairs = [("off", "x", "y"), ("ext", "cx", "cy"), ("pt", "x", "y")]
    return [
        (round(int(each.get(across)) / 9525), round(int(each.get(down)) / 9525))
        for tag, across, down in pairs
        for each in shape.iter(qn(f"a:{tag}"))
    ]


def test_any_text_can_stand_in_a_diagram(writer: DocumentWriter) -> None:
    words = "a[b[0]]>1 & <b>"
    box = DrawnBox(0, 0, 90, 40, 6, None, None, (words,), "111111", 14, True)
    body = opened(with_diagram(writer, LaidOutDiagram(90, 40, (box,)))).element.body
    assert words in [each.text for each in body.iter(qn("w:t"))]


def test_a_program_that_is_not_word_gets_a_picture(writer: DocumentWriter) -> None:
    out = io.BytesIO()
    Image.new("RGB", (4, 2)).save(out, "PNG")
    data = with_diagram(writer, replace(DRAWN, picture=out.getvalue()))
    body = opened(data).element.body
    (choice,) = body.iter(f"{{{COMPATIBILITY}}}Choice")
    assert choice.get("Requires") == "wpg w16se"
    assert choice.findall(f".//{{{SHAPE}}}wsp")
    (fallback,) = body.iter(f"{{{COMPATIBILITY}}}Fallback")
    (blip,) = fallback.iter(qn("a:blip"))
    part = opened(data).part.related_parts[blip.get(qn("r:embed"))]
    assert part.blob == out.getvalue()
    sizes = {(each.get("cx"), each.get("cy")) for each in body.iter(qn("wp:extent"))}
    assert len(sizes) == 1
    # With no picture, any program that can read the shapes is given them.
    assert 'Requires="wpg"' in inside(with_diagram(writer, DRAWN), "word/document.xml")


def test_two_drawings_have_two_numbers(writer: DocumentWriter) -> None:
    body = inside(
        with_diagram(writer, DRAWN, f"{CHART}\n\n{DIAGRAM}"), "word/document.xml"
    )
    assert re.findall(r'<wp:docPr id="(\d+)"', body) == ["1", "2"]


def test_a_diagram_with_no_place_gives_no_file(writer: DocumentWriter) -> None:
    refused = asyncio.run(writer.write(document(DIAGRAM), {}))
    assert isinstance(refused, Failure)
    assert refused.kind == "invalid_input"


def test_a_diagram_that_can_not_be_drawn_is_written_as_text(
    writer: DocumentWriter,
) -> None:
    assert "no diagram" in inside(
        made(writer, "```diagram\nno diagram\n```"), "word/document.xml"
    )
