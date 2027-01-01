"""Reads Markdown as the parts of a document.

A document is a flat list of parts. What belongs to a heading follows from
the order, and how deep an item of a list is, is in its settings. So a part
moves, changes and is commented on by itself.
"""

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from typing import Final, cast

from markdown_it import MarkdownIt
from markdown_it.token import Token

from lamplighter.adapters.markdown_documents.charts import BrokenChart, read_chart
from lamplighter.adapters.markdown_documents.diagrams import (
    diagram_words,
    read_diagram,
)
from lamplighter.adapters.markdown_documents.runs import (
    Run,
    joined,
    joined_pieces,
    plain,
    runs_of,
    saved_runs,
    tidy,
    with_bare_line_ends,
)
from lamplighter.ports import JsonObject, JsonValue, PartDraft, Unreadable

# The kinds of part a document has.
HEADING: Final = "heading"
PARAGRAPH: Final = "paragraph"
ITEM: Final = "item"
TABLE: Final = "table"
CHART: Final = "chart"
DIAGRAM: Final = "diagram"
NOTE: Final = "note"
QUOTE: Final = "quote"
CODE: Final = "code"
RULE: Final = "rule"

DEEPEST_HEADING = 4
# A deeper list can't be read on a page.
DEEPEST_ITEM = 5
# What stands before and after an id sets an item in, so only the one space or
# line end that `shown` puts there goes with it.
_ID_MARK = re.compile(r"^([ \t]*)\[p-[0-9a-f]{12}\](?:[ \n]|$)", re.MULTILINE)
_MARKDOWN = ("markdown", "md")
_DASHES = re.compile(r":?-{3,}:?")
_BOX = re.compile(r"\[([ xX])\](?:[ \t]+|$)")
_NOTE_MARK = re.compile(r"\[!(?:NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*")
_BAR = re.compile(r"(?<!\\)\|")
# The parser leaves out what is nested deeper, and all that comes after it. A
# list takes two levels.
_DEEPEST = 60
_TOO_DEEP = "A list or a quote is more than 25 levels deep. Write it with fewer levels."


def _parser() -> MarkdownIt:
    # HTML stays the plain text it is. A line under a paragraph is a line and
    # makes no heading, and text set in by four spaces is no code: models mean
    # neither. An address is not looked up elsewhere in the text. With text
    # not joined, a "<" that was escaped is told from one that was not.
    made = MarkdownIt("commonmark", {"html": False, "maxNesting": _DEEPEST})
    made.enable(["table", "strikethrough"])
    made.disable(["lheading", "code", "reference", "text_join"])
    return made


_PARSER = _parser()


def read_parts(text: str) -> tuple[PartDraft, ...] | Unreadable:
    """Give the parts the Markdown makes, in their order.

    What is no heading, list or other form is a paragraph. The ids a document
    is shown with are taken out.
    """
    text = _ID_MARK.sub(r"\1", text.replace("\r\n", "\n"))
    tokens = _PARSER.parse(text)
    if any(token.level >= _DEEPEST - 2 for token in tokens):
        return Unreadable((_TOO_DEEP,))
    wider = _with_wide_tables(text, tokens)
    if wider != text:
        tokens = _PARSER.parse(wider)
    return tuple(_stepping_in(_Reader(tokens).parts()))


def unwrapped(text: str) -> str:
    """Give the text a model put in one block of code as a whole, or `text`.

    Models often answer with Markdown inside a block that says it is Markdown.
    """
    tokens = _PARSER.parse(text)
    if len(tokens) == 1 and tokens[0].type == "fence" and is_markdown(tokens[0].info):
        return tokens[0].content
    return text


def is_markdown(language: str) -> bool:
    """Say whether a block of code says it holds Markdown."""
    return language.strip().lower() in _MARKDOWN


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


