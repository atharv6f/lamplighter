"""Reads the text of a page: the sheet it names, its words, and what can't work."""

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from lamplighter.adapters.page_form.saved_columns import saved_columns

# The name of the meta tag that says which sheet the page's rows are in.
ROWS_TAG = "rows"

# An address in one of these is loaded by the browser as soon as it is there.
_LOADED = frozenset(
    {"src", "srcset", "href", "data", "poster", "background", "action", "formaction"}
)
# What is written in the page itself, or a place in it.
_INSIDE = re.compile(r"\s*(#|data:|javascript:|$)", re.IGNORECASE)
_ADDRESS_IN_STYLE = re.compile(
    r"""(?:url\(\s*["']?|@import\s+["'])(?:https?:)?//""", re.IGNORECASE
)
# A function of the page's own may have one of these names. Then `function` or a
# dot stands before it, or its body after it.
_MISSING = re.compile(
    r"(?<![\w$.])(?<!function )(?:window\.)?"
    r"(?:(fetch|alert|confirm|prompt)\s*\((?![^()]*\)\s*\{)"
    r"|new (XMLHttpRequest|WebSocket|EventSource)\b"
    r"|(localStorage|sessionStorage|indexedDB)\s*[.\[])"
)
_ASKED = re.compile(
    r"\blamplighter\s*\.\s*(rows|save|add|remove|behind)\s*\("
    # An element comes first in `behind`, which may be found right there.
    r"\s*(?:(?<=behind\()(?:[^,()\n]|\([^()\n]*\))*,\s*)?"
    r"(?:([\"'`])([^\"'`$\n]*)\2)?"
)
# The time now, whose text gives the day in UTC and not the user's.
_NOW = r"new Date\(\s*(?:Date\.now\(\)\s*)?\)"
_NOW_AS_TEXT = re.compile(_NOW + r"\s*\.\s*toISOString\b")
_AS_TEXT = re.compile(r"(?<![\w$.])([\w$]+)\s*\.\s*toISOString\b")
_DATE_NAMED = re.compile(rf"(?<![\w$.])([\w$]+)\s*=\s*(?:({_NOW})(?!\s*\.)|new Date\()")
_COMMENT = re.compile(r"\s*(?://|/?\*)")
_NOT_READ = frozenset({"script", "style", "template", "title"})

_ANSWERS = {
    "alert": "shows nothing here. Write it on the page.",
    "confirm": "asks nothing here. Ask on the page.",
    "prompt": "asks nothing here. Put a field on the page.",
}
_REACHES = "reaches nothing here. A page works with what is in it and its rows."
_OTHER_DAY = "toISOString() gives the day in UTC. Use lamplighter.today."
_KEEPS = (
    "keeps nothing here. Make a sheet for the rows, then change this page to use it."
)


@dataclass(frozen=True, slots=True)
class AskedTable:
    """A table the page's script asks for by its name, and the line it does so on.

    `columns` are those it saves there, as far as they are written out.
    """

    line: int
    name: str
    columns: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PageText:
    """What the text of a page says.

    `named` holds what each meta tag for rows says, which should be one
    sheet's id. `asks` says whether the script asks for rows at all, also by a
    name that is worked out. `wrong` is what can't work, in sentences.
    """

    elements: int
    title: str
    words: str
    named: tuple[str, ...]
    asks: bool
    tables: tuple[AskedTable, ...]
    wrong: tuple[str, ...]


def read_page(html: str) -> PageText:
    """Give what the text of a page says. It takes any text and never raises."""
    reader = _Reader()
    reader.feed(html)
    reader.close()
    return PageText(
        elements=reader.elements,
        title=" ".join("".join(reader.title).split()),
        words=" ".join(" ".join(reader.words).split()),
        named=tuple(reader.named),
        asks=reader.asks,
        tables=tuple(reader.tables),
        wrong=tuple(reader.wrong),
    )


@dataclass
class _Found:
    elements: int = 0
    title: list[str] = field(default_factory=list[str])
    words: list[str] = field(default_factory=list[str])
    named: list[str] = field(default_factory=list[str])
    asks: bool = False
    tables: list[AskedTable] = field(default_factory=list[AskedTable])
    wrong: list[str] = field(default_factory=list[str])


class _Reader(HTMLParser, _Found):
    def __init__(self) -> None:
        HTMLParser.__init__(self, convert_charrefs=True)
        _Found.__init__(self)
        self._inside: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.elements += 1
        line = self.getpos()[0]
        said = {name: value or "" for name, value in attrs}
        if tag == "meta" and said.get("name", "").strip().casefold() == ROWS_TAG:
            self.named.append(said.get("content", "").strip())
        self._look_at_addresses(tag, said, line)
        if _ADDRESS_IN_STYLE.search(said.get("style", "")):
            self._add(line, _FROM_ADDRESS)
        for name, value in said.items():
            if name.startswith("on"):
                self._look_at_script(value, line)
        if tag in _NOT_READ:
            self._inside.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # `<path/>`, and `<script/>` too, which a browser takes for a start.
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag in self._inside:
            self._inside.remove(tag)

    def handle_data(self, data: str) -> None:
        line = self.getpos()[0]
        if "script" in self._inside:
            self._look_at_script(data, line)
        elif "style" in self._inside:
            for number, text in enumerate(data.split("\n"), start=line):
                if _ADDRESS_IN_STYLE.search(text):
                    self._add(number, _FROM_ADDRESS)
        elif "title" in self._inside:
            self.title.append(data)
        elif not self._inside:
            self.words.append(data)

    def _look_at_addresses(self, tag: str, said: dict[str, str], line: int) -> None:
        for name in _LOADED & {each.removeprefix("xlink:") for each in said}:
            value = said.get(name, said.get(f"xlink:{name}", ""))
            if _INSIDE.match(value):
                continue
            self._add(line, _OPENS_NOTHING if tag in ("a", "area") else _FROM_ADDRESS)

    def _look_at_script(self, script: str, first: int) -> None:
        now = _names_of_now(script)
        after = 0
        for number, text in enumerate(script.split("\n"), start=first):
            before, after = after, after + len(text) + 1
            if _COMMENT.match(text):
                continue
            if _NOW_AS_TEXT.search(text) or any(
                name in now for name in _AS_TEXT.findall(text)
            ):
                self._add(number, _OTHER_DAY)
            for found in _MISSING.finditer(text):
                self._add(number, _missing(found))
            for found in _ASKED.finditer(text):
                self.asks = True
                if found[3] is None:
                    continue
                saves = found[1] in ("save", "add")
                columns = saved_columns(script, before + found.end()) if saves else ()
                self.tables.append(AskedTable(number, found[3], columns))

    def _add(self, line: int, what: str) -> None:
        self.wrong.append(f"Line {line}: {what}")


_FROM_ADDRESS = "loads something from an address, and a page can't. Put it in the page."
_OPENS_NOTHING = "a pressed link opens nothing here. Write the address as text."


def _names_of_now(script: str) -> frozenset[str]:
    """Give the names that hold the time now wherever they are given a date."""
    named = _DATE_NAMED.findall(script)
    others = {name for name, now in named if not now}
    return frozenset(name for name, now in named if now) - others


def _missing(found: re.Match[str]) -> str:
    called, made, kept = found.groups()
    if kept is not None:
        return f"{kept} {_KEEPS}"
    if made is not None:
        return f"{made} {_REACHES}"
    return f"{called}() {_ANSWERS.get(called, _REACHES)}"
