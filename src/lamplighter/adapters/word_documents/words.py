"""The words of a part as Word keeps them: runs with their marks, and links."""

# lxml, which python-docx builds on, comes without types.
# pyright: reportUnknownMemberType=false, reportPrivateUsage=false
# pyright: reportUnknownVariableType=false

import re
from collections.abc import Mapping, Sequence
from typing import cast
from xml.sax.saxutils import quoteattr

from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from lamplighter.ports import PART_BOOKMARK, JsonValue

LINK_STYLE = "Hyperlink"
CODE_STYLE = "Code words"
# XML has no way to write these, and one of them makes Word call the whole file
# damaged.
_NOT_IN_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
# Only what a browser or a mail program opens. The document keeps no other, and
# it is looked at once more where it is written into a file that others open.
_ADDRESS = re.compile(r"(?:https?://|mailto:)[^\s<>]+", re.IGNORECASE)


def clean(text: str) -> str:
    """Give the text without the signs a Word file can't hold."""
    return _NOT_IN_XML.sub("", text)


def quoted(text: str) -> str:
    """Give the text as the value of an attribute, in its quotes."""
    return quoteattr(clean(text))


def saved_runs(value: JsonValue) -> Sequence[Mapping[str, JsonValue]]:
    """Give the runs a part or a cell was saved with."""
    return cast("Sequence[Mapping[str, JsonValue]]", value)


def write_words(paragraph: Paragraph, runs: JsonValue) -> None:
    """Add the runs to the paragraph, each with its marks."""
    for saved in saved_runs(runs):
        run = paragraph.add_run(clean(str(saved["text"])))
        run.bold = True if saved.get("bold") else None
        run.italic = True if saved.get("italic") else None
        run.font.strike = True if saved.get("strike") else None
        if saved.get("code"):
            run.style = CODE_STYLE
        address = clean(str(saved.get("link", "")))
        if _ADDRESS.fullmatch(address):
            _link(paragraph, run, address)


def name_part(paragraph: Paragraph, part_id: str, number: int) -> None:
    """Put a bookmark round the words that says which part they are.

    Pages and Word keep it while the words are written anew or put elsewhere, so
    a file that comes back can be told part from part. No app shows it. `number`
    is another one for each bookmark of the file.
    """
    name = quoted(PART_BOOKMARK + part_id.removeprefix("p-"))
    start = parse_xml(
        f'<w:bookmarkStart {nsdecls("w")} w:id="{number}" w:name={name}/>'
    )
    end = parse_xml(f'<w:bookmarkEnd {nsdecls("w")} w:id="{number}"/>')
    paragraph._element.get_or_add_pPr().addnext(start)
    paragraph._element.append(end)


def _link(paragraph: Paragraph, run: Run, address: str) -> None:
    """Put the run inside a link that opens the address."""
    related = paragraph.part.relate_to(
        address, RELATIONSHIP_TYPE.HYPERLINK, is_external=True
    )
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), related)
    run.style = LINK_STYLE
    run._element.addprevious(link)
    link.append(run._element)


def tick_box(paragraph: Paragraph, done: bool) -> None:
    """Add a box that can be ticked in Word."""
    sign = "☒" if done else "☐"
    box = parse_xml(
        f"<w:sdt {nsdecls('w', 'w14')}><w:sdtPr><w14:checkbox>"
        f'<w14:checked w14:val="{int(done)}"/>'
        '<w14:checkedState w14:val="2612" w14:font="MS Gothic"/>'
        '<w14:uncheckedState w14:val="2610" w14:font="MS Gothic"/>'
        "</w14:checkbox></w:sdtPr><w:sdtContent><w:r><w:rPr>"
        '<w:rFonts w:ascii="MS Gothic" w:hAnsi="MS Gothic" w:eastAsia="MS Gothic"/>'
        f"</w:rPr><w:t>{sign}</w:t></w:r></w:sdtContent></w:sdt>"
    )
    paragraph._element.append(box)
    paragraph.add_run("\t")
