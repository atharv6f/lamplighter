"""The program that opens a Word file from outside, and gives what it says.

It is run by its path, never imported by the harness, so a file made to break
the reader, or to fill the memory, breaks this short-lived program and not the
service. The file comes on standard input. The output is JSON: the blocks of
the document in order, or the `problem` that means there is nothing. It imports
nothing of the harness, to start quickly, and is one file, since its wall lets
it read no other of the harness.

It reads the XML itself. python-docx refuses files that Word opens, such as
one with a macro in it or with a link to a picture that is gone.
"""

# lxml comes without types.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false, reportMissingTypeStubs=false
# pyright: reportUnknownParameterType=false, reportAttributeAccessIssue=false

import io
import json
import posixpath
import re
import signal
import sys
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from lxml import etree

# How a file starts that is no zip: an old `.doc`, or a new one with a password.
_OLD_OR_LOCKED = b"\xd0\xcf\x11\xe0"
# In such a file the name of the part that holds the locked document.
_LOCKED = "EncryptedPackage".encode("utf-16-le")
_PIECE = 65_536
_WORD_NAMES = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_LINKING_NAMES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
# A file saved as "Strict" says the same under other names.
_STRICT = (
    (b"http://purl.oclc.org/ooxml/wordprocessingml/main", _WORD_NAMES.encode()),
    (
        b"http://purl.oclc.org/ooxml/officeDocument/relationships",
        _LINKING_NAMES.encode(),
    ),
    (
        b"http://purl.oclc.org/ooxml/officeDocument/math",
        b"http://schemas.openxmlformats.org/officeDocument/2006/math",
    ),
)
W = f"{{{_WORD_NAMES}}}"
R = f"{{{_LINKING_NAMES}}}"


class NotOpened(Exception):
    """There is nothing to read, for the reason in its one argument."""


@dataclass(frozen=True, slots=True)
class Package:
    """The text of a Word file and what it leans on. A part it lacks is None."""

    body: Any
    styles: Any
    numbering: Any
    # The headers and the footers.
    edges: tuple[Any, ...]
    # The addresses links lead to, by their ids.
    links: dict[str, str] = field(default_factory=dict[str, str])


def opened(data: bytes, most_unpacked: int) -> Package:
    """Unpack the parts with text in them, and no other."""
    if data.startswith(_OLD_OR_LOCKED):
        raise NotOpened("locked" if _LOCKED in data else "old")
    files = _Files(zipfile.ZipFile(io.BytesIO(data)), most_unpacked)
    main = next(
        (to for _, kind, to, _ in files.related("") if kind == "officeDocument"), None
    )
    document = None if main is None else files.tree(main)
    body = None if document is None else document.find(f"{W}body")
    if main is None or body is None:
        raise NotOpened("no_document")
    found: dict[str, list[Any]] = {}
    links: dict[str, str] = {}
    for name, kind, to, outside in files.related(main):
        if kind == "hyperlink" and outside:
            links[name] = to
        elif kind in ("styles", "numbering", "header", "footer") and not outside:
            # Real files name parts that are not there, for one that was lost.
            found.setdefault(kind, []).append(files.tree(to))
    return Package(
        body=body,
        styles=next(iter(found.get("styles", ())), None),
        numbering=next(iter(found.get("numbering", ())), None),
        edges=tuple(
            each
            for each in (*found.get("header", ()), *found.get("footer", ()))
            if each is not None
        ),
        links=links,
    )


