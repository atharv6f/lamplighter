"""Finds letters of another script that a model let slip into your text. Pure."""

import json
import unicodedata
from collections.abc import Sequence

from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.ports import USER_MESSAGE, Event, JsonValue

STRANGE_LETTERS = (
    'It holds "{letters}", in letters that nobody in this chat uses. Write that part in'
    " the person's own language and send it again."
)


def strange_letters(written: JsonValue, events: Sequence[Event]) -> str | None:
    """Give the first letters of a script that nothing said or read in the chat has.

    Some local models end a sentence with a word of another language. One who writes
    in that language, or has email in it, has its letters in the chat already.
    """
    read = (
        str(event.payload.get("text"))
        for event in events
        # What turned the letters back quotes them, so an error makes none known.
        if event.type in (USER_MESSAGE, TOOL_RESULT)
        and event.payload.get("is_error") is not True
    )
    known = {"LATIN"}.union(*(_scripts(text) for text in read))
    found = ""
    for letter in json.dumps(written, ensure_ascii=False):
        if letter.isalpha() and _script(letter) not in known:
            found += letter
        elif found:
            break
    return found or None


def _scripts(text: str) -> set[str]:
    return {_script(letter) for letter in set(text) if letter.isalpha()}


def _script(letter: str) -> str:
    # "CYRILLIC SMALL LETTER A" and "CJK UNIFIED IDEOGRAPH-9493" begin with it.
    return unicodedata.name(letter, "").partition(" ")[0]
