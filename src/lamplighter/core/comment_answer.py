"""Takes the text of an artifact out of what a helper answers you. Pure.

A small model may write the new board or slide in its answer too, as JSON or
HTML. That is for `change` and says nothing to you. Every word around it stays,
since it may be a warning.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.ports import ArtifactType

# None of these may start a long match at every character of a long run, such as
# blank lines: the service does nothing else while it reads an answer.
_FENCED = re.compile(r"```.*?(?:```|\Z)", re.DOTALL)
# A fence with what is said of its language, and the one that closes it.
_FENCE = re.compile(r"\A```[^\n{\[<]*|```\Z")
_JSON_BEGINS = re.compile(r"[{\[]\s*[\"{\[]")
_TAG = re.compile(r"<(!doctype|[a-z][\w-]*)\b[^<>]*>", re.IGNORECASE)
# A tag of these is no mere mention of one, also when its end is missing.
_HOLDS_MUCH = ("!doctype", "html", "body", "style", "section", "div")


@dataclass(frozen=True, slots=True)
class PlainAnswer:
    """An answer without the artifact's text, and each such text it held."""

    words: str
    texts: tuple[str, ...]


def plain_answer(words: str, kind: ArtifactType) -> PlainAnswer:
    """Take JSON of a sheet or board, or HTML of a page or deck, out of an answer.

    A document's text is plain words, and a line of code in an answer about one
    is meant for you, so nothing is taken out there.
    """
    if kind in ("sheet", "whiteboard"):
        return _taken_apart(words, _json_at)
    if kind in ("page", "slides"):
        return _taken_apart(words, _html_at)
    return PlainAnswer(words, ())


def _taken_apart(
    words: str, block_at: Callable[[str], tuple[int, int] | None]
) -> PlainAnswer:
    kept: list[str] = []
    texts: list[str] = []

    def keep(text: str) -> None:
        # What is left of the quote marks around a block, and a colon that led to it.
        text = text.strip().strip("`").strip()
        if text:
            kept.append(text)

    found = block_at(words)
    if found is None:
        return PlainAnswer(words, ())
    while found is not None:
        start, end = found
        before = words[:start].rstrip().rstrip("`").rstrip()
        keep(f"{before[:-1]}." if before.endswith(":") else before)
        texts.append(_FENCE.sub("", words[start:end]).strip())
        words = words[end:]
        found = block_at(words)
    keep(words)
    return PlainAnswer("\n".join(kept), tuple(texts))


def _json_at(words: str) -> tuple[int, int] | None:
    fenced = next(
        (each for each in _FENCED.finditer(words) if _JSON_BEGINS.search(each[0])), None
    )
    bare = _bare_json_at(words[: fenced.start()] if fenced else words)
    return bare or (fenced.span() if fenced else None)


def _bare_json_at(words: str) -> tuple[int, int] | None:
    place = 0
    while (begins := _JSON_BEGINS.search(words, place)) is not None:
        start = begins.start()
        try:
            value, place = json.JSONDecoder().raw_decode(words, start)
        except (ValueError, RecursionError):
            # Written wrong or cut short, which is why it was never put in.
            last = max(words.rfind("}"), words.rfind("]"))
            return start, last + 1 if last > start else len(words)
        # A list of plain values, such as ["Rent", "Food"], is an answer's own.
        if isinstance(value, dict) or "{" in words[start:place]:
            return start, place
    return None


def _html_at(words: str) -> tuple[int, int] | None:
    fenced = _FENCED.search(words)
    bare = _bare_html_at(words[: fenced.start()] if fenced else words)
    return bare or (fenced.span() if fenced else None)


def _bare_html_at(words: str) -> tuple[int, int] | None:
    # An element to its last end. A tag that is only named, as in "<h1> holds the
    # title", has none. Each name is looked for once, however often it stands there.
    low = words.lower()
    ends: dict[str, int] = {}
    for tag in _TAG.finditer(words):
        name = tag[1].lower()
        if name in _HOLDS_MUCH:
            return tag.start(), words.rfind(">") + 1
        if name not in ends:
            ends[name] = low.rfind(f"</{name}>")
        if ends[name] > tag.start():
            return tag.start(), ends[name] + len(name) + 3
    return None
