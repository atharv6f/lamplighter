"""The program that opens a Word file from outside, and gives what it says.

It is run by its path, never imported by the harness, so a file made to break
the reader, or to fill the memory, breaks this short-lived program and not the
service. The file comes on standard input. The output is JSON: the blocks of
the document in order, or the `problem` that means there is nothing. It imports
nothing of the harness, to start quickly.
"""

# lxml, which python-docx builds on, comes without types.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false, reportMissingTypeStubs=false
# pyright: reportUnknownParameterType=false, reportPrivateUsage=false

import io
import json
import re
import signal
import sys
import zipfile
from collections.abc import Iterator
from typing import Any, NoReturn

import docx
from docx.document import Document
from docx.oxml.ns import qn

# How a file starts that is no zip: an old `.doc`, or a new one with a password.
_OLD_OR_LOCKED = b"\xd0\xcf\x11\xe0"
# In such a file the name of the part that holds the locked document.
_LOCKED = "EncryptedPackage".encode("utf-16-le")
_ADDRESS = re.compile(r"(?:https?://|mailto:)[^\s<>]+", re.IGNORECASE)
_HEADING_NAME = re.compile(r"heading (\d)")
_TICKED = re.compile(r"[☐☑☒]\s*")
_CODE_FONT = re.compile(r"mono|courier|consolas|menlo|\bcode\b", re.IGNORECASE)
_CODE_STYLES = ("code", "source code", "html preformatted", "macro text")
_CHART = "{http://schemas.openxmlformats.org/drawingml/2006/chart}chart"
_TEXT_BOX = qn("w:txbxContent")
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_FORMULA = "{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath"
_LISTED = "bullet"
# The pieces of a run that stand for one sign.
_SIGNS = {qn("w:tab"): " ", qn("w:noBreakHyphen"): "-", qn("w:cr"): "\n"}
# What of a paragraph is told of and not taken: the tag of each, and its name.
_LEFT = {
    qn("w:footnoteReference"): "footnotes",
    qn("w:endnoteReference"): "footnotes",
    qn("w:commentReference"): "comments",
    qn("w:sym"): "symbols",
    qn("w:object"): "files inside it",
    qn("w:del"): "deleted words",
    qn("w:moveFrom"): "deleted words",
    _FORMULA: "formulas",
}
_INSIDE = tuple(
    map(
        qn,
        (
            "w:ins",
            "w:moveTo",
            "w:smartTag",
            "w:fldSimple",
            "w:sdt",
            "w:sdtContent",
            "w:customXml",
            "w:dir",
            "w:bdo",
        ),
    )
)

type Json = dict[str, Any]


def refuse(problem: str) -> NoReturn:
    """Say why there is nothing, and end."""
    print(json.dumps({"problem": problem}))
    sys.exit()


def opened(data: bytes, most_unpacked: int) -> Document:
    """Open the file, once it may be opened at its size."""
    if data.startswith(_OLD_OR_LOCKED):
        refuse("locked" if _LOCKED in data else "old")
    try:
        parts = zipfile.ZipFile(io.BytesIO(data))
        # Python's own reader stops at the size a part says it has, so a part
        # that lies about it is cut there and doesn't fill the memory.
        if sum(part.file_size for part in parts.infolist()) > most_unpacked:
            refuse("too_much")
        if "word/document.xml" not in parts.namelist():
            refuse("no_document")
        return docx.Document(io.BytesIO(data))
    except Exception:
        # python-docx says a file is broken in many ways, and none of them
        # helps the one who added it.
        refuse("damaged")


def val(element: Any, name: str) -> str | None:
    """Give what a small setting under an element is set to."""
    found = None if element is None else element.find(qn(name))
    return None if found is None else found.get(qn("w:val"))


