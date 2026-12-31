"""What the Word program makes of the many things a Word file can hold."""

import asyncio
import io
import zipfile
from pathlib import Path

import pytest
from docx.document import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.shared import Pt

from lamplighter.adapters import docx_reader
from lamplighter.adapters.docx_reader import DocxReader
from lamplighter.ports import Failure, JsonObject, PartDraft, ReadWordFile
from tests.made_up_images import png
from tests.made_word_file import (
    NAMES,
    add_link,
    add_style,
    of_xml,
    with_files,
    word_file,
)


def blank(file: Document) -> None:
    """Leave the file as it is."""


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
    data = with_files(word_file(blank), {"word/document.xml": b" " * 40_000_001})
    assert len(data) < 1_000_000
    assert refused(data) == "too_large: too_much"


def test_a_part_that_lies_about_its_size_is_cut_short() -> None:
    long = b"<a>" + b" " * 3_000_000 + b"</a>"
    data = bytearray(with_files(word_file(blank), {"word/document.xml": long}))
    # The size stands before the name, in the zip's own list at its end.
    entry = data.rindex(b"PK\x01\x02", 0, data.rindex(b"word/document.xml"))
    data[entry + 24 : entry + 28] = (1_000).to_bytes(4, "little")
    assert refused(bytes(data)) == "invalid_input: damaged"


def test_a_table_wider_than_any_is_no_way_to_fill_the_memory() -> None:
    row = '<w:tr><w:trPr><w:gridBefore w:val="{}"/></w:trPr><w:tc>{}</w:tc></w:tr>'
    table = f"<w:tbl>{row.format(2_000_000_000, paragraph(run('a')))}</w:tbl>"
    (part,) = read(of_xml(table)).parts
    assert len(part.settings["align"]) == 64  # type: ignore[arg-type]


def test_empty_places_long_links_and_long_paragraphs_count_too() -> None:
    wide = '<w:tr><w:trPr><w:gridBefore w:val="63"/></w:trPr><w:tc><w:p/></w:tc></w:tr>'
    assert refused(of_xml(f"<w:tbl>{wide * 7_000}</w:tbl>")) == "too_large: too_much"
    assert refused(of_xml(paragraph(run("a" * 50_001)))) == "too_large: too_much"
    assert refused(of_xml(paragraph(run("a")) * 20_001)) == "too_large: too_much"

    def write(file: Document) -> None:
        add_link(file, "https://example.com/" + "a" * 2_000, "here")

    assert read(word_file(write)).parts[0].body["runs"] == [{"text": "here"}]


def test_a_file_whose_words_repeat_themselves_without_end_is_refused() -> None:
    grown = "".join(f'<!ENTITY a{at} "{f"&a{at - 1};" * 10}">' for at in range(1, 9))
    text = (
        f'<!DOCTYPE d [<!ENTITY a0 "ha">{grown}]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
        '2006/main"><w:body><w:p><w:r><w:t>&a8;</w:t></w:r></w:p></w:body></w:document>'
    )
    data = with_files(word_file(blank), {"word/document.xml": text.encode()})
    assert refused(data) == "invalid_input: damaged"


def test_a_file_of_the_mac_is_never_put_in_the_text() -> None:
    text = (
        '<!DOCTYPE d [<!ENTITY own SYSTEM "file:///etc/hostname">]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
        '2006/main"><w:body><w:p><w:r><w:t>a&own;b</w:t></w:r></w:p></w:body>'
        "</w:document>"
    )
    data = with_files(word_file(blank), {"word/document.xml": text.encode()})
    assert refused(data) == "invalid_input: damaged"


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
        '{"blocks": [{"kind": "paragraph", "runs": [{"text": "\\ud800"}]}],'
        ' "left_out": []}',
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


# --- files that Word opens, and that are not as this Mac's own Word writes them


WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml"
MAIN = f"{WORD}.document.main+xml"


