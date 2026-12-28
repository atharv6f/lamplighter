"""Made-up Word files for the tests, and the odd pieces of XML real ones hold."""

# python-docx knows no types for the XML it stands on.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportPrivateUsage=false

import io
import zipfile
from collections.abc import Callable, Mapping
from typing import cast

import docx
from docx.document import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.styles.style import ParagraphStyle

NAMES = nsdecls("w", "r", "wp", "a", "pic", "c", "m")


def word_file(write: Callable[[Document], object]) -> bytes:
    """Give the bytes of a file that `write` filled."""
    file = docx.Document()
    write(file)
    out = io.BytesIO()
    file.save(out)
    return out.getvalue()


def of_xml(body: str) -> bytes:
    """Give the bytes of a file whose body is this XML."""

    def write(file: Document) -> None:
        inside = parse_xml(f"<w:body {NAMES}>{body}</w:body>")
        for at, element in enumerate(inside):
            file.element.body.insert(at, element)

    return word_file(write)


def add_link(file: Document, address: str, words: str, place: str = "") -> None:
    """Add a paragraph that is one link."""
    related = file.part.relate_to(address, RELATIONSHIP_TYPE.HYPERLINK, True)
    link = parse_xml(
        f'<w:hyperlink {NAMES} r:id="{related}" w:anchor="{place}">'
        f"<w:r><w:t>{words}</w:t></w:r></w:hyperlink>"
    )
    file.add_paragraph()._p.append(link)


def add_style(file: Document, name: str, based_on: str, settings: str = "") -> None:
    """Add a style for paragraphs that is based on another."""
    own = cast("ParagraphStyle", file.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH))
    own.base_style = file.styles[based_on]
    own.element.append(parse_xml(f"<w:pPr {NAMES}>{settings}</w:pPr>"))


def with_files(data: bytes, files: Mapping[str, bytes]) -> bytes:
    """Give a Word file with these files inside it changed or added."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(out, "w") as new:
        for name in old.namelist():
            if name not in files:
                new.writestr(name, old.read(name))
        for name, inside in files.items():
            new.writestr(name, inside, zipfile.ZIP_DEFLATED)
    return out.getvalue()