class _Files:
    """The zip, read in small pieces against one limit for all of it."""

    def __init__(self, files: zipfile.ZipFile, most: int) -> None:
        self._files = files
        self._names = {name.lower(): name for name in files.namelist()}
        self._left = most

    def tree(self, name: str) -> Any:
        """Give the XML of a part, or None when there is no such part."""
        known = self._names.get(name.lower())
        if known is None:
            return None
        text = self._unpacked(known)
        for strict, usual in _STRICT:
            text = text.replace(strict, usual)
        # A part may name no file and no address to be put in it.
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        root = etree.fromstring(text, parser)
        if root.getroottree().docinfo.doctype:
            # Word writes none, and opens no file with one.
            raise NotOpened("damaged")
        return root

    def related(self, name: str) -> Iterator[tuple[str, str, str, bool]]:
        """Give what a part names: the id, the kind, where, and if that is outside."""
        folder, file = posixpath.split(name)
        tree = self.tree(posixpath.join(folder, "_rels", f"{file}.rels"))
        for each in () if tree is None else tree.iterchildren("{*}Relationship"):
            kind = each.get("Type", "").rpartition("/")[2]
            to, outside = each.get("Target", ""), each.get("TargetMode") == "External"
            if not outside:
                to = posixpath.normpath(posixpath.join("/", folder, to)).lstrip("/")
            yield each.get("Id", ""), kind, to, outside

    def _unpacked(self, name: str) -> bytes:
        # The size a part says it has may be a lie, so what comes out is counted.
        pieces: list[bytes] = []
        with self._files.open(name) as part:
            while piece := part.read(_PIECE):
                self._left -= len(piece)
                if self._left < 0:
                    raise NotOpened("too_much")
                pieces.append(piece)
        return b"".join(pieces)


# --- what is read of a file

_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_MATH = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_CHART = "{http://schemas.openxmlformats.org/drawingml/2006/chart}chart"
_ADDRESS = re.compile(r"(?:https?://|mailto:)[^\s<>]+", re.IGNORECASE)
_MOST_ADDRESS = 2_000
# An address in the instruction of a field, and the place on the page it names.
_FIELD_LINK = re.compile(r'\s*HYPERLINK\s+"([^"]*)"(?:.*?\\l\s+"([^"]*)")?', re.DOTALL)
_MEASURE = re.compile(r"(-?\d+(?:\.\d+)?)(pt|in|cm|mm|pc|pi)?")
# How many of Word's own small units, twentieths of a point, each unit is.
_UNITS = {"pt": 20, "in": 1_440, "cm": 567, "mm": 56.7, "pc": 240, "pi": 240}
_LEVEL_WIDE = 360
_HEADING_NAME = re.compile(r"heading (\d)")
_TICKED = re.compile(r"[☐☑☒]\s*")
_CODE_FONT = re.compile(r"mono(?!type)|courier|consolas|menlo|\bcode\b", re.IGNORECASE)
_CODE_STYLES = ("code", "source code", "html preformatted", "macro text")
_KIND = f"{W}abstractNum"
_OFF = ("0", "false", "off")
# A longer one is no paragraph anybody wrote, and is slow to read as Markdown.
_MOST_PARAGRAPH = 50_000
# The most paragraphs and tables, about those of 1,000 pages.
_MOST_BLOCKS = 20_000
# The most columns Word itself takes.
_MOST_COLUMNS = 63
# What a new piece of text and a place of a table count for beside their words,
# so a file can't fill the memory with empty ones.
_PIECE_COSTS, _CELL_COSTS = 8, 5
_BULLET = ("bullet", "none")
# The pieces of a run that stand for one sign.
_SIGNS = {
    f"{W}tab": "\t",
    f"{W}ptab": "\t",
    f"{W}noBreakHyphen": "-",
    f"{W}cr": "\n",
}
# What is told of and not taken: the tag of each, and its name.
_LEFT = {
    f"{W}footnoteReference": "footnotes",
    f"{W}endnoteReference": "footnotes",
    f"{W}commentReference": "comments",
    f"{W}sym": "symbols",
    f"{W}object": "files inside it",
    f"{W}altChunk": "files inside it",
    f"{W}subDoc": "files inside it",
    f"{W}del": "deleted words",
    f"{_MATH}oMath": "formulas",
    f"{_MATH}oMathPara": "formulas",
}
# What holds more of the same: words inside a paragraph, or whole paragraphs.
_AROUND = tuple(
    W + name
    for name in (
        "ins",
        "moveTo",
        "smartTag",
        "fldSimple",
        "sdt",
        "sdtContent",
        "customXml",
        "dir",
        "bdo",
    )
)
# Words that were moved are read where they are now.
_PASSED = (f"{W}moveFrom", f"{W}sdtPr", f"{W}sdtEndPr", f"{W}instrText", f"{W}rPr")
_SEEN = (
    f"{W}t",
    f"{W}p",
    f"{W}drawing",
    f"{W}pict",
    f"{W}object",
)

