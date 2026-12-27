"""What the Word program makes of the many things a Word file can hold."""

import asyncio
import io
from pathlib import Path

import pytest
from docx.document import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.shared import Pt

from lamplighter.adapters import docx_reader
from lamplighter.adapters.docx_reader import DocxReader
from lamplighter.ports import Failure, JsonObject, PartDraft, ReadWordFile
from tests.made_up_images import png
from tests.made_word_file import add_link, add_style, of_xml, with_files, word_file


def read(data: bytes) -> ReadWordFile:
    found = asyncio.run(DocxReader(()).read(data))
    assert isinstance(found, ReadWordFile), found
    return found


def refused(data: bytes) -> str:
    found = asyncio.run(DocxReader(()).read(data))
    assert isinstance(found, Failure)
    return f"{found.kind}: {(found.detail or {})['problem']}"


def said(parts: tuple[PartDraft, ...]) -> list[tuple[str, str, JsonObject]]:
    return [(part.kind, part.words, part.settings) for part in parts]


def paragraph(inside: str, settings: str = "") -> str:
    return f"<w:p><w:pPr>{settings}</w:pPr>{inside}</w:p>"


def run(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def test_a_title_and_each_level_of_heading_are_headings() -> None:
    def write(file: Document) -> None:
        file.add_heading("Trip", 0)
        file.add_heading("Day one", 1)
        file.add_heading("Morning", 2)
        file.add_heading("Very deep", 9)

    assert said(read(word_file(write)).parts) == [
        ("heading", "Trip", {"level": 1}),
        ("heading", "Day one", {"level": 1}),
        ("heading", "Morning", {"level": 2}),
        ("heading", "Very deep", {"level": 6}),
    ]


def test_a_style_of_your_own_is_what_it_is_based_on() -> None:
    def write(file: Document) -> None:
        add_style(file, "Chapter", based_on="Heading 2")
        file.add_paragraph("Boats", "Chapter")

    assert said(read(word_file(write)).parts) == [("heading", "Boats", {"level": 2})]


def test_the_marks_on_words_come_along() -> None:
    def write(file: Document) -> None:
        line = file.add_paragraph("Take ")
        line.add_run("two").bold = True
        line.add_run(" of ")
        line.add_run("them").italic = True
        line.add_run("now").font.strike = True
        line.add_run(" x=1").font.name = "Courier New"

    (part,) = read(word_file(write)).parts
    assert part.body["runs"] == [
        {"text": "Take "},
        {"text": "two", "bold": True},
        {"text": " of "},
        {"text": "them", "italic": True},
        {"text": "now", "strike": True},
        {"text": " x=1", "code": True},
    ]


def test_words_cut_in_pieces_with_the_same_marks_are_one() -> None:
    (part,) = read(of_xml(paragraph(run("Bo") + run("at") + run("s")))).parts
    assert part.body["runs"] == [{"text": "Boats"}]


def test_a_suggested_change_counts_as_made() -> None:
    body = paragraph(
        run("Ten ")
        + f'<w:ins w:id="1" w:author="A">{run("new")}</w:ins>'
        + '<w:del w:id="2" w:author="A"><w:r><w:delText>old</w:delText></w:r></w:del>'
        + run(" boats")
    )
    found = read(of_xml(body))
    assert [part.words for part in found.parts] == ["Ten new boats"]
    assert found.left_out == ("deleted words",)


def test_only_a_link_to_the_web_or_a_mail_address_leads_somewhere() -> None:
    def write(file: Document) -> None:
        add_link(file, "https://example.com/a", "here")
        add_link(file, "file:///etc/passwd", "here")

    first, second = read(word_file(write)).parts
    assert first.body["runs"] == [{"text": "here", "link": "https://example.com/a"}]
    assert second.body["runs"] == [{"text": "here"}]


def test_lists_keep_their_signs_their_depth_and_their_numbers() -> None:
    def write(file: Document) -> None:
        file.add_paragraph("Rope", "List Bullet")
        file.add_paragraph("Go", "List Number")
        file.add_paragraph("Stop", "List Number")
        file.add_paragraph("Meanwhile")
        file.add_paragraph("Turn", "List Number")

    assert said(read(word_file(write)).parts) == [
        ("item", "Rope", {"mark": "bullet", "depth": 0}),
        ("item", "Go", {"mark": "number", "depth": 0}),
        ("item", "Stop", {"mark": "number", "depth": 0}),
        ("paragraph", "Meanwhile", {}),
        ("item", "Turn", {"mark": "number", "depth": 0, "start": 3}),
    ]


def test_an_item_is_at_most_one_level_under_the_one_before() -> None:
    def item(text: str, depth: int) -> str:
        listed = f'<w:ilvl w:val="{depth}"/><w:numId w:val="1"/>'
        return paragraph(run(text), f"<w:numPr>{listed}</w:numPr>")

    found = read(of_xml(item("a", 2) + item("b", 0) + item("c", 7)))
    assert [part.settings["depth"] for part in found.parts] == [0, 0, 1]


def test_a_line_that_starts_with_a_box_is_an_item_to_tick() -> None:
    body = paragraph(run("☐ Rope")) + paragraph(run("☒ ") + run("Oars"))
    parts = read(of_xml(body)).parts
    assert [(part.words, part.body["done"]) for part in parts] == [
        ("Rope", False),
        ("Oars", True),
    ]


def test_a_table_keeps_its_places_where_some_are_joined() -> None:
    def write(file: Document) -> None:
        table = file.add_table(3, 3)
        for row, words in enumerate((("Day", "Mine", "Yours"), "abc", "def")):
            for column, word in enumerate(words):
                table.cell(row, column).text = word
        table.cell(1, 0).merge(table.cell(1, 1)).text = "both"
        table.cell(1, 2).merge(table.cell(2, 2)).text = "down"
        table.cell(0, 1).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT

    (part,) = read(word_file(write)).parts
    assert part.settings == {"align": ["", "right", ""]}
    assert part.body == {
        "columns": [[{"text": "Day"}], [{"text": "Mine"}], [{"text": "Yours"}]],
        "rows": [
            [[{"text": "both"}], [], [{"text": "down"}]],
            [[{"text": "d"}], [{"text": "e"}], []],
        ],
    }


def test_a_table_of_one_place_is_a_note() -> None:
    def write(file: Document) -> None:
        file.add_table(1, 1).cell(0, 0).text = "Mind the step"

    assert said(read(word_file(write)).parts) == [("note", "Mind the step", {})]


def test_lines_of_code_beside_each_other_are_one_block() -> None:
    def write(file: Document) -> None:
        for line in ("a = 1", "b = 2"):
            file.add_paragraph().add_run(line).font.name = "Menlo"

    (part,) = read(word_file(write)).parts
    assert part.body == {"text": "a = 1\nb = 2", "language": ""}


def test_what_is_no_text_is_named_and_not_passed_over() -> None:
    def write(file: Document) -> None:
        file.add_paragraph("Boats")
        file.add_picture(io.BytesIO(png(4, 4)))
        file.sections[0].header.paragraphs[0].text = "Page of mine"
        file.add_table(1, 2).cell(0, 0).add_table(1, 1).cell(0, 0).text = "deep"

    found = read(word_file(write))
    assert found.left_out == ("headers and footers", "pictures", "tables in tables")


@pytest.mark.parametrize(
    "inside, name",
    [
        ('<w:r><w:footnoteReference w:id="2"/></w:r>', "footnotes"),
        ('<w:r><w:commentReference w:id="2"/></w:r>', "comments"),
        ("<m:oMath><m:r><m:t>x</m:t></m:r></m:oMath>", "formulas"),
        ('<w:r><w:sym w:font="Wingdings" w:char="F0FC"/></w:r>', "symbols"),
        ("<w:r><w:object/></w:r>", "files inside it"),
        ('<w:r><w:drawing><c:chart r:id="x"/></w:drawing></w:r>', "charts"),
        (
            "<w:r><w:pict><w:txbxContent><w:p/></w:txbxContent></w:pict></w:r>",
            "text boxes",
        ),
    ],
)
def test_each_thing_in_a_line_that_is_no_text_is_named(inside: str, name: str) -> None:
    found = read(of_xml(paragraph(run("Boats") + inside)))
    assert [part.words for part in found.parts] == ["Boats"]
    assert found.left_out == (name,)


def test_a_box_to_fill_in_gives_its_words() -> None:
    inside = f"<w:sdt><w:sdtContent>{run('Boats')}</w:sdtContent></w:sdt>"
    whole = f"<w:sdt><w:sdtContent>{paragraph(run('Oars'))}</w:sdtContent></w:sdt>"
    found = read(of_xml(paragraph(inside) + whole))
    assert [part.words for part in found.parts] == ["Boats", "Oars"]


def test_a_new_page_is_no_new_line_and_a_line_is() -> None:
    def write(file: Document) -> None:
        line = file.add_paragraph("One")
        line.add_run().add_break(WD_BREAK.LINE)
        line.add_run("two")
        line.add_run().add_break(WD_BREAK.PAGE)
        line.paragraph_format.space_after = Pt(3)

    assert [part.words for part in read(word_file(write)).parts] == ["One\ntwo"]


def test_an_old_or_a_locked_file_is_told_apart() -> None:
    start = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    assert refused(start + b"\0" * 600) == "invalid_input: old"
    name = "EncryptedPackage".encode("utf-16-le")
    assert refused(start + name) == "denied: locked"


def test_a_file_that_unpacks_to_too_much_is_refused() -> None:
    data = with_files(word_file(lambda _: None), {"word/a.xml": b" " * 200_000_001})
    assert len(data) < 2_000_000
    assert refused(data) == "too_large: too_much"


def test_a_file_whose_words_repeat_themselves_without_end_is_refused() -> None:
    grown = "".join(f'<!ENTITY a{at} "{f"&a{at - 1};" * 10}">' for at in range(1, 9))
    text = (
        f'<!DOCTYPE d [<!ENTITY a0 "ha">{grown}]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
        '2006/main"><w:body><w:p><w:r><w:t>&a8;</w:t></w:r></w:p></w:body></w:document>'
    )
    data = with_files(word_file(lambda _: None), {"word/document.xml": text.encode()})
    found = asyncio.run(DocxReader(()).read(data))
    words = "" if isinstance(found, Failure) else "".join(p.words for p in found.parts)
    assert "ha" not in words


def test_a_file_of_the_mac_is_never_put_in_the_text() -> None:
    text = (
        '<!DOCTYPE d [<!ENTITY own SYSTEM "file:///etc/hostname">]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
        '2006/main"><w:body><w:p><w:r><w:t>a&own;b</w:t></w:r></w:p></w:body>'
        "</w:document>"
    )
    data = with_files(word_file(lambda _: None), {"word/document.xml": text.encode()})
    found = asyncio.run(DocxReader(()).read(data))
    words = "" if isinstance(found, Failure) else "".join(p.words for p in found.parts)
    assert words in ("", "a", "ab")


def test_a_program_that_does_not_start_is_no_fault_of_the_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program = docx_reader.CHILD.parent / "no_such_program.py"
    monkeypatch.setattr("lamplighter.adapters.docx_reader.reader.CHILD", program)
    found = asyncio.run(DocxReader(()).read(b"PK"))
    assert isinstance(found, Failure) and found.kind == "unavailable"


@pytest.mark.parametrize(
    "told",
    [
        "no JSON",
        '{"blocks": [], "left_out": ["your keys"]}',
        '{"blocks": [{"kind": "script", "runs": []}], "left_out": []}',
        '{"blocks": [{"kind": "item", "mark": "x", "depth": 0}], "left_out": []}',
        '{"blocks": [{"kind": "table", "columns": [[], []], "rows": [[[]]],'
        ' "align": ["", ""]}], "left_out": []}',
        '{"blocks": [{"kind": "paragraph", "runs":'
        ' [{"text": "a", "link": "javascript:a()"}]}], "left_out": []}',
    ],
)
def test_what_the_program_says_is_not_taken_on_trust(
    told: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    program = tmp_path / "taken_over.py"
    program.write_text(f"print({told!r})")
    monkeypatch.setattr("lamplighter.adapters.docx_reader.reader.CHILD", program)
    found = asyncio.run(DocxReader(()).read(b"PK"))
    assert isinstance(found, Failure) and found.kind == "unavailable"
