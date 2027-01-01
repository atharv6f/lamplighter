"""The words of a part as runs: pieces of text, each with its marks.

Runs are what is saved. So only this package reads Markdown, and the page in
the app and the Word file are both made from runs, which can't be read in two
ways.
"""

import re
from collections.abc import Sequence
from typing import cast
from urllib.parse import quote, unquote

from markdown_it.token import Token

from lamplighter.core.sheet_numbers import NUMBER, is_part_id
from lamplighter.ports import JsonObject, JsonValue

# A run is its text and the marks that are on it: `bold`, `italic`, `strike`
# and `code` are True, and `link` is an address. `number` is a number of a sheet in
# another tab, whose words the text follows. A new line inside a part is a line end
# in the text of a run.
type Run = dict[str, JsonValue]

_MARKS = {"strong": "bold", "em": "italic", "s": "strike"}
_TYPED_MARKS = ("bold", "italic", "strike", "code")
# Models write this in the cells of a table, where a real line end can't be.
_LINE_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
_ENDS = " \t\n"
_SHEET = "sheet:"
# What Markdown would read in an address as something else than the letters it is.
_NOT_ITSELF = re.compile(r"[<>\\]|%(?=[0-9a-fA-F]{2})|&(?=#?\w+;)")
_ADDRESS = re.compile(r"(?:https?://|mailto:)[^\s<>]+", re.IGNORECASE)


def runs_of(tokens: Sequence[Token]) -> list[Run]:
    """Give the runs of one inline token's children."""
    runs: list[Run] = []
    marks: Run = {}
    for token in tokens:
        name = token.type.removesuffix("_open").removesuffix("_close")
        if name in _MARKS:
            marks = _switched(marks, _MARKS[name], token.nesting == 1)
        elif token.type == "link_open":
            marks = _linked(marks, str(token.attrs.get("href", "")))
        elif token.type == "link_close":
            marks = _switched(_switched(marks, "link", on=False), NUMBER, on=False)
        else:
            text, more = _text_of(token)
            runs.append({"text": text, **marks, **more})
    return _with_no_open_end([with_bare_line_ends(run) for run in tidy(runs)])


def with_bare_line_ends(run: Run) -> Run:
    """Give the run without the spaces beside a line end, which Markdown drops."""
    if "code" in run:
        return run
    return {**run, "text": joined_pieces(str(run["text"]).split("\n"), "\n", " \t")}


def joined_pieces(
    pieces: Sequence[str], between: str, spaces: str | None = None
) -> str:
    """Join pieces of a text without the spaces where two of them meet.

    A pattern that looks for the spaces takes hours on a long row of them.
    """
    last = len(pieces) - 1
    left = (each.lstrip(spaces) if at else each for at, each in enumerate(pieces))
    return between.join(
        each.rstrip(spaces) if at < last else each for at, each in enumerate(left)
    )


def _with_no_open_end(runs: list[Run]) -> list[Run]:
    # Markdown has no line end at the start or the end of a text.
    if runs and "code" not in runs[0]:
        runs[0] = {**runs[0], "text": str(runs[0]["text"]).lstrip(_ENDS)}
    while runs and "code" not in runs[-1]:
        runs[-1] = {**runs[-1], "text": str(runs[-1]["text"]).rstrip(_ENDS)}
        if runs[-1]["text"]:
            break
        runs.pop()
    return tidy(runs)


def _switched(marks: Run, name: str, on: bool) -> Run:
    left = {key: value for key, value in marks.items() if key != name}
    return {**left, name: True} if on else left


def _linked(marks: Run, address: str) -> Run:
    # Only addresses a browser or a mail program opens. Any other link, such
    # as one to a file, keeps its words and leads nowhere.
    if address.lower().startswith(_SHEET):
        # A name may have spaces and other letters, which an address writes as %20.
        return {**marks, NUMBER: unquote(address[len(_SHEET) :]).strip()}
    if _ADDRESS.fullmatch(address) is None:
        return marks
    return {**marks, "link": address}


def _text_of(token: Token) -> tuple[str, Run]:
    match token.type:
        case "softbreak":
            return " ", {}
        case "hardbreak":
            return "\n", {}
        case "code_inline":
            return token.content, {"code": True}
        case "text_special":
            return token.content, {}
        case _:
            # A picture gives the words that stand in for it.
            return joined_pieces(_LINE_BREAK.split(token.content), "\n"), {}