type Json = dict[str, Any]


def val(element: Any, name: str) -> str | None:
    """Give what a small setting under an element is set to."""
    found = None if element is None else element.find(W + name)
    return None if found is None else found.get(f"{W}val")


def is_on(element: Any) -> bool:
    """Say whether a setting that is there is on."""
    return element.get(f"{W}val") not in _OFF


def whole(text: str | None, otherwise: int) -> int:
    """Give a number of the file. One that can't be read counts as not given."""
    try:
        return int(text or "")
    except ValueError:
        return otherwise


def measure(text: str | None) -> float:
    """Give a length in Word's small units, written with a unit or without."""
    found = _MEASURE.fullmatch(text or "")
    return 0 if found is None else float(found[1]) * _UNITS.get(found[2], 1)


def inside(element: Any) -> Iterator[Any]:
    """Give what is in an element. Of what is written in two ways, one is given.

    A sign or a drawing that old programs don't know is there a second time,
    in a form they do. The first is taken if it is one this program knows.
    """
    for child in element.iterchildren(tag=etree.Element):
        if child.tag != f"{_MC}AlternateContent":
            yield child
            continue
        ways = [*child.iterchildren(f"{_MC}Choice", f"{_MC}Fallback")]
        known = [way for way in ways if next(way.iter(*_SEEN), None) is not None]
        for way in known[:1]:
            yield from inside(way)


def address_of(target: str, place: str | None) -> str | None:
    """Give a link's whole address, or None when it leads to no page."""
    whole_one = f"{target}#{place}" if place and "#" not in target else target
    fits = len(whole_one) <= _MOST_ADDRESS and _ADDRESS.fullmatch(whole_one)
    return whole_one if fits else None


@dataclass(frozen=True, slots=True)
class Level:
    """One level of a list: its sign, where it starts, and how a number looks."""

    mark: str = "bullet"
    start: int = 1
    looks: str = "%1."