class Reader:
    """Goes through one document once, and gives its blocks."""

    def __init__(self, document: Document, most_chars: int) -> None:
        """Note the styles and the lists, which the paragraphs only name."""
        self.left: dict[str, None] = {}
        self._room = most_chars
        self._links = document.part.rels
        self._styles: dict[str | None, Any] = {
            style.get(qn("w:styleId")): style
            for style in document.styles.element.iter(qn("w:style"))
        }
        self._usual = next(
            (
                name
                for name, style in self._styles.items()
                if style.get(qn("w:default")) and style.get(qn("w:type")) == "paragraph"
            ),
            None,
        )
        self._lists = self._levels(document)
        self._counts: dict[tuple[str, int], int] = {}
        self._last_list: tuple[str, int] | None = None
        body = document.element.body
        self._elements = list(self._flat(body))
        for section in document.sections:
            for edge in (section.header, section.footer):
                if any(each.text.strip() for each in edge.paragraphs):
                    self.left["headers and footers"] = None

    def _levels(self, document: Document) -> dict[tuple[str, int], tuple[str, int]]:
        """Give the mark and the first number of each level of each list."""
        try:
            numbering = document.part.numbering_part.element
        except (KeyError, NotImplementedError):
            return {}
        kinds: dict[str | None, dict[int, tuple[str, int]]] = {}
        for kind in numbering.iter(qn("w:abstractNum")):
            kinds[kind.get(qn("w:abstractNumId"))] = {
                int(level.get(qn("w:ilvl"), 0)): (
                    val(level, "w:numFmt") or "decimal",
                    int(val(level, "w:start") or 1),
                )
                for level in kind.iter(qn("w:lvl"))
            }
        levels: dict[tuple[str, int], tuple[str, int]] = {}
        for each in numbering.iter(qn("w:num")):
            number = each.get(qn("w:numId"))
            for at, (mark, start) in kinds.get(
                val(each, "w:abstractNumId"), {}
            ).items():
                levels[number, at] = (mark, start)
            for change in each.iter(qn("w:lvlOverride")):
                at, start = (
                    int(change.get(qn("w:ilvl"), 0)),
                    val(change, "w:startOverride"),
                )
                if start is not None and (number, at) in levels:
                    levels[number, at] = (levels[number, at][0], int(start))
        return levels

    def _flat(self, body: Any) -> Iterator[Any]:
        """Give the paragraphs and tables, also those in a box to fill in."""
        for element in body:
            if element.tag in (qn("w:p"), qn("w:tbl")):
                yield element
            elif element.tag in _INSIDE:
                yield from self._flat(element)

    def blocks(self) -> list[Json]:
        """Give every block."""
        found: list[Json] = []
        for element in self._elements:
            if element.tag == qn("w:tbl"):
                self._last_list = None
                block = self._table(element)
            else:
                block = self._paragraph(element)
            if block is None:
                continue
            last = found[-1] if found else None
            if block["kind"] == "code" and last and last["kind"] == "code":
                last["text"] += "\n" + block["text"]
            else:
                found.append(block)
        return found

    def _style_chain(self, name: str | None) -> Iterator[Any]:
        """Give a style and those it is based on."""
        seen: set[str | None] = set()
        while name in self._styles and name not in seen:
            seen.add(name)
            yield self._styles[name]
            name = val(self._styles[name], "w:basedOn")

    def _set(self, paragraph: Any, name: str) -> Any:
        """Give a setting of a paragraph, its own or that of its style."""
        own = paragraph.find(qn("w:pPr"))
        style = val(own, "w:pStyle") or self._usual
        for each in (own, *(s.find(qn("w:pPr")) for s in self._style_chain(style))):
            found = None if each is None else each.find(qn(name))
            if found is not None:
                return found
        return None

    def _style_names(self, paragraph: Any) -> list[str]:
        style = val(paragraph.find(qn("w:pPr")), "w:pStyle")
        return [
            (val(each, "w:name") or "").lower() for each in self._style_chain(style)
        ]

    def _paragraph(self, paragraph: Any) -> Json | None:
        names = self._style_names(paragraph)
        if any(name.startswith("toc ") for name in names):
            self.left["tables of contents"] = None
            return None
        runs = self._runs(paragraph)
        if not runs:
            return self._empty(paragraph)
        level = self._heading_level(paragraph, names)
        number = self._set(paragraph, "w:numPr")
        numbered = number is not None and val(number, "w:numId") not in (None, "0")
        if level is not None:
            if numbered:
                self.left["numbers of headings"] = None
            return {"kind": "heading", "level": level, "runs": runs}
        if numbered:
            return self._item(number, runs)
        ticked = _TICKED.match(runs[0]["text"])
        if ticked:
            return self._ticked(paragraph, runs, ticked)
        self._last_list = None
        return self._plain(runs, names)

    def _plain(self, runs: list[Json], names: list[str]) -> Json:
        """Give a paragraph that is in no list, by the name of its style."""
        if any(name in _CODE_STYLES for name in names) or all(map(is_code, runs)):
            return {"kind": "code", "text": "".join(run["text"] for run in runs)}
        for name in names:
            if "quote" in name:
                return {"kind": "quote", "runs": runs}
            if name == "note":
                return {"kind": "note", "runs": runs}
        return {"kind": "paragraph", "runs": runs}

    def _empty(self, paragraph: Any) -> Json | None:
        """Give a line across the page, or nothing for an empty paragraph."""
        own = paragraph.find(qn("w:pPr"))
        borders = None if own is None else own.find(qn("w:pBdr"))
        if borders is None or borders.find(qn("w:bottom")) is None:
            return None
        self._last_list = None
        return {"kind": "rule"}

    def _heading_level(self, paragraph: Any, names: list[str]) -> int | None:
        if "title" in names:
            return 1
        for name in names:
            named = _HEADING_NAME.fullmatch(name)
            if named:
                return int(named[1])
        outline = self._set(paragraph, "w:outlineLvl")
        level = 9 if outline is None else int(outline.get(qn("w:val"), 9))
        # Word's own number for a paragraph that is no heading is 9.
        return level + 1 if level < 9 else None

    def _item(self, number: Any, runs: list[Json]) -> Json:
        named, depth = val(number, "w:numId") or "", int(val(number, "w:ilvl") or 0)
        mark, first = self._lists.get((named, depth), (_LISTED, 1))
        now = self._counts.get((named, depth), first - 1) + 1
        self._counts[named, depth] = now
        for each in [each for each in self._counts if each[0] == named]:
            if each[1] > depth:
                del self._counts[each]
        goes_on = self._last_list is not None and (
            self._last_list == (named, depth) or self._last_list[1] > depth
        )
        self._last_list = (named, depth)
        block: Json = {"kind": "item", "depth": depth, "runs": runs}
        if mark in ("bullet", "none"):
            return {**block, "mark": "bullet"}
        start = {"start": now} if now != 1 and not goes_on else {}
        return {**block, "mark": "number", **start}

    def _ticked(self, paragraph: Any, runs: list[Json], sign: re.Match[str]) -> Json:
        done = not sign[0].startswith("☐")
        first = {**runs[0], "text": runs[0]["text"][sign.end() :]}
        left = [first, *runs[1:]] if first["text"] else runs[1:]
        indent = self._set(paragraph, "w:ind")
        inches = 0 if indent is None else int(float(indent.get(qn("w:left"), 0)))
        return {
            "kind": "item",
            "mark": "box",
            "done": done,
            "depth": max(round(inches / 360) - 1, 0),
            "runs": left,
        }

    def _runs(self, paragraph: Any) -> list[Json]:
        """Give the words of a paragraph with their marks, and no empty end."""
        runs: list[Json] = []
        self._gather(paragraph, runs, {})
        while runs and not runs[-1]["text"].rstrip():
            runs.pop()
        while runs and not runs[0]["text"].lstrip():
            del runs[0]
        if runs:
            runs[0]["text"] = runs[0]["text"].lstrip()
            runs[-1]["text"] = runs[-1]["text"].rstrip()
        return runs

    def _gather(self, element: Any, runs: list[Json], more: Json) -> None:
        for child in element:
            if child.tag in _LEFT:
                self.left[_LEFT[child.tag]] = None
            elif child.tag == qn("w:r"):
                self._run(child, runs, more)
            elif child.tag == qn("w:hyperlink"):
                self._gather(child, runs, {**more, **self._link(child)})
            elif child.tag in _INSIDE:
                self._gather(child, runs, more)

    def _link(self, element: Any) -> Json:
        related = self._links.get(element.get(qn("r:id"), ""))
        address = related.target_ref if related and related.is_external else ""
        return {"link": address} if _ADDRESS.fullmatch(address) else {}

    def _run(self, run: Any, runs: list[Json], more: Json) -> None:
        text = "".join(map(self._piece, run))
        if not text:
            return
        self._room -= len(text)
        if self._room < 0:
            refuse("too_much")
        marks = {**self._marks(run), **more}
        if runs and {**runs[-1], "text": ""} == {"text": "", **marks}:
            runs[-1]["text"] += text
        else:
            runs.append({"text": text, **marks})

    def _piece(self, element: Any) -> str:
        """Give the words of one piece of a run, or note what else it is."""
        if element.tag == qn("w:t"):
            return element.text or ""
        if element.tag == qn("w:br"):
            # A page or a column ends elsewhere on a page of its own size.
            return "" if element.get(qn("w:type")) in ("page", "column") else "\n"
        if element.tag in _SIGNS:
            return _SIGNS[element.tag]
        if element.tag in _LEFT:
            self.left[_LEFT[element.tag]] = None
        else:
            self._drawn(element)
        return ""

    def _drawn(self, element: Any) -> None:
        """Note what a drawing is. The same one can be there twice, for old Word."""
        found = {
            each.tag
            for each in element.iter()
            if not any(up.tag == _FALLBACK for up in each.iterancestors())
        }
        if _CHART in found:
            self.left["charts"] = None
        elif _TEXT_BOX in found:
            self.left["text boxes"] = None
        elif found & {qn("w:drawing"), qn("w:pict")}:
            self.left["pictures"] = None

    def _marks(self, run: Any) -> Json:
        """Give the marks of a run: its own, or those of a style for words."""
        own = run.find(qn("w:rPr"))
        places = [
            own,
            *(s.find(qn("w:rPr")) for s in self._style_chain(val(own, "w:rStyle"))),
        ]
        marks: Json = {}
        for tag, name in (("w:b", "bold"), ("w:i", "italic"), ("w:strike", "strike")):
            for place in places:
                found = None if place is None else place.find(qn(tag))
                if found is not None:
                    if found.get(qn("w:val")) not in ("0", "false", "off"):
                        marks[name] = True
                    break
        for place in places:
            fonts = None if place is None else place.find(qn("w:rFonts"))
            if fonts is not None:
                if _CODE_FONT.search(fonts.get(qn("w:ascii")) or ""):
                    marks["code"] = True
                break
        return marks

    def _table(self, table: Any) -> Json | None:
        """Give a table, whose first row names the columns.

        A place joined with others keeps its words in the first of them. A
        table of one place is a frame round a text, and is given as a note.
        """
        rows: list[list[list[Json]]] = []
        align: list[str] = []
        for row in table.iter(qn("w:tr")):
            # A table inside a place has rows of its own.
            if next(row.iterancestors(qn("w:tbl"))) is not table:
                continue
            before = int(val(row.find(qn("w:trPr")), "w:gridBefore") or 0)
            cells: list[list[Json]] = [[] for _ in range(before)]
            for cell in self._cells(row):
                about = cell.find(qn("w:tcPr"))
                joined = None if about is None else about.find(qn("w:vMerge"))
                follows = joined is not None and joined.get(qn("w:val")) != "restart"
                cells.append([] if follows else self._cell(cell))
                if not rows:
                    align.append(self._side(cell))
                wide = int(val(about, "w:gridSpan") or 1)
                cells += [[] for _ in range(min(wide, 100) - 1)]
            rows.append(cells)
        rows = [row for row in rows if any(row)]
        if not rows:
            return None
        if len(rows) == 1 and len(rows[0]) == 1:
            return {"kind": "note", "runs": rows[0][0]}
        widest = max(map(len, rows))
        full = [row + [[] for _ in range(widest - len(row))] for row in rows]
        sides = (align + [""] * widest)[:widest]
        return {"kind": "table", "columns": full[0], "rows": full[1:], "align": sides}

    def _cells(self, row: Any) -> Iterator[Any]:
        for element in row:
            if element.tag == qn("w:tc"):
                yield element
            elif element.tag in _INSIDE:
                yield from self._cells(element)

    def _cell(self, cell: Any) -> list[Json]:
        runs: list[Json] = []
        if cell.find(f".//{qn('w:tbl')}") is not None:
            self.left["tables in tables"] = None
        for element in self._flat(cell):
            if element.tag != qn("w:p"):
                continue
            more = self._runs(element)
            if runs and more:
                runs.append({"text": "\n"})
            runs += more
        return runs

    def _side(self, cell: Any) -> str:
        paragraph = cell.find(f".//{qn('w:p')}")
        side = None if paragraph is None else self._set(paragraph, "w:jc")
        named = "" if side is None else side.get(qn("w:val"))
        return {"right": "right", "end": "right", "center": "center"}.get(named, "")


def is_code(run: Json) -> bool:
    """Say whether words are set in the letters of code."""
    return "code" in run


def main() -> None:
    """Read the file, and write what it says."""
    seconds, most_chars, most_unpacked = map(int, sys.argv[1:])
    # The system ends the program then, whatever the reader is doing.
    signal.alarm(seconds)
    document = opened(sys.stdin.buffer.read(), most_unpacked)
    try:
        reader = Reader(document, most_chars)
        told = {"blocks": reader.blocks(), "left_out": sorted(reader.left)}
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
        refuse("damaged")
    print(json.dumps(told))


if __name__ == "__main__":
    main()