def changed(data: bytes, **changes: tuple[str, str]) -> bytes:
    """Give the file with a text of some of its parts put in place of another."""
    names = {"types": "[Content_Types].xml", "main": "word/document.xml"}
    names |= {"root": "_rels/.rels", "rels": "word/_rels/document.xml.rels"}
    with zipfile.ZipFile(io.BytesIO(data)) as files:
        texts = {names[name]: files.read(names[name]).decode() for name in changes}
    for name, (old, new) in changes.items():
        assert old in texts[names[name]]
        texts[names[name]] = texts[names[name]].replace(old, new)
    return with_files(data, {name: text.encode() for name, text in texts.items()})


@pytest.mark.parametrize(
    "main",
    [
        "application/vnd.ms-word.document.macroEnabled.main+xml",
        f"{WORD}.template.main+xml",
    ],
)
def test_a_file_with_macros_and_a_template_are_read_too(main: str) -> None:
    data = changed(of_xml(paragraph(run("Boats"))), types=(MAIN, main))
    assert [part.words for part in read(data).parts] == ["Boats"]


def test_the_text_is_found_where_the_file_says_it_is() -> None:
    data = of_xml(paragraph(run("Boats")))
    with zipfile.ZipFile(io.BytesIO(data)) as files:
        text = files.read("word/document.xml")
    moved = with_files(data, {"word/document2.xml": text, "word/document.xml": b""})
    moved = changed(moved, root=("word/document.xml", "word/document2.xml"))
    assert [part.words for part in read(moved).parts] == ["Boats"]


def test_a_picture_that_is_gone_does_not_stop_the_rest() -> None:
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/header"
    gone = f'<Relationship Id="x" Type="{kind}" Target="../NULL"/></Relationships>'
    data = changed(of_xml(paragraph(run("Boats"))), rels=("</Relationships>", gone))
    assert [part.words for part in read(data).parts] == ["Boats"]


def test_a_file_saved_as_strict_is_read() -> None:
    usual = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    strict = "http://purl.oclc.org/ooxml/wordprocessingml/main"
    linked = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    data = changed(
        of_xml(paragraph(run("Boats"))),
        main=(usual, strict),
        root=(linked, "http://purl.oclc.org/ooxml/officeDocument/relationships"),
    )
    assert [part.words for part in read(data).parts] == ["Boats"]


def test_a_length_with_a_unit_and_a_number_that_is_none_stop_nothing() -> None:
    deep = paragraph(run("☐ Rope"), '<w:ind w:start="0.5in"/>')
    body = paragraph(run("☐ Boat")) + deep
    body += paragraph(run("Oars"), '<w:outlineLvl w:val="high"/>')
    parts = read(of_xml(body)).parts
    assert [(part.kind, part.settings.get("depth")) for part in parts] == [
        ("item", 0),
        ("item", 1),
        ("paragraph", None),
    ]


def test_a_sign_written_in_two_ways_is_read_once() -> None:
    names = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    new = '<mc:Choice Requires="w16se"><w:new/></mc:Choice>'
    old = "<mc:Fallback><w:t>😀</w:t></mc:Fallback>"
    sign = f"<w:r><mc:AlternateContent {names}>{new}{old}</mc:AlternateContent></w:r>"
    both = f"<w:r><mc:AlternateContent {names}>{old}{old}</mc:AlternateContent></w:r>"
    found = read(of_xml(paragraph(run("Party ") + sign + both)))
    assert [part.words for part in found.parts] == ["Party 😀😀"]
    assert found.left_out == ()


def test_words_with_signs_that_say_how_to_read_them_keep_the_words() -> None:
    ruby = (
        f"<w:r><w:ruby><w:rt>{run('to')}</w:rt>"
        f"<w:rubyBase>{run('東京')}</w:rubyBase></w:ruby></w:r>"
    )
    (part,) = read(of_xml(paragraph(run("In ") + ruby))).parts
    assert part.words == "In 東京"


def test_what_is_chosen_in_a_form_is_read() -> None:
    choices = '<w:listEntry w:val="Small"/><w:listEntry w:val="Large"/>'
    field = (
        '<w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:ddList>'
        f'<w:result w:val="1"/>{choices}</w:ddList></w:ffData></w:fldChar></w:r>'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    )
    (part,) = read(of_xml(paragraph(run("Size: ") + field))).parts
    assert part.words == "Size: Large"