def _with_wide_tables(text: str, tokens: Sequence[Token]) -> str:
    """Give each table a name, empty, for every column a row has beyond the names.

    Markdown drops what is past the last name, and a number would be gone with
    no word about it.
    """
    lines = text.split("\n")
    for token in tokens:
        if token.type != "table_open" or token.map is None:
            continue
        names, end = token.map
        widest = max(map(_cells, lines[names + 2 : end]), default=0)
        more = widest - _cells(lines[names])
        if more > 0:
            lines[names] = _wider(lines[names], "   |" * more)
            lines[names + 1] = _wider(lines[names + 1], " --- |" * more)
    return "\n".join(lines)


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
                yield from self._quote()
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
            # A heading is one line in Markdown.
            line = [{**run, "text": _in_one_line(run)} for run in runs]
            yield text_part(HEADING, tidy(line), {"level": level})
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

    def _quote(self) -> Iterator[PartDraft]:
        """Give a quote, or a note when it says it is one."""
        runs: list[Run] = []
        deep = 1
        while deep:
            token = self._next()
            deep += token.nesting if token.type.startswith("blockquote") else 0
            if token.type == "inline":
                runs = joined(runs, runs_of(token.children or []), "\n")
            elif token.type == "fence" and (text := token.content.strip()):
                runs = joined(runs, [with_bare_line_ends({"text": text})], "\n")
        mark = _NOTE_MARK.match(_unmarked_start(runs))
        kind = QUOTE if mark is None else NOTE
        if mark is not None:
            runs = _without_start(runs, mark.end())
        if runs:
            yield text_part(kind, runs)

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
        return table_part(names, _without_second_head(names, rows), align)


def _without_second_head(
    names: JsonValue, rows: Sequence[JsonValue]
) -> list[JsonValue]:
    """Give the rows without the names again and the line of dashes under them.

    A model that puts a whole table in place of one of its rows writes both.
    """
    left: list[JsonValue] = []
    # A row of dashes by itself is one somebody wrote, for "nothing here".
    for row in rows:
        cells = cast("Sequence[Sequence[Run]]", row)
        is_line = all(_DASHES.fullmatch(plain(cell)) for cell in cells)
        if is_line and left and left[-1] == names:
            left.pop()
        else:
            left.append(row)
    return left


def _in_one_line(run: Run) -> str:
    return joined_pieces(str(run["text"]).split("\n"), " ", " ")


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
    depth = item_depth(settings)
    return PartDraft(ITEM, body, plain(left), settings={"mark": "box", "depth": depth})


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
    language = token.info.replace("`", "").strip()
    # One that can't be drawn is kept as it was written, so the rest of the
    # document is saved, and the check says what is wrong with it.
    broken: JsonObject = {"broken": text}
    match language.lower():
        case "chart":
            chart = read_chart(text)
            body = broken if isinstance(chart, BrokenChart) else chart
            return PartDraft(CHART, body, chart_words(body))
        case "diagram":
            diagram = read_diagram(text)
            body = broken if isinstance(diagram, Unreadable) else diagram
            return PartDraft(DIAGRAM, body, diagram_words(body))
        case _:
            return PartDraft(CODE, {"text": text, "language": language}, text)


def chart_words(body: JsonObject) -> str:
    """Give the words of a chart that a search looks at."""
    return str(body.get("title", ""))


def searched(kind: str, body: JsonObject) -> str:
    """Give the plain text of a saved part, as reading it gave it."""
    match kind:
        case "table":
            rows = [*map(_saved, _saved(body["rows"]))]
            table = table_part(_saved(body["columns"]), rows, ())
            return table.words
        case "chart":
            return chart_words(body)
        case "diagram":
            return diagram_words(body)
        case "code":
            return str(body["text"])
        case "rule":
            return ""
        case _:
            return plain(saved_runs(body["runs"]))


def _saved(value: JsonValue) -> list[JsonValue]:
    return [*value] if isinstance(value, list | tuple) else []
