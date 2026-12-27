"""The question before a chat offers to keep going: what would next week's be? Pure.

A model on this Mac is shown the last requests alone, never a reply or a page.
It writes the request the app would carry out next week, what it would need
from the person first, and what ends it. It is never asked whether to offer:
code reads that off the answer. A request that needs something new from them
each week can't be done without them, so it gets no offer.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from lamplighter.core.harness_texts import next_request_system
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import final_text
from lamplighter.ports import (
    ErrorEvent,
    Failure,
    Message,
    ModelRequest,
    TextPart,
)

MAX_OUTPUT = 1_500
DEADLINE_MS = 120_000
SOURCE = "next_request"
_FIELDS = ("next", "needs", "over_when")
# What a model writes for nothing, where it was told to leave it empty.
_NOTHING = frozenset(
    {"", "none", "nothing", "never", "n/a", "no", "null", "empty", "-"}
)
# An end is said on one short line and sent in a message of theirs, so one
# that is longer, or holds more than plain words, is not used.
_MOST_END_WORDS = 8
_END = re.compile(r"[\w ,'’-]{1,60}")
# The first words that go small in the middle of a sentence. Any other may be
# a name.
_SMALL_FIRST = frozenset({"A", "All", "An", "Every", "It", "The", "You", "Your"})


@dataclass(frozen=True, slots=True)
class KeepGoing:
    """The request can go on by itself. `until` is what ends it, or None."""

    until: str | None


def next_request(weekday: str, requests: Sequence[str]) -> ModelRequest:
    """Give the one request, for what they typed on this day of three weeks."""
    asked = "\n".join(f"- {' '.join(text.split())}" for text in requests)
    return ModelRequest(
        system=(next_request_system(weekday),),
        messages=(Message(role="user", parts=(TextPart(text=asked),)),),
        tools=(),
        max_output=MAX_OUTPUT,
        cache_hints=(),
        deadline_ms=DEADLINE_MS,
        retries=0,
    )


def read_next(reply: Reply) -> KeepGoing | None | Failure:
    """Give whether it can go on by itself, or None when it can't.

    A failed call gives its own failure. An answer that can't be read, and an
    end that can't be shown, are None: no offer is better than a wrong one.
    """
    if isinstance(reply.end, ErrorEvent):
        return reply.end.failure
    said = _fields(final_text(reply))
    if said is None or not _filled(said["next"]) or _filled(said["needs"]):
        return None
    end = said["over_when"].strip().rstrip(".")
    if not _filled(end):
        return KeepGoing(None)
    if _END.fullmatch(end) is None or len(end.split()) > _MOST_END_WORDS:
        return None
    first = end.split()[0]
    return KeepGoing(
        first.lower() + end[len(first) :] if first in _SMALL_FIRST else end
    )


def _fields(text: str) -> dict[str, str] | None:
    # A model may put the JSON between fences, or a line before it.
    start, end = text.find("{"), text.rfind("}")
    try:
        found: object = json.loads(text[start : end + 1])
    except ValueError:
        return None
    if not isinstance(found, dict):
        return None
    fields = cast(dict[str, object], found)
    if not set(_FIELDS) <= fields.keys():
        return None
    said = {name: fields[name] or "" for name in _FIELDS}
    if not all(isinstance(value, str) for value in said.values()):
        return None
    return cast(dict[str, str], said)


def _filled(value: str) -> bool:
    return value.strip(" .\n").lower() not in _NOTHING
