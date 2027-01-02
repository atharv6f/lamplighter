"""Makes the Word file of a document, part by part."""

# lxml, which python-docx builds on, comes without types.
# pyright: reportUnknownMemberType=false, reportPrivateUsage=false

import asyncio
import io
import zipfile
from collections.abc import Mapping

import docx
from docx.document import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Emu, Pt
from docx.text.paragraph import Paragraph

from lamplighter.adapters.word_documents import styles
from lamplighter.adapters.word_documents.charts import add_chart
from lamplighter.adapters.word_documents.diagrams import add_diagram
from lamplighter.adapters.word_documents.lists import WordLists
from lamplighter.adapters.word_documents.tables import add_table
from lamplighter.adapters.word_documents.words import (
    clean,
    name_part,
    tick_box,
    write_words,
)
from lamplighter.core.artifact_tabs import held_as
from lamplighter.ports import (
    ArtifactAt,
    ArtifactPart,
    Failure,
    JsonValue,
    LaidOutDiagram,
    Look,
    needs_places,
)

# The files inside a Word file each carry a time, and this is the first one
# that can be written.
_NO_TIME = (1980, 1, 1, 0, 0, 0)


class WordDocuments:
    """Makes each file in memory. Satisfies DocumentWriter."""

    async def write(
        self, at: ArtifactAt, diagrams: Mapping[str, LaidOutDiagram]
    ) -> bytes | Failure:
        """Make the file on a thread, since a long one takes seconds."""
        missing = [
            part.part_id
            for _, document in held_as(at, "document")
            for part in document.parts
            if needs_places(part) and part.part_id not in diagrams
        ]
        if missing:
            return Failure(
                kind="invalid_input",
                effect="none",
                message=f"The diagram {missing[0]} has no place for its boxes.",
                source="document_writer",
            )
        return await asyncio.to_thread(_written, at, diagrams)


def _written(at: ArtifactAt, diagrams: Mapping[str, LaidOutDiagram]) -> bytes:
    file = docx.Document()
    _unname(file)
    styles.set_styles(file, at.look)
    body = _Body(file, at.look, diagrams)
    for name, document in held_as(at, "document"):
        body.write(document.parts, name)
    out = io.BytesIO()
    file.save(out)
    return _with_no_times(out.getvalue())


def _unname(file: Document) -> None:
    # The title and the time of the last change are those of the artifact now,
    # and not of this version, so neither is written.
    about = file.core_properties
    # The empty file that every new one starts from names its own maker here.
    about.author = about.comments = about.last_modified_by = ""
    for each in about._element.xpath("dcterms:created|dcterms:modified"):
        about._element.remove(each)


def _with_no_times(data: bytes) -> bytes:
    """Give the file without the time it was made, so it is the same each time."""
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as old,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new,
    ):
        for name in old.namelist():
            new.writestr(
                zipfile.ZipInfo(name, _NO_TIME), old.read(name), zipfile.ZIP_DEFLATED
            )
    return out.getvalue()


class _Body:
    """Writes the parts of documents into one file, in their order."""

    def __init__(
        self,
        file: Document,
        look: Look,
        diagrams: Mapping[str, LaidOutDiagram],
    ) -> None:
        self._file = file
        self._look = look
        self._lists = WordLists(file)
        self._diagrams = diagrams
        self._drawings = 0
        self._named = 0
        self._tabs = 0
        self._room = Pt(styles.room(look))
        section = file.sections[0]
        sides = (section.left_margin or 0) + (section.right_margin or 0)
        self._wide = Emu((section.page_width or 0) - sides)

    def write(self, parts: tuple[ArtifactPart, ...], tab: str) -> None:
        """Write one document. One in a tab starts on a page under the tab's name."""
        if tab:
            self._lists.end(self._room)
            name = self._file.add_paragraph(clean(tab), styles.TAB)
            name.paragraph_format.page_break_before = self._tabs > 0
            self._tabs += 1
        title = _title(parts)
        for part in parts:
            if part.kind != "item":
                self._lists.end(self._room)
            if part is title:
                self._words(part, styles.TITLE)
            else:
                self._write_part(part)

    def _write_part(self, part: ArtifactPart) -> None:
        match part.kind:
            case "item":
                self._write_item(part)
            case "heading":
                self._words(part, f"Heading {_count(part.settings['level'])}")
            case "note":
                self._words(part, styles.NOTE)
            case "quote":
                self._words(part, styles.QUOTE)
            case "code":
                self._write_code(part, str(part.body["text"]))
            case "rule":
                self._write_rule(part)
            case "table":
                table = add_table(self._file, part, self._look, self._wide)
                self._name(table.rows[0].cells[0].paragraphs[0], part)
                self._add_space()
            case "chart" | "diagram":
                self._write_drawing(part)
            case _:
                self._words(part, "Normal")

    def _words(self, part: ArtifactPart, style: str) -> None:
        paragraph = self._file.add_paragraph(style=style)
        write_words(paragraph, part.body["runs"])
        self._name(paragraph, part)

    def _name(self, paragraph: Paragraph, part: ArtifactPart) -> None:
        name_part(paragraph, part.part_id, self._named)
        self._named += 1

    def _write_item(self, part: ArtifactPart) -> None:
        paragraph = self._file.add_paragraph(style=styles.ITEM)
        mark = str(part.settings["mark"])
        depth = _count(part.settings.get("depth", 0))
        start = part.settings.get("start")
        first = None if start is None else _count(start)
        self._lists.place(paragraph, mark, depth, first)
        if mark == "box":
            tick_box(paragraph, part.body.get("done") is True)
        write_words(paragraph, part.body["runs"])
        self._name(paragraph, part)

    def _write_code(self, part: ArtifactPart, text: str) -> None:
        self._name(self._file.add_paragraph(clean(text), style=styles.CODE), part)

    def _write_rule(self, part: ArtifactPart) -> None:
        paragraph = self._file.add_paragraph()
        color = styles.line_color(self._look)[1:]
        paragraph._element.get_or_add_pPr().insert_element_before(
            parse_xml(
                f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="6" '
                f'w:space="1" w:color="{color}"/></w:pBdr>'
            ),
            "w:spacing",
        )
        self._name(paragraph, part)

    def _write_drawing(self, part: ArtifactPart) -> None:
        if "broken" in part.body:
            self._write_code(part, str(part.body["broken"]))
            return
        if part.body.get("title"):
            title = clean(str(part.body["title"]))
            self._name(self._file.add_paragraph(title, styles.CAPTION), part)
        self._drawings += 1
        number, wide = self._drawings, self._wide
        paragraph = self._file.add_paragraph()
        if part.kind == "chart":
            add_chart(paragraph, part.body, self._look, number, wide)
        else:
            drawn = self._diagrams[part.part_id]
            add_diagram(paragraph, drawn, self._look.text_font, number, wide)

    def _add_space(self) -> None:
        """Keep the next part away from a table, which has no space of its own."""
        space = self._file.add_paragraph()
        space.paragraph_format.space_after = 0
        space.paragraph_format.line_spacing = self._room


def _title(parts: tuple[ArtifactPart, ...]) -> ArtifactPart | None:
    """Give the first heading, when it is the only one of the highest level."""
    headings = [part for part in parts if part.kind == "heading"]
    tops = [part for part in headings if part.settings["level"] == 1]
    return tops[0] if len(tops) == 1 and headings[0] is tops[0] else None


def _count(value: JsonValue) -> int:
    return value if isinstance(value, int) else 1