class Lists:
    """The lists of a file, and how far each has counted."""

    def __init__(self, numbering: Any) -> None:
        """Read the kinds of list there are, and the lists of each kind."""
        self._levels: dict[tuple[str, int], Level] = {}
        self._kinds: dict[str, str] = {}
        # Where a list starts again, though others of its kind counted on.
        self._again: dict[tuple[str, int], int] = {}
        # The level that a style for headings or items stands for.
        self.of_style: dict[str, int] = {}
        self._counts: dict[tuple[str, int], int] = {}
        # The kind of the item last seen at each depth, or "" for one with a dot,
        # as long as nothing but items comes.
        self._above: dict[int, str] = {}
        if numbering is not None:
            self._read(numbering)

    def _read(self, numbering: Any) -> None:
        kinds = {each.get(f"{W}abstractNumId"): each for each in numbering.iter(_KIND)}
        named = {val(each, "styleLink"): each for each in kinds.values()}
        for each in numbering.iter(f"{W}num"):
            number, kind = each.get(f"{W}numId", ""), val(each, "abstractNumId") or ""
            self._kinds[number] = kind
            levels = kinds.get(kind)
            if levels is not None and (link := val(levels, "numStyleLink")):
                levels = named.get(link, levels)
            self._add(number, () if levels is None else levels.iter(f"{W}lvl"))
            for change in each.iter(f"{W}lvlOverride"):
                self._add(number, change.iter(f"{W}lvl"))
                start = val(change, "startOverride")
                if start is not None:
                    at = whole(change.get(f"{W}ilvl"), 0)
                    self._again[number, at] = whole(start, 1)

    def _add(self, number: str, levels: Iterable[Any]) -> None:
        for level in levels:
            at = whole(level.get(f"{W}ilvl"), 0)
            self._levels[number, at] = Level(
                mark=val(level, "numFmt") or "decimal",
                start=whole(val(level, "start"), 1),
                looks=val(level, "lvlText") or "",
            )
            if style := val(level, "pStyle"):
                self.of_style[style] = at

    def end(self) -> None:
        """Take note that something else than an item came."""
        self._above.clear()

    def level(self, number: str, depth: int) -> Level:
        """Give how an item of a list looks."""
        return self._levels.get((number, depth), Level())

    def count(self, number: str, depth: int) -> tuple[int, bool, bool]:
        """Count an item. Give its number, and how it follows the ones above.

        The first answer says whether it goes on counting from the item above
        it, and the second whether it breaks that count.
        """
        level = self.level(number, depth)
        kind = self._kinds.get(number, number)
        before = self._counts.get((kind, depth), level.start - 1)
        now = self._again.pop((number, depth), before + 1)
        self._counts[kind, depth] = now
        for deeper in [at for of, at in self._counts if of == kind and at > depth]:
            del self._counts[kind, deeper]
        for deeper in [at for at in self._above if at > depth]:
            del self._above[deeper]
        above = self._above.get(depth, "")
        goes_on = above == kind and now == before + 1
        self._above[depth] = "" if level.mark in _BULLET else kind
        return now, goes_on, above != "" and not goes_on


