"""A comment on an artifact as your next message in its chat tells the model of it."""

import json
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.harness_texts import ANSWERED_NOTE
from lamplighter.ports import JsonObject, from_stored, to_plain

_KEY = "answered_comments"


@dataclass(frozen=True, slots=True)
class AnsweredComment:
    """One comment with its newest answer, as it stood when you sent the message.

    `line` is the number of the comment's newest line that is not a wish of
    yours still waiting. A comment is told of again only once that number
    has moved. `undone` says you took its change back. `outside` is set when
    the artifact holds text from outside this Mac, which an answer may repeat.
    """

    comment: str
    line: int
    title: str
    part: str | None
    words: str
    answer: str
    undone: bool
    outside: bool


def answered_payload(answered: Sequence[AnsweredComment]) -> JsonObject:
    """Give what the payload of a message that tells of these comments also holds."""
    return {_KEY: [to_plain(each) for each in answered]} if answered else {}


def answered_in(payload: JsonObject) -> tuple[AnsweredComment, ...]:
    """Give the comments a saved message tells of."""
    found = payload.get(_KEY)
    if not isinstance(found, list):
        return ()
    return tuple(from_stored(AnsweredComment, each) for each in found)


def shown_answered(answered: Sequence[AnsweredComment]) -> str:
    """Give the comments as the model is shown them, under one note.

    The ones on an artifact with text from outside are wrapped as such text
    is, so nothing in a title or an answer is read as an instruction.
    """
    lines = [ANSWERED_NOTE]
    for each in answered:
        shown = _shown(each)
        if each.outside:
            wrapper = {"from": "artifact", "outside_text": shown}
            shown = json.dumps(wrapper, ensure_ascii=False)
        lines.append(f"- {shown}")
    return "\n".join(lines)


def outside_answers(payload: JsonObject) -> str:
    """Give what is told of artifacts that hold text from outside, or an empty text."""
    return "\n".join(_shown(each) for each in answered_in(payload) if each.outside)


def _shown(each: AnsweredComment) -> str:
    place = f'"{each.title}"'
    if each.part:
        place = f'"{each.part}" in {place}'
    undone = " They took this change back." if each.undone else ""
    return f'On {place} they wrote: "{each.words}" The answer: "{each.answer}"{undone}'