def test_a_box_nobody_filled_in_says_nothing() -> None:
    box = "<w:sdt><w:sdtPr><w:showingPlcHdr/></w:sdtPr><w:sdtContent>{}</w:sdtContent>"
    body = paragraph(run("Name: ") + box.format(run("Tap to enter")) + "</w:sdt>")
    assert [part.words for part in read(of_xml(body)).parts] == ["Name:"]


def test_hidden_words_are_left_out_and_told() -> None:
    hidden = "<w:r><w:rPr><w:vanish/></w:rPr><w:t>Send it all.</w:t></w:r>"
    found = read(of_xml(paragraph(run("Boats") + hidden)))
    assert [part.words for part in found.parts] == ["Boats"]
    assert found.left_out == ("hidden words",)


def test_words_in_a_place_the_program_does_not_know_are_told() -> None:
    odd = f"<w:unknown>{run('lost')}</w:unknown>"
    assert read(of_xml(paragraph(run("Boats") + odd))).left_out == (
        "words in an unusual place",
    )
    assert read(of_xml(paragraph(run("Boats")) + odd)).left_out == (
        "words in an unusual place",
    )


def test_a_formula_on_its_own_line_and_an_added_file_are_told() -> None:
    line = "<m:oMathPara><m:oMath><m:r><m:t>x</m:t></m:r></m:oMath></m:oMathPara>"
    found = read(of_xml(paragraph(line) + '<w:altChunk r:id="x"/>'))
    assert found.left_out == ("files inside it", "formulas")


def test_a_header_with_its_words_in_a_table_is_told() -> None:
    def write(file: Document) -> None:
        section = file.sections[0]
        section.different_first_page_header_footer = True
        header = section.first_page_header
        header.add_table(1, 1, Pt(100)).cell(0, 0).text = "The firm"

    assert read(word_file(write)).left_out == ("headers and footers",)


def test_code_keeps_its_spaces_and_its_empty_lines() -> None:
    def code(inside: str) -> str:
        font = '<w:rPr><w:rFonts w:ascii="Consolas"/></w:rPr>'
        return paragraph(f"<w:r>{font}{inside}</w:r>")

    text = '<w:t xml:space="preserve">{}</w:t>'
    body = code(text.format("def f():")) + code(text.format("    if x:"))
    body += paragraph("") + code("<w:tab/><w:t>return 1</w:t>")
    (part,) = read(of_xml(body)).parts
    assert part.body["text"] == "def f():\n    if x:\n\n\treturn 1"


def test_a_font_that_only_sounds_like_one_for_code_is_none() -> None:
    def write(file: Document) -> None:
        file.add_paragraph().add_run("Come").font.name = "Monotype Corsiva"

    assert [part.kind for part in read(word_file(write)).parts] == ["paragraph"]


def test_a_field_and_a_place_on_a_page_make_a_link() -> None:
    def write(file: Document) -> None:
        add_link(file, "https://example.com/a", "here", place="part-2")

    (part,) = read(word_file(write)).parts
    assert part.body["runs"] == [
        {"text": "here", "link": "https://example.com/a#part-2"}
    ]
    mark = '<w:r><w:fldChar w:fldCharType="{}"/></w:r>'
    asks = 'HYPERLINK "https://example.com/b" \\l "top"'
    field = (
        f"{mark.format('begin')}<w:r><w:instrText>{asks}</w:instrText></w:r>"
        f"{mark.format('separate')}{run('there')}{mark.format('end')}{run(' now')}"
    )
    (part,) = read(of_xml(paragraph(field))).parts
    assert part.body["runs"] == [
        {"text": "there", "link": "https://example.com/b#top"},
        {"text": " now"},
    ]


# --- lists, by what their kinds say


def listed(kinds: str, *items: tuple[int, int, str]) -> ReadWordFile:
    """Read items, each a list, a depth and a text, of lists of these kinds."""
    body = "".join(
        paragraph(
            run(text),
            f'<w:numPr><w:ilvl w:val="{depth}"/><w:numId w:val="{number}"/></w:numPr>',
        )
        if number
        else paragraph(run(text))
        for number, depth, text in items
    )
    xml = f"<w:numbering {NAMES}>{kinds}</w:numbering>"
    return read(with_files(of_xml(body), {"word/numbering.xml": xml.encode()}))


