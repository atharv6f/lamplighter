"""Reads Markdown as the parts of a document.

A document is a flat list of parts. What belongs to a heading follows from
the order, and how deep an item of a list is, is in its settings. So a part
moves, changes and is commented on by itself.
"""

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from typing import Final

from markdown_it import MarkdownIt
from markdown_it.token import Token

from lamplighter.adapters.markdown_documents.charts import BrokenChart, read_chart
from lamplighter.adapters.markdown_documents.runs import (
    Run,
    joined,
    plain,
    runs_of,
    tidy,
)
from lamplighter.ports import JsonObject, JsonValue, PartDraft

# The kinds of part a document has.
HEADING: Final = "heading"
PARAGRAPH: Final = "paragraph"
ITEM: Final = "item"
TABLE: Final = "table"
CHART: Final = "chart"
NOTE: Final = "note"
QUOTE: Final = "quote"
CODE: Final = "code"
RULE: Final = "rule"

DEEPEST_HEADING = 4
# A deeper list can't be read on a page.
DEEPEST_ITEM = 5
_ID_MARK = re.compile(r"^[ \t]*\[p-[0-9a-f]{12}\][ \t]*\n?", re.MULTILINE)
_WRAPPED = re.compile(r"\s*```(?:markdown|md)\n(.*)\n```\s*", re.DOTALL)
_BOX = re.compile(r"\[([ xX])\](?:[ \t]+|$)")
_NOTE_MARK = re.compile(r"\[!(?:NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*")
_UNDER_NAMES = re.compile(r"[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?\s*")
_BAR = re.compile(r"(?<!\\)\|")
_FENCE = re.compile(r"[ \t]*(?:```|~~~)")


def _parser() -> MarkdownIt:
    # HTML stays the plain text it is. A line under a paragraph is a line and
    # makes no heading, and text set in by four spaces is no code: models mean
    # neither. An address is not looked up elsewhere in the text. With text
    # not joined, a "<" that was escaped is told from one that was not.
    made = MarkdownIt("commonmark", {"html": False})
    made.enable(["table", "strikethrough"])
    made.disable(["lheading", "code", "reference", "text_join"])
    return made


_PARSER = _parser()


def read_parts(text: str) -> tuple[PartDraft, ...]:
    """Give the parts the Markdown makes, in their order.

    Every text makes some: what is no heading, list or other form is a
    paragraph. The ids a document is shown with are taken out.
    """
    whole = _WRAPPED.fullmatch(text)
    if whole is not None:
        text = whole[1]
    text = _with_wide_tables(_ID_MARK.sub("", text.replace("\r\n", "\n")))
    return tuple(_stepping_in(_Reader(_PARSER.parse(text)).parts()))


def _stepping_in(parts: Iterable[PartDraft]) -> Iterator[PartDraft]:
    """Give the parts with each item at most one level under the item before it.

    An item over it may have been left out, since it said nothing.
    """
    deepest = 0
    for part in parts:
        if part.kind != ITEM:
            deepest = 0
            yield part
            continue
        depth = min(item_depth(part.settings), deepest)
        yield replace(part, settings={**part.settings, "depth": depth})
        deepest = depth + 1


def item_depth(settings: JsonObject) -> int:
    """Give how many levels a list's item is under the first one."""
    depth = settings.get("depth", 0)
    return depth if isinstance(depth, int) else 0


def _with_wide_tables(text: str) -> str:
    """Give each table a name, empty, for every column a row has beyond the names.

    Markdown drops what is past the last name, and a number would be gone with
    no word about it.
    """
    lines, fenced = text.split("\n"), False
    for at, line in enumerate(lines):
        if _FENCE.match(line):
            fenced = not fenced
        if fenced or at == 0 or "|" not in lines[at - 1]:
            continue
        if _UNDER_NAMES.fullmatch(line) and _cells(line) == _cells(lines[at - 1]):
            widest = max((_cells(row) for row in _rows(lines[at + 1 :])), default=0)
            more = widest - _cells(line)
            if more > 0:
                lines[at - 1] = _wider(lines[at - 1], "   |" * more)
                lines[at] = _wider(line, " --- |" * more)
    return "\n".join(lines)


def _rows(lines: Sequence[str]) -> Iterator[str]:
    for line in lines:
        if "|" not in line:
            return
        yield line


def _cells(line: str) -> int:
    inner = line.strip().removeprefix("|")
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    return len(_BAR.findall(inner)) + 1


def _wider(line: str, more: str) -> str:
    line = line.rstrip()
    return (line if line.endswith("|") else line + " |") + more


