"""Writes the parts of a document as Markdown that reads back as the same parts."""

import re
from collections.abc import Callable, Sequence
from typing import cast

from lamplighter.adapters.markdown_documents.charts import chart_text
from lamplighter.adapters.markdown_documents.diagrams import diagram_text
from lamplighter.adapters.markdown_documents.reading import (
    CHART,
    CODE,
    DIAGRAM,
    ITEM,
    RULE,
    item_depth,
    read_parts,
)
from lamplighter.adapters.markdown_documents.runs import (
    Run,
    clean_runs,
    markdown,
    plain,
    saved_runs,
    tidy,
)
from lamplighter.core.sheet_numbers import NUMBER
from lamplighter.ports import ArtifactPart, JsonObject, JsonValue, Unreadable

_LINES = {"left": ":--", "right": "--:", "center": ":-:"}
# How far an item is set in under a bullet or a number of up to two digits.
_INSET = 4
# Markdown reads no longer number as one of a list.
_MOST_NUMBER = 999_999_999
# The marks that go, one set after another, when not all can be written.
_LOSABLE = ("bold", "italic", "strike", "code", "link", NUMBER)


def write_parts(parts: Sequence[ArtifactPart]) -> list[str]:
    """Give the text of each part, in their order.

    An item's text is set in as deep as it is under the first level that is
    here, so a list's lower part can be read and written by itself.
    """
    base = min((_depth(part) for part in parts if part.kind == ITEM), default=0)
    counts: dict[int, int] = {}
    # How far the items under an item of each depth are set in.
    insets: dict[int, int] = {}
    texts: list[str] = []
    for part in parts:
        if part.kind != ITEM:
            counts.clear()
            texts.append(_plainest(part))
            continue
        depth = _depth(part)
        for deeper in [each for each in counts if each > depth]:
            del counts[deeper]
        start = part.settings.get("start")
        number = start if isinstance(start, int) else counts.get(depth, 0) + 1
        counts[depth] = number if part.settings["mark"] == "number" else 0
        mark = _mark(part, min(number, _MOST_NUMBER))
        inset = sum(insets.get(each, _INSET) for each in range(base, depth))
        insets[depth] = max(_INSET, len(mark) + 1)
        texts.append(_item(part, mark, inset))
    return texts


def together(parts: Sequence[ArtifactPart], texts: Sequence[str]) -> str:
    """Give the parts' texts as one text, with a list's items close together."""
    found: list[str] = []
    for at, text in enumerate(texts):
        if at:
            both = parts[at].kind == ITEM and parts[at - 1].kind == ITEM
            found.append("\n" if both else "\n\n")
        found.append(text)
    return "".join(found)


def _depth(part: ArtifactPart) -> int:
    return item_depth(part.settings)


def _plainest(part: ArtifactPart) -> str:
    """Give the text as a person would write it, if it reads back as the part.

    Text that would turn into something else, such as a line that starts with
    a number and a dot, gets each of its marks escaped.
    """
    text = _block(part, escaped=False)
    if part.kind in (CODE, CHART, DIAGRAM, RULE) or _reads_back(
        text, part.kind, part.body
    ):
        return text
    return _block(part, escaped=True)


def _reads_back(text: str, kind: str, body: JsonObject) -> bool:
    read = read_parts(text)
    if isinstance(read, Unreadable) or len(read) != 1:
        return False
    return read[0].kind == kind and read[0].body == body


def _mark(part: ArtifactPart, number: int) -> str:
    return f"{number}." if part.settings["mark"] == "number" else "-"


def _item(part: ArtifactPart, mark: str, inset: int) -> str:
    box = ""
    if part.settings["mark"] == "box":
        box = "[x] " if part.body.get("done") is True else "[ ] "
    lines = " " * (inset + len(mark) + 1)
    for escaped in (False, True):
        text = _text(part, escaped)
        line = f"{mark} {box}{text}".rstrip()
        if escaped or _reads_back(line, ITEM, part.body):
            return (" " * inset + line).replace("\n", "\n" + lines)
    raise ValueError("the escaped text is given above")


def _block(part: ArtifactPart, escaped: bool) -> str:
    match part.kind:
        case "heading":
            line = "#" * int(cast(int, part.settings["level"]))
            return f"{line} {_text(part, escaped)}"
        case "note":
            return _quoted("[!NOTE]\n" + _text(part, escaped))
        case "quote":
            return _quoted(_text(part, escaped))
        case "table":
            return _table(part, escaped)
        case "chart":
            broken = part.body.get("broken")
            text = broken if isinstance(broken, str) else chart_text(part.body)
            return _fenced(text, "chart")
        case "diagram":
            broken = part.body.get("broken")
            text = broken if isinstance(broken, str) else diagram_text(part.body)
            return _fenced(text, "diagram")
        case "code":
            return _fenced(str(part.body["text"]), str(part.body.get("language", "")))
        case "rule":
            return "---"
        case _:
            return _text(part, escaped)


def _text(part: ArtifactPart, escaped: bool) -> str:
    return _words(saved_runs(part.body["runs"]), escaped)


def _words(runs: Sequence[Run], escaped: bool) -> str:
    return _escaped(runs, str) if escaped else markdown(runs, escaped=False)


def _escaped(runs: Sequence[Run], block: Callable[[str], str]) -> str:
    """Give the runs with every sign in their words escaped.

    Markdown can't put every mark everywhere: "see**(a)**" isn't bold. A model
    or you never leave such a mark on a saved part, but a file from elsewhere
    has them. The words matter more than the marks on them, so those go.
    `block` gives the text as it stands in its part, where it is read back.
    """
    text = markdown(runs, escaped=True)
    said = plain(clean_runs(runs))
    for mark in _LOSABLE:
        read = read_parts(block(text))
        if not isinstance(read, Unreadable) and [each.words for each in read] == [said]:
            break
        runs = [{name: run[name] for name in run if name != mark} for run in runs]
        text = markdown(tidy(runs), escaped=True)
    return text


def _quoted(text: str) -> str:
    return "> " + text.replace("\n", "\n> ")


def _fenced(text: str, language: str) -> str:
    # The fence is longer than any inside the text.
    inside = re.findall(r"^[ \t]*(`{3,})", text, re.MULTILINE)
    fence = "`" * max(3, *(len(each) + 1 for each in inside), 3)
    return f"{fence}{language}\n{text}\n{fence}"


def _table(part: ArtifactPart, escaped: bool) -> str:
    align = cast(Sequence[JsonValue], part.settings.get("align", ()))
    columns = cast(Sequence[JsonValue], part.body["columns"])
    lines = [_LINES.get(str(each), "---") for each in align]
    lines += ["---"] * (len(columns) - len(lines))
    rows = [_row(columns, escaped), "| " + " | ".join(lines) + " |"]
    for row in cast(Sequence[JsonValue], part.body["rows"]):
        rows.append(_row(cast(Sequence[JsonValue], row), escaped))
    return "\n".join(rows)


def _row(cells: Sequence[JsonValue], escaped: bool) -> str:
    return "| " + " | ".join(_cell(saved_runs(cell), escaped) for cell in cells) + " |"


def _cell(runs: Sequence[Run], escaped: bool) -> str:
    if not escaped or not runs:
        return _in_row(markdown(runs, escaped=False))
    return _in_row(_escaped(runs, lambda text: f"| {_in_row(text)} |\n| --- |"))


def _in_row(text: str) -> str:
    # A bar would end the cell, and a cell can hold no real line end.
    return re.sub(r"(?<!\\)\|", r"\\|", text.replace("\\\n", "<br>"))