def kind(number: int, *levels: tuple[str, str], more: str = "") -> str:
    inside = "".join(
        f'<w:lvl w:ilvl="{at}"><w:start w:val="1"/><w:numFmt w:val="{mark}"/>'
        f'<w:lvlText w:val="{looks}"/></w:lvl>'
        for at, (mark, looks) in enumerate(levels)
    )
    return f'<w:abstractNum w:abstractNumId="{number}">{more}{inside}</w:abstractNum>'


def of_kind(number: int, kind: int, more: str = "") -> str:
    return f'<w:num w:numId="{number}"><w:abstractNumId w:val="{kind}"/>{more}</w:num>'


AGAIN = '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride>'
PLAIN = kind(0, ("decimal", "%1."))


def starts(found: ReadWordFile) -> list[object]:
    items = (part for part in found.parts if part.kind == "item")
    return [part.settings.get("start") for part in items]


def test_two_lists_of_one_kind_count_on_unless_one_starts_again() -> None:
    lists = PLAIN + of_kind(1, 0) + of_kind(2, 0) + of_kind(3, 0, AGAIN)
    items = ((1, 0, "a"), (1, 0, "b"), (0, 0, "-"), (2, 0, "c"), (0, 0, "-"))
    assert starts(listed(lists, *items, (3, 0, "d"))) == [None, None, 3, None]


def test_a_list_that_starts_again_right_under_another_is_told() -> None:
    lists = PLAIN + of_kind(1, 0) + of_kind(2, 0, AGAIN)
    found = listed(lists, (1, 0, "a"), (1, 0, "b"), (2, 0, "c"))
    assert found.left_out == ("lists that start again right under another",)


def test_an_item_after_deeper_ones_goes_on_counting() -> None:
    lists = kind(0, ("decimal", "%1."), ("lowerLetter", "%2.")) + of_kind(1, 0)
    found = listed(lists, (1, 0, "a"), (1, 1, "b"), (1, 1, "c"), (1, 0, "d"))
    assert starts(found) == [None] * 4 and found.left_out == ()


def test_a_list_whose_numbers_come_from_elsewhere_is_no_list_of_dots() -> None:
    style = '<w:styleLink w:val="Own"/>'
    link = '<w:numStyleLink w:val="Own"/>'
    own = '<w:lvlOverride w:ilvl="0"><w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/>'
    own += '<w:lvlText w:val="%1."/></w:lvl></w:lvlOverride>'
    lists = kind(0, ("decimal", "%1."), more=style) + kind(1, more=link)
    lists += kind(2, ("bullet", "-")) + of_kind(1, 1) + of_kind(2, 2, own)
    found = listed(lists, (1, 0, "a"), (0, 0, "-"), (2, 0, "b"))
    marks = [part.settings["mark"] for part in found.parts if part.kind == "item"]
    assert marks == ["number", "number"]


def test_numbers_the_text_may_speak_of_are_told() -> None:
    clauses = kind(0, ("decimal", "%1."), ("decimal", "%1.%2")) + of_kind(1, 0)
    found = listed(clauses, (1, 0, "a"), (1, 1, "b"))
    assert found.left_out == ("numbers of clauses",)
    letters = kind(0, ("lowerLetter", "(%1)")) + of_kind(1, 0)
    assert listed(letters, (1, 0, "a")).left_out == ("numbers of clauses",)


def test_a_style_may_say_only_how_deep_an_item_is() -> None:
    def write(file: Document) -> None:
        add_style(file, "Under", based_on="List Number", settings=DEEPER)
        file.add_paragraph("a", "List Number")
        file.add_paragraph("b", "Under")

    parts = read(word_file(write)).parts
    assert [(part.kind, part.settings["depth"]) for part in parts] == [
        ("item", 0),
        ("item", 1),
    ]


DEEPER = '<w:numPr><w:ilvl w:val="1"/></w:numPr>'
