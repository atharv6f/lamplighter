"""Runs the Word program for each file, and checks what it gives back."""

import asyncio
import re
import signal
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters.own_process import ProcessEnd, run_own
from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    list_or_empty,
    parse_object,
    text_in,
    whole_in,
)
from lamplighter.ports import (
    MOST_WORD_BYTES,
    MOST_WORD_CHARS,
    NOT_TEXT,
    PART_BOOKMARK,
    Failure,
    FailureKind,
    JsonObject,
    JsonValue,
    PartDraft,
    ReadWordFile,
)

CHILD = Path(__file__).with_name("child.py")

_WORD_SECONDS = 60
# For a program that never got as far as setting its own end.
_PROGRAM_SECONDS = 70
# A file is a zip, and a small one can unpack to more than this Mac holds. Only
# the parts with text in them are unpacked, which take up to 50 times their size
# in memory. The text of 700 pages is about 10 MB.
_MOST_UNPACKED = 40_000_000
_AT_A_TIME = 1
_MOST_OUT = 40_000_000
_REASON_CHARACTERS = 200
_DEEPEST_HEADING = 6
_DEEPEST_ITEM = 5
_WITH_WORDS = ("paragraph", "heading", "quote", "note", "item")
_ITEM_MARKS = ("bullet", "number", "box")
_SIDES = ("", "left", "right", "center")
_RUN_MARKS = ("bold", "italic", "strike", "code")
_SOURCE = "docx_reader"
_PART_MARK = re.compile(PART_BOOKMARK + r"([0-9a-f]{12})")

_MESSAGES: dict[str, tuple[FailureKind, str]] = {
    "too_many_bytes": ("too_large", "This file is over 50 MB."),
    "too_much": ("too_large", "This Word file holds too much to open."),
    "locked": ("denied", "This Word file needs a password."),
    "old": (
        "invalid_input",
        "This is an old kind of Word file. Save it as .docx and add that.",
    ),
    "no_document": ("invalid_input", "This is no Word file."),
    "damaged": ("invalid_input", "This Word file is damaged and can't be opened."),
    "too_slow": ("invalid_input", "This Word file took too long to open."),
}


class DocxReader:
    """Reads each Word file in a program of its own. Satisfies WordReader.

    `wall` is the words that go before the program's command to run it where
    it reaches no network and writes no file. The program gets nothing of this
    process's environment, so there is no key in it to take.
    """

    def __init__(self, wall: Sequence[str]) -> None:
        """Take the wall's words. An empty wall is for tests off a Mac."""
        asked = (_WORD_SECONDS, MOST_WORD_CHARS, _MOST_UNPACKED, PART_BOOKMARK)
        # `-I` keeps the program from importing anything from the folder it is
        # started in or from the owner's own packages.
        self._argv = [*wall, sys.executable, "-I", str(CHILD), *map(str, asked)]
        self._turns = asyncio.Semaphore(_AT_A_TIME)

    async def read(self, data: bytes) -> ReadWordFile | Failure:
        """Run the program on the file, and give the parts it found."""
        if len(data) > MOST_WORD_BYTES:
            return _refused("too_many_bytes")
        async with self._turns:
            ended = await run_own(
                self._argv,
                {},
                _PROGRAM_SECONDS,
                "The Word program",
                source=_SOURCE,
                stdin=data,
                # The wall may close the folder the service itself stands in.
                cwd="/",
                most_out=_MOST_OUT,
            )
        if isinstance(ended, Failure):
            return ended
        # A long answer takes seconds, in which the service does other things.
        return await asyncio.to_thread(_read, ended)


def _read(ended: ProcessEnd) -> ReadWordFile | Failure:
    """Give the text or the problem in what the program wrote."""
    if ended.code == -signal.SIGALRM:
        return _refused("too_slow")
    if ended.code != 0:
        return _broken(ended.error_line())
    # The program opened bytes from outside, so what it says is not taken on
    # trust. `Unreadable` is a ValueError, and JSON made to nest without end
    # ends the parser with the last.
    try:
        told = parse_object(ended.out.decode())
        if "problem" in told:
            return _refused(text_in(told, "problem"))
        left_out = list_or_empty(told["left_out"])
        if not set(NOT_TEXT).issuperset(left_out):
            raise Unreadable("something no Word file holds")
        blocks = [*map(as_object, list_or_empty(told["blocks"]))]
        part_ids = tuple(map(_part_id, blocks))
        return ReadWordFile(tuple(_parts(blocks)), part_ids, tuple(left_out))
    except (ValueError, KeyError, TypeError, RecursionError) as problem:
        return _broken(str(problem))