class Reader:
    """Goes through one document once, and gives its blocks."""

    def __init__(self, package: Package, most_chars: int, bookmark: str) -> None:
        """Note the styles and the lists, which the paragraphs only name.

        `bookmark` is how the name of a bookmark starts that says which part of a
        document a block was.
        """
        self._bookmark = bookmark
        self.left: set[str] = set()
        self._body = package.body
        self._links = package.links
        self._room = most_chars
        self._styles: dict[str | None, Any] = {}
        self._usual: str | None = None
        styles = () if package.styles is None else package.styles.iter(f"{W}style")
        for style in styles:
            name = style.get(f"{W}styleId")
            self._styles[name] = style
            is_usual = style.get(f"{W}default", "0") not in _OFF
            if is_usual and style.get(f"{W}type") == "paragraph":
                self._usual = name
        self._lists = Lists(package.numbering)
        # The address of each field that is open, or None for one with none.
        self._fields: list[str | None] = []
        self._hidden = False
        words = (text for edge in package.edges for text in edge.iter(f"{W}t"))
        if any((text.text or "").strip() for text in words):
            self.left.add("headers and footers")

    def blocks(self) -> list[Json]:
        """Give every block."""
        found: list[Json] = []
        empty = 0
        for element in self._flat(self._body):
            is_table = element.tag == f"{W}tbl"
            block = self._table(element) if is_table else self._paragraph(element)
            if block is None:
                empty += 1
                continue
            if mark := self._mark(element):
                block["bookmark"] = mark
            last = found[-1] if found else None
            if block["kind"] == "code" and last and last["kind"] == "code":
                # Each line of it is a paragraph, and an empty one a line too.
                last["text"] += "\n" * (empty + 1) + block["text"]
            else:
                found.append(block)
            empty = 0
            if len(found) > _MOST_BLOCKS:
                raise NotOpened("too_much")
        return found

    def _mark(self, element: Any) -> str | None:
        """Give the name of the first bookmark of ours in a paragraph or a table."""
        names = (each.get(f"{W}name", "") for each in element.iter(f"{W}bookmarkStart"))
        return next((name for name in names if name.startswith(self._bookmark)), None)

    def _flat(self, element: Any) -> Iterator[Any]:
        """Give the paragraphs and tables, also those in a box to fill in."""
        for child in inside(element):
            if child.tag in (f"{W}p", f"{W}tbl"):
                yield child
            elif child.tag in _AROUND:
                if not is_unfilled(child):
                    yield from self._flat(child)
            else:
                self._pass(child)

    def _pass(self, element: Any) -> None:
        """Note what an element is that isn't read, if it says anything."""
        if element.tag in _LEFT:
            self.left.add(_LEFT[element.tag])
        elif (
            element.tag not in _PASSED and next(element.iter(f"{W}t"), None) is not None
        ):
            self.left.add("words in an unusual place")

    # --- the settings of a paragraph

    def _style_chain(self, name: str | None) -> Iterator[Any]:
        """Give a style and those it is based on."""
        seen: set[str | None] = set()
        while name in self._styles and name not in seen:
            seen.add(name)
            yield self._styles[name]
            name = val(self._styles[name], "basedOn")

    def _styles_of(self, paragraph: Any) -> list[Any]:
        named = val(paragraph.find(f"{W}pPr"), "pStyle") or self._usual
        return [*self._style_chain(named)]

    def _set(self, paragraph: Any, path: str) -> Any:
        """Give a setting of a paragraph, its own or that of its style."""
        for each in (paragraph, *self._styles_of(paragraph)):
            found = each.find(f"{W}pPr/{path}")
            if found is not None:
                return found
        return None

    def _list_of(self, paragraph: Any) -> tuple[str, int] | None:
        """Give the list a paragraph is an item of, and how deep it is there."""
        number = self._set(paragraph, f"{W}numPr/{W}numId")
        named = None if number is None else number.get(f"{W}val")
        if named in (None, "", "0"):
            return None
        depth = self._set(paragraph, f"{W}numPr/{W}ilvl")
        if depth is not None:
            return named, whole(depth.get(f"{W}val"), 0)
        styles = (each.get(f"{W}styleId") for each in self._styles_of(paragraph))
        of_style = self._lists.of_style
        return named, next((of_style[each] for each in styles if each in of_style), 0)

    def _heading_level(self, paragraph: Any, names: list[str]) -> int | None:
        if "title" in names:
            return 1
        for name in names:
            named = _HEADING_NAME.fullmatch(name)
            if named:
                return int(named[1])
        outline = self._set(paragraph, f"{W}outlineLvl")
        level = 9 if outline is None else whole(outline.get(f"{W}val"), 9)
        # Word's own number for a paragraph that is no heading is 9.
        return level + 1 if 0 <= level < 9 else None

    # --- paragraphs

    def _paragraph(self, paragraph: Any) -> Json | None:
        styles = self._styles_of(paragraph)
        names = [(val(each, "name") or "").lower() for each in styles]
        if any(name.startswith("toc ") for name in names):
            self.left.add("tables of contents")
            return None
        raw = self._runs(paragraph)
        runs = trimmed(raw)
        if not runs:
            return self._empty(paragraph)
        level, listed = self._heading_level(paragraph, names), self._list_of(paragraph)
        if level is not None:
            if listed is not None:
                self.left.add("numbers of headings")
            return {"kind": "heading", "level": level, "runs": runs}
        if listed is not None:
            return self._item(*listed, runs)
        ticked = _TICKED.match(runs[0]["text"])
        if ticked:
            return self._ticked(paragraph, runs, ticked)
        self._lists.end()
        return self._plain(raw, runs, names)

    def _plain(self, raw: list[Json], runs: list[Json], names: list[str]) -> Json:
        """Give a paragraph that is in no list, by the name of its style."""
        if any(name in _CODE_STYLES for name in names) or all(map(is_code, runs)):
            text = "".join(run["text"] for run in raw)
            return {"kind": "code", "text": text.rstrip()}
        for name in names:
            if "quote" in name:
                return {"kind": "quote", "runs": runs}
            if name == "note":
                return {"kind": "note", "runs": runs}
        return {"kind": "paragraph", "runs": runs}

    def _empty(self, paragraph: Any) -> Json | None:
        """Give a line across the page, or nothing for an empty paragraph."""
        if paragraph.find(f"{W}pPr/{W}pBdr/{W}bottom") is None:
            return None
        self._lists.end()
        return {"kind": "rule"}

    def _item(self, number: str, depth: int, runs: list[Json]) -> Json:
        level = self._lists.level(number, depth)
        now, goes_on, breaks = self._lists.count(number, depth)
        block: Json = {"kind": "item", "depth": depth, "runs": runs}
        if level.mark in _BULLET:
            return {**block, "mark": "bullet"}
        if level.looks.count("%") > 1 or (depth == 0 and level.mark != "decimal"):
            # "1.1" and "(a)" become 1, and the text may speak of them.
            self.left.add("numbers of clauses")
        if breaks:
            self.left.add("lists that start again right under another")
        start = {"start": now} if now != 1 and not goes_on else {}
        return {**block, "mark": "number", **start}

    def _ticked(self, paragraph: Any, runs: list[Json], sign: re.Match[str]) -> Json:
        first = {**runs[0], "text": runs[0]["text"][sign.end() :]}
        indent = self._set(paragraph, f"{W}ind")
        # The newer name of the left side is the start.
        left = (
            "" if indent is None else indent.get(f"{W}left") or indent.get(f"{W}start")
        )
        return {
            "kind": "item",
            "mark": "box",
            "done": not sign[0].startswith("☐"),
            "depth": max(round(measure(left) / _LEVEL_WIDE) - 1, 0),
            "runs": [first, *runs[1:]] if first["text"] else runs[1:],
        }

    # --- the words of a paragraph

    def _runs(self, paragraph: Any) -> list[Json]:
        """Give the words of a paragraph with their marks, just as they are."""
        styles = self._styles_of(paragraph)
        hidden = (each.find(f"{W}rPr/{W}vanish") for each in styles)
        first = next((each for each in hidden if each is not None), None)
        self._hidden = first is not None and is_on(first)
        runs: list[Json] = []
        self._gather(paragraph, runs, None)
        most = 0 if all(map(is_code, runs)) else sum(len(run["text"]) for run in runs)
        if most > _MOST_PARAGRAPH:
            raise NotOpened("too_much")
        return runs

    def _gather(self, element: Any, runs: list[Json], link: str | None) -> None:
        for child in inside(element):
            if child.tag == f"{W}r":
                self._run(child, runs, link)
            elif child.tag == f"{W}hyperlink":
                target = self._links.get(child.get(f"{R}id", ""), "")
                own = address_of(target, child.get(f"{W}anchor"))
                self._gather(child, runs, own or link)
            elif child.tag == f"{W}fldSimple":
                own = field_link(child.get(f"{W}instr", ""))
                self._gather(child, runs, own or link)
            elif child.tag in _AROUND:
                if not is_unfilled(child):
                    self._gather(child, runs, link)
            else:
                self._pass(child)

    def _run(self, run: Any, runs: list[Json], link: str | None) -> None:
        text = "".join(map(self._piece, inside(run)))
        if not text:
            return
        places = self._places(run)
        if self._is_hidden(places):
            self.left.add("hidden words")
            return
        link = link or next((each for each in self._fields if each), None)
        marks = marks_of(places) | ({"link": link} if link else {})
        self._spend(len(text))
        if runs and {**runs[-1], "text": ""} == {"text": "", **marks}:
            runs[-1]["text"] += text
        else:
            self._spend(_PIECE_COSTS + len(link or ""))
            runs.append({"text": text, **marks})

    def _spend(self, count: int) -> None:
        self._room -= count
        if self._room < 0:
            raise NotOpened("too_much")

    def _places(self, run: Any) -> list[Any]:
        """Give where the marks of a run are set: on it, or on a style for words."""
        own = run.find(f"{W}rPr")
        styles = self._style_chain(val(own, "rStyle"))
        places = (own, *(style.find(f"{W}rPr") for style in styles))
        return [place for place in places if place is not None]

    def _is_hidden(self, places: list[Any]) -> bool:
        found = first_of(places, "vanish")
        return self._hidden if found is None else is_on(found)

    def _piece(self, element: Any) -> str:
        """Give the words of one piece of a run, or note what else it is."""
        tag = element.tag
        if tag == f"{W}t":
            return re.sub(r"[\r\n\t]", " ", element.text or "")
        if tag == f"{W}br":
            # A page or a column ends elsewhere on a page of its own size.
            return "" if element.get(f"{W}type") in ("page", "column") else "\n"
        if tag in _SIGNS:
            return _SIGNS[tag]
        if tag == f"{W}fldChar":
            return self._field(element)
        if tag == f"{W}instrText":
            if self._fields:
                self._fields[-1] = self._fields[-1] or field_link(element.text or "")
            return ""
        if tag == f"{W}ruby":
            # The signs above the words say how to read them, and are left out.
            words = element.iterfind(f"{W}rubyBase/{W}r")
            return "".join(self._piece(each) for run in words for each in inside(run))
        if next(element.iter(f"{W}drawing", f"{W}pict"), None) is not None:
            self.left.add(drawn(element))
        else:
            self._pass(element)
        return ""

    def _field(self, element: Any) -> str:
        """Go into or out of a field, and give what is chosen in one of a form."""
        kind = element.get(f"{W}fldCharType")
        if kind == "begin":
            self._fields.append(None)
        elif kind == "end" and self._fields:
            self._fields.pop()
        choices = element.find(f"{W}ffData/{W}ddList")
        if choices is None:
            return ""
        names = [each.get(f"{W}val", "") for each in choices.iter(f"{W}listEntry")]
        chosen = whole(val(choices, "result") or val(choices, "default"), 0)
        return names[chosen] if 0 <= chosen < len(names) else ""

    # --- tables

    def _table(self, table: Any) -> Json | None:
        """Give a table, whose first row names the columns.

        A place joined with others keeps its words in the first of them. A
        table of one place is a frame round a text, and is given as a note.
        """
        self._lists.end()
        rows: list[list[list[Json]]] = []
        align: list[str] = []
        for row in self._in(table, "tr"):
            before = whole(val(row.find(f"{W}trPr"), "gridBefore"), 0)
            cells: list[list[Json]] = [[] for _ in range(min(before, _MOST_COLUMNS))]
            for cell in self._in(row, "tc"):
                joined = cell.find(f"{W}tcPr/{W}vMerge")
                follows = joined is not None and joined.get(f"{W}val") != "restart"
                align += [] if rows else [""] * (len(cells) - len(align))
                align += [] if rows else [self._side(cell)]
                cells.append([] if follows else self._cell(cell))
                wide = whole(val(cell.find(f"{W}tcPr"), "gridSpan"), 1)
                cells += [[] for _ in range(min(wide, _MOST_COLUMNS) - 1)]
            self._spend(_CELL_COSTS * len(cells))
            rows.append(cells)
        rows = [row for row in rows if any(row)]
        if not rows:
            return None
        if len(rows) == 1 and len(rows[0]) == 1:
            return {"kind": "note", "runs": rows[0][0]}
        widest = max(map(len, rows))
        self._spend(_CELL_COSTS * sum(widest - len(row) for row in rows))
        full = [row + [[] for _ in range(widest - len(row))] for row in rows]
        sides = (align + [""] * widest)[:widest]
        return {"kind": "table", "columns": full[0], "rows": full[1:], "align": sides}

    def _in(self, element: Any, name: str) -> Iterator[Any]:
        """Give the rows of a table or the cells of a row."""
        for child in inside(element):
            if child.tag == W + name:
                yield child
            elif child.tag in _AROUND:
                yield from self._in(child, name)

    def _cell(self, cell: Any) -> list[Json]:
        runs: list[Json] = []
        for line in self._lines(cell):
            if runs and line:
                runs.append({"text": "\n"})
            runs += line
        return runs

    def _lines(self, cell: Any) -> Iterator[list[Json]]:
        """Give the paragraphs of a cell, those of a table in it among them."""
        for element in self._flat(cell):
            if element.tag == f"{W}p":
                yield trimmed(self._runs(element))
                continue
            self.left.add("tables in tables")
            for row in self._in(element, "tr"):
                for each in self._in(row, "tc"):
                    yield from self._lines(each)

    def _side(self, cell: Any) -> str:
        paragraph = next(self._in(cell, "p"), None)
        side = None if paragraph is None else self._set(paragraph, f"{W}jc")
        named = "" if side is None else side.get(f"{W}val")
        return {"right": "right", "end": "right", "center": "center"}.get(named, "")


