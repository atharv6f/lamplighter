"""Works out how many tokens a request holds, without asking any server. Pure.

Every number is a whole number. A rate is a pair, tokens over bytes, so it
is never rounded, and a count is rounded up only at its end.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import MODEL_REQUEST, MODEL_RESPONSE
from lamplighter.core.saved_facts import input_tokens
from lamplighter.ports import (
    Event,
    Message,
    Part,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    ToolSpec,
    saved_json,
)

# Each request type, with the reply type whose `cause` names it.
_ASKED_AND_ANSWERED = {MODEL_RESPONSE: MODEL_REQUEST}


@dataclass(frozen=True, slots=True)
class Rate:
    """So many tokens for so many bytes."""

    tokens: int
    bytes: int


@dataclass(frozen=True, slots=True)
class Anchor:
    """A request of the session whose size the provider counted.

    `size_bytes` is its size as `front_bytes` and `messages_bytes` give it,
    and `tokens` the three input counts of its reply added up.
    """

    size_bytes: int
    tokens: int


def fixed_rate(bytes_per_token: int) -> Rate:
    """Give the rate of one token for every `bytes_per_token` bytes."""
    return Rate(1, bytes_per_token)


def tokens_at(rate: Rate, size_bytes: int) -> int:
    """Give the tokens of so many bytes at a rate, rounded up."""
    return -(-size_bytes * rate.tokens // rate.bytes)


def front_bytes(tools: Sequence[ToolSpec], system: Sequence[str]) -> int:
    """Give the size of a request's tools and system texts, in bytes.

    A tool counts its name, its description and its argument schema as
    saved JSON, and a system text its UTF-8.
    """
    size = sum(_utf8(text) for text in system)
    for tool in tools:
        schema = saved_json(tool.arguments_schema)
        size += _utf8(tool.name) + _utf8(tool.description) + _utf8(schema)
    return size


def messages_bytes(messages: Sequence[Message]) -> int:
    """Give the size of the parts of some messages, in bytes."""
    return sum(part_bytes(part) for message in messages for part in message.parts)


def part_bytes(part: Part) -> int:
    """Give the size of one part: the UTF-8 of each text it holds.

    A tool call's arguments count as saved JSON, or as their raw text when
    they did not parse, and a reasoning part's opaque value as saved JSON.
    """
    match part:
        case TextPart():
            return _utf8(part.text)
        case ToolResultPart():
            return _utf8(part.text) + _utf8(part.call_id)
        case ToolCallPart():
            arguments = (
                part.raw_arguments or ""
                if part.arguments is None
                else saved_json(part.arguments)
            )
            return _utf8(part.name) + _utf8(part.id) + _utf8(arguments)
        case ReasoningPart():
            return _utf8(part.text) + _utf8(saved_json(part.opaque))


def find_anchor(events: Sequence[Event], model_name: str) -> Anchor | None:
    """Give the session's newest request of this model whose reply has its counts.

    A request is passed over when it has no size, which a request saved
    before sizes were saved does not, or when it names another model,
    because two models' tokenizers count the same text differently. A
    reply is passed over when any of its three input counts is missing.
    """
    asked: dict[str, int] = {}
    found: Anchor | None = None
    for event in events:
        if event.type in _ASKED_AND_ANSWERED.values():
            size = event.payload.get("size_bytes")
            named = event.payload.get("model_name") == model_name
            if named and type(size) is int and size >= 1:
                asked[event.event_id] = size
        elif event.type in _ASKED_AND_ANSWERED and event.cause in asked:
            tokens = input_tokens(event.payload)
            if tokens is not None:
                found = Anchor(asked[event.cause], tokens)
    return found


def estimate(size_bytes: int, anchor: Anchor | None, fixed: Rate) -> int:
    """Give the tokens of a request of `size_bytes`, on the safe side.

    With no anchor, every byte is at the fixed rate. A request at least as
    large as the anchor is the anchor's count, plus its new bytes at the
    session's rate or the fixed rate, whichever gives more. A smaller one,
    which follows a reduction, is at the session's rate and a tenth more.
    """
    if anchor is None:
        return tokens_at(fixed, size_bytes)
    session = Rate(anchor.tokens, anchor.size_bytes)
    if size_bytes >= anchor.size_bytes:
        new = size_bytes - anchor.size_bytes
        return anchor.tokens + max(tokens_at(session, new), tokens_at(fixed, new))
    return tokens_at(Rate(anchor.tokens * 11, anchor.size_bytes * 10), size_bytes)


def _utf8(text: str) -> int:
    return len(text.encode("utf-8"))