def _part_id(block: dict[str, Any]) -> str | None:
    """Give the id of the part a bookmark of ours names."""
    mark = block.get("bookmark")
    named = _PART_MARK.fullmatch(mark) if isinstance(mark, str) else None
    return None if named is None else f"p-{named[1]}"


def _parts(blocks: Sequence[dict[str, Any]]) -> Iterator[PartDraft]:
    """Give the parts, with each item at most one level under the one before."""
    deepest = 0
    for block in blocks:
        if text_in(block, "kind") != "item":
            deepest = 0
            yield _part(block)
            continue
        depth = min(max(whole_in(block, "depth"), 0), deepest, _DEEPEST_ITEM)
        yield _item(block, depth)
        deepest = depth + 1


def _part(block: dict[str, Any]) -> PartDraft:
    kind = text_in(block, "kind")
    match kind:
        case "rule":
            return PartDraft(kind)
        case "code":
            text = _text(block, "text")
            return PartDraft(kind, {"text": text, "language": ""}, text)
        case "table":
            return _table(block)
        case "heading":
            level = min(max(whole_in(block, "level"), 1), _DEEPEST_HEADING)
            runs = [{**run, "text": _one_line(run)} for run in _runs(block["runs"])]
            return _worded(kind, runs, {"level": level})
        case _ if kind in _WITH_WORDS:
            return _worded(kind, _runs(block["runs"]), {})
        case _:
            raise Unreadable("a part that is none")


def _item(block: dict[str, Any], depth: int) -> PartDraft:
    mark = text_in(block, "mark")
    if mark not in _ITEM_MARKS:
        raise Unreadable("an item of no list")
    settings: dict[str, JsonValue] = {"mark": mark, "depth": depth}
    if "start" in block:
        settings["start"] = max(whole_in(block, "start"), 0)
    part = _worded("item", _runs(block["runs"]), settings)
    if mark != "box":
        return part
    body = {**part.body, "done": block["done"] is True}
    return PartDraft(part.kind, body, part.words, settings=settings)


def _worded(kind: str, runs: Sequence[JsonObject], settings: JsonObject) -> PartDraft:
    return PartDraft(kind, {"runs": [*runs]}, _plain(runs), settings=settings)


def _table(block: dict[str, Any]) -> PartDraft:
    names = [_runs(cell) for cell in list_or_empty(block["columns"])]
    rows = [
        [_runs(cell) for cell in list_or_empty(row)]
        for row in list_or_empty(block["rows"])
    ]
    align = list_or_empty(block["align"])
    if not names or any(len(line) != len(names) for line in (*rows, align)):
        raise Unreadable("a table with rows of different lengths")
    if any(side not in _SIDES for side in align):
        raise Unreadable("a column that stands nowhere")
    words = "\n".join(" ".join(map(_plain, row)) for row in (names, *rows))
    body = cast(JsonObject, {"columns": names, "rows": rows})
    return PartDraft("table", body, words, settings={"align": align})


def _runs(told: object) -> list[JsonObject]:
    """Give pieces of text with only the marks a document has."""
    runs: list[JsonObject] = []
    for each in map(as_object, list_or_empty(told)):
        run: dict[str, JsonValue] = {"text": _text(each, "text")}
        run |= {name: True for name in _RUN_MARKS if each.get(name) is True}
        if "code" in run:
            # Words of code in a text have no line end.
            run["text"] = _one_line(run)
        if "link" in each:
            run["link"] = _address(_text(each, "link"))
        runs.append(run)
    return runs


def _text(told: dict[str, Any], name: str) -> str:
    text = text_in(told, name)
    # Half a character can't be saved. The error for one is a ValueError.
    text.encode()
    return text


def _address(link: str) -> str:
    if not link.lower().startswith(("https://", "http://", "mailto:")):
        raise Unreadable("a link to no web page")
    return link


def _one_line(run: JsonObject) -> str:
    return str(run["text"]).replace("\n", " ")


def _plain(runs: Sequence[JsonObject]) -> str:
    return "".join(str(run["text"]) for run in runs)


def _refused(problem: str) -> Failure:
    kind, message = _MESSAGES[problem]
    return Failure(kind, "none", message, _SOURCE, detail={"problem": problem})


def _broken(reason: str) -> Failure:
    return Failure(
        "unavailable",
        "none",
        "The Word file couldn't be opened, because the program for it failed.",
        _SOURCE,
        detail={"problem": "program_failed", "reason": reason[:_REASON_CHARACTERS]},
    )