class _Reader:
    """Goes through the tokens of a text once, and gives its parts."""

    def __init__(self, tokens: Sequence[Token]) -> None:
        self._tokens = tokens
        self._at = 0

    def parts(self) -> Iterator[PartDraft]:
        """Give every part."""
        while self._at < len(self._tokens):
            yield from self._block(depth=0)

    def _next(self) -> Token:
        token = self._tokens[self._at]
        self._at += 1
        return token

    def _block(self, depth: int) -> Iterator[PartDraft]:
        token = self._next()
        match token.type:
            case "heading_open" | "paragraph_open":
                yield from self._line(token)
            case "bullet_list_open" | "ordered_list_open":
                yield from self._list(token, depth)
            case "blockquote_open":
                yield self._quote()
            case "fence":
                yield _fenced(token)
            case "table_open":
                yield self._table()
            case "hr":
                yield PartDraft(RULE)
            case _:
                raise ValueError(f"no part is made of {token.type}")

    def _line(self, token: Token) -> Iterator[PartDraft]:
        runs = self._inline()
        if runs and token.type == "heading_open":
            level = min(int(token.tag[1:]), DEEPEST_HEADING)
            yield text_part(HEADING, runs, {"level": level})
        elif runs:
            yield text_part(PARAGRAPH, runs)

    def _inline(self) -> list[Run]:
        # The text of a heading or a paragraph, whose closing token follows.
        runs = runs_of(self._next().children or [])
        self._next()
        return runs

    def _list(self, opened: Token, depth: int) -> Iterator[PartDraft]:
        numbered = opened.type == "ordered_list_open"
        settings: dict[str, JsonValue] = {
            "mark": "number" if numbered else "bullet",
            "depth": min(depth, DEEPEST_ITEM),
        }
        start = int(opened.attrs.get("start", 1))
        if start != 1:
            settings["start"] = start
        while self._next().type == "list_item_open":
            yield from self._item(depth, settings)
            settings = {name: settings[name] for name in ("mark", "depth")}

    def _item(self, depth: int, settings: JsonObject) -> Iterator[PartDraft]:
        """Give one item, and then what stands under it.

        More paragraphs of the item are new lines of it.
        """
        runs: list[Run] = []
        while (kind := self._tokens[self._at].type) == "paragraph_open":
            self._next()
            runs = joined(runs, self._inline(), "\n")
        if runs:
            yield item_part(runs, settings)
        while (kind := self._tokens[self._at].type) != "list_item_close":
            under = depth + 1 if kind.endswith("list_open") else depth
            yield from self._block(under)
        self._next()

    def _quote(self) -> PartDraft:
        """Give a quote, or a note when it says it is one."""
        runs: list[Run] = []
        deep = 1
        while deep:
            token = self._next()
            deep += token.nesting if token.type.startswith("blockquote") else 0
            if token.type == "inline":
                runs = joined(runs, runs_of(token.children or []), "\n")
            elif token.type == "fence":
                runs = joined(runs, [{"text": token.content.strip()}], "\n")
        mark = _NOTE_MARK.match(_unmarked_start(runs))
        if mark is None:
            return text_part(QUOTE, runs)
        return text_part(NOTE, _without_start(runs, mark.end()))

    def _table(self) -> PartDraft:
        names: list[JsonValue] = []
        align: list[JsonValue] = []
        rows: list[JsonValue] = []
        row: list[JsonValue] = []
        while (token := self._next()).type != "table_close":
            if token.type == "tr_open":
                row = []
            elif token.type == "inline":
                row.append([*runs_of(token.children or [])])
            elif token.type == "th_open":
                align.append(str(token.attrs.get("style", "")).partition(":")[2])
            elif token.type == "thead_close":
                names = row
            elif token.type == "tr_close" and names:
                rows.append(row)
        return table_part(names, rows, align)


def _unmarked_start(runs: Sequence[Run]) -> str:
    # In code, or in bold, the signs are only words.
    return str(runs[0]["text"]) if runs and len(runs[0]) == 1 else ""


def _without_start(runs: Sequence[Run], count: int) -> list[Run]:
    first = {**runs[0], "text": str(runs[0]["text"])[count:]}
    return tidy([first, *runs[1:]])


def text_part(
    kind: str, runs: Sequence[Run], settings: JsonObject | None = None
) -> PartDraft:
    """Give a part that holds only text."""
    return PartDraft(
        kind, {"runs": [*runs]}, plain(runs), settings=dict(settings or {})
    )


def item_part(runs: Sequence[Run], settings: JsonObject) -> PartDraft:
    """Give an item of a list, with a box to tick when its text starts with one."""
    box = _BOX.match(_unmarked_start(runs))
    if box is None:
        return text_part(ITEM, runs, settings)
    left = _without_start(runs, box.end())
    body: JsonObject = {"runs": [*left], "done": box[1] != " "}
    return PartDraft(ITEM, body, plain(left), settings={**settings, "mark": "box"})


def table_part(
    names: Sequence[JsonValue], rows: Sequence[JsonValue], align: Sequence[JsonValue]
) -> PartDraft:
    """Give a table. A place is a list of runs, and `align` is empty for no wish."""
    lines = [names, *rows]
    words = "\n".join(
        " ".join(plain(cell) for cell in line)  # type: ignore[arg-type]
        for line in lines
        if isinstance(line, list)
    )
    return PartDraft(
        TABLE,
        {"columns": [*names], "rows": [*rows]},
        words,
        settings={"align": [*align]},
    )


def _fenced(token: Token) -> PartDraft:
    text = token.content.removesuffix("\n")
    if token.info.strip().lower() != "chart":
        return PartDraft(CODE, {"text": text, "language": token.info.strip()}, text)
    chart = read_chart(text)
    # One that can't be drawn is kept as it was written, so the rest of the
    # document is saved, and the check says what is wrong with it.
    body = {"broken": text} if isinstance(chart, BrokenChart) else chart
    return PartDraft(CHART, body, chart_words(body))


def chart_words(body: JsonObject) -> str:
    """Give the words of a chart that a search looks at."""
    return str(body.get("title", ""))