def tidy(runs: Sequence[Run]) -> list[Run]:
    """Give the same words with no empty run, and no two beside each other alike."""
    found: list[Run] = []
    for run in runs:
        if not run["text"]:
            continue
        if found and _marks(found[-1]) == _marks(run):
            text = f"{found[-1]['text']}{run['text']}"
            found[-1] = {**found[-1], "text": text}
        else:
            found.append(run)
    return found


def _marks(run: Run) -> Run:
    return {name: value for name, value in run.items() if name != "text"}


def joined(first: Sequence[Run], then: Sequence[Run], between: str) -> list[Run]:
    """Give the runs of two pieces of text one after the other."""
    if not first or not then:
        return list(first or then)
    return tidy([*first, {"text": between}, *then])


def plain(runs: Sequence[JsonObject]) -> str:
    """Give the words alone."""
    return "".join(str(run["text"]) for run in runs)


def clean_runs(runs: Sequence[JsonObject]) -> list[Run]:
    """Give typed runs with only the marks there are, as reading gives them."""
    found: list[Run] = []
    for run in runs:
        marks: Run = {name: True for name in _TYPED_MARKS if run.get(name) is True}
        marks = _linked(marks, str(run.get("link") or ""))
        if is_part_id(str(run.get(NUMBER))):
            marks[NUMBER] = run[NUMBER]
        found.append(with_bare_line_ends({"text": str(run["text"]), **marks}))
    return _with_no_open_end(tidy(found))


def saved_runs(value: JsonValue) -> list[Run]:
    """Give the runs a saved body holds."""
    if not isinstance(value, list | tuple):
        raise ValueError("a part's text is a list of runs")
    return [dict(cast(JsonObject, each)) for each in value]


_SPECIAL = re.compile(r"([\\`*_{}\[\]<>~|#+\-.!()&])")
_SIGNS = {"bold": "**", "italic": "*", "strike": "~~"}


def markdown(runs: Sequence[Run], escaped: bool) -> str:
    """Give the runs as Markdown. `escaped` keeps every mark in a text a plain one.

    Without it the text is as a person would write it, which is right when it
    reads back as the same runs.
    """
    return _spans(runs, escaped, ()).replace("\n", "\\\n")


def _spans(runs: Sequence[Run], escaped: bool, open_marks: Sequence[str]) -> str:
    # The mark that reaches furthest is written first, with the others inside
    # it, so a bold line with one word in italics is one bold line.
    found: list[str] = []
    at = 0
    while at < len(runs):
        reach = {
            name: _reach(runs, at, name)
            for name in (*_SIGNS, "link", NUMBER)
            if name in runs[at] and name not in open_marks
        }
        if not reach:
            found.append(_words(runs[at], escaped))
            at += 1
            continue
        name = max(reach, key=lambda each: reach[each])
        inside = _spans(runs[at : reach[name]], escaped, (*open_marks, name))
        found.append(_marked(inside, name, runs[at]))
        at = reach[name]
    return "".join(found)


def _reach(runs: Sequence[Run], at: int, name: str) -> int:
    end = at
    while end < len(runs) and runs[end].get(name) == runs[at][name]:
        end += 1
    return end


def _marked(inside: str, name: str, run: Run) -> str:
    # A mark must touch a word, so the spaces beside it go outside.
    core = inside.strip()
    if not core:
        return inside
    before, _, after = inside.partition(core)
    if name == NUMBER:
        called = _NOT_ITSELF.sub(lambda found: quote(found[0]), str(run[NUMBER]))
        return f"{before}[{core}](<{_SHEET}{called}>){after}"
    if name == "link":
        link = str(run["link"])
        address = f"<{link}>" if "(" in link or ")" in link else link
        return f"{before}[{core}]({address}){after}"
    return f"{before}{_SIGNS[name]}{core}{_SIGNS[name]}{after}"


def _words(run: Run, escaped: bool) -> str:
    text = str(run["text"])
    if run.get("code") is True:
        return _coded(text)
    return _SPECIAL.sub(r"\\\1", text) if escaped else text


def _coded(text: str) -> str:
    # The fence is longer than any run of backticks inside.
    most = max((len(each) for each in re.findall("`+", text)), default=0)
    fence = "`" * (most + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"