def is_unfilled(element: Any) -> bool:
    """Say whether a box still shows the words that ask to fill it in."""
    return element.find(f"{W}sdtPr/{W}showingPlcHdr") is not None


def field_link(instruction: str) -> str | None:
    """Give the address of a field that is a link."""
    found = _FIELD_LINK.match(instruction)
    return None if found is None else address_of(found[1], found[2])


def drawn(element: Any) -> str:
    """Give the name of what a drawing is."""
    found = {each.tag for each in element.iter()}
    if _CHART in found:
        return "charts"
    return "text boxes" if f"{W}txbxContent" in found else "pictures"


def first_of(places: list[Any], name: str) -> Any:
    """Give a mark from the first place that sets it, on or off."""
    found = (place.find(W + name) for place in places)
    return next((each for each in found if each is not None), None)


def marks_of(places: list[Any]) -> Json:
    """Give the marks that a document has too."""
    marks: Json = {}
    for tag, name in (("b", "bold"), ("i", "italic"), ("strike", "strike")):
        found = first_of(places, tag)
        if found is not None and is_on(found):
            marks[name] = True
    fonts = first_of(places, "rFonts")
    if fonts is not None and _CODE_FONT.search(fonts.get(f"{W}ascii") or ""):
        marks["code"] = True
    return marks


def trimmed(runs: list[Json]) -> list[Json]:
    """Give the words with no space at either end, and each tab as a space."""
    left = [{**run, "text": run["text"].replace("\t", " ")} for run in runs]
    while left and not left[-1]["text"].rstrip():
        left.pop()
    start = next((at for at, run in enumerate(left) if run["text"].strip()), 0)
    left = left[start:]
    if left:
        left[0]["text"] = left[0]["text"].lstrip()
        left[-1]["text"] = left[-1]["text"].rstrip()
    return left


def is_code(run: Json) -> bool:
    """Say whether words are set in the letters of code."""
    return "code" in run


def answer(data: bytes, most_chars: int, most_unpacked: int, bookmark: str) -> Json:
    """Give the blocks and what is left out, or the problem."""
    try:
        reader = Reader(opened(data, most_unpacked), most_chars, bookmark)
        return {"blocks": reader.blocks(), "left_out": sorted(reader.left)}
    except NotOpened as problem:
        return {"problem": str(problem)}
    except (
        etree.XMLSyntaxError,
        zipfile.BadZipFile,
        # A zip that is packed in a way, or cut off, that can't be unpacked.
        zipfile.LargeZipFile,
        NotImplementedError,
        RuntimeError,
        EOFError,
        OSError,
        zlib.error,
    ):
        return {"problem": "damaged"}


def main() -> None:
    """Read the file, and write what it says."""
    seconds, most_chars, most_unpacked = map(int, sys.argv[1:4])
    # The system ends the program then, whatever the reader is doing.
    signal.alarm(seconds)
    data, bookmark = sys.stdin.buffer.read(), sys.argv[4]
    print(json.dumps(answer(data, most_chars, most_unpacked, bookmark)))


if __name__ == "__main__":
    main()
