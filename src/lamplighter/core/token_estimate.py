"""Works out how many tokens a request holds, without asking any server. Pure.

Every number is a whole number. A rate is a pair, tokens over bytes, so it
is never rounded, and a count is rounded up only at its end.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import (
    COMPACTION,
    COMPACTION_REQUEST,
    MODEL_REQUEST,
    MODEL_RESPONSE,
)
from lamplighter.core.saved_facts import input_tokens
from lamplighter.ports import (
    Event,
    ImagePart,
    Message,
    Part,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    ToolSpec,
    image_squares,
    saved_json,
)

# The two kinds of request, and the reply whose `cause` names each.
_REQUESTS = (MODEL_REQUEST, COMPACTION_REQUEST)
_REPLIES = (MODEL_RESPONSE, COMPACTION)

# An image costs tokens by its size on screen, not by its bytes. Its tokens are
# counted as this many bytes each, which is the settings' rate for text, so an
# image comes out at its own count before the provider has counted anything.
_BYTES_FOR_IMAGE_TOKEN = 2


@dataclass(frozen=True, slots=True)
class Rate:
    """So many tokens for so many bytes."""

    tokens: int
    bytes: int


@dataclass(frozen=True, slots=True)
class Anchor:
    """A request of the session whose size the provider counted.

    `size_bytes` is its size as `front_bytes` and `messages_bytes` give it,
    and `tokens` the three input counts of its reply added up. `extended`
    says the request being estimated holds the whole of this one, so its
    count stands for those bytes. Otherwise it gives only the session's
    rate.
    """

    size_bytes: int
    tokens: int
    extended: bool = True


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
    An image counts as the bytes of text that take as many tokens as it does.
    """
    match part:
        case TextPart():
            return _utf8(part.text)
        case ImagePart():
            return image_squares(part.width, part.height) * _BYTES_FOR_IMAGE_TOKEN
        case ToolResultPart():
            images = sum(part_bytes(shown) for shown in part.images)
            return _utf8(part.text) + _utf8(part.call_id) + images
        case ToolCallPart():
            arguments = (
                part.raw_arguments or ""
                if part.arguments is None
                else saved_json(part.arguments)
            )
            return _utf8(part.name) + _utf8(part.id) + _utf8(arguments)
        case ReasoningPart():
            return _utf8(part.text) + _utf8(saved_json(part.opaque))


def find_anchor(
    events: Sequence[Event], model_name: str, extends_after: int | None
) -> Anchor | None:
    """Give the anchor of a request of this model, from the session's counted requests.

    A step's request saved after the seq `extends_after` is one that the
    request being estimated extends: between two reductions each request
    starts with the whole of the one before it. The newest such request
    whose reply has its counts is the anchor, `extended`. With none, or
    with `extends_after` None, the newest counted request of either kind
    gives the session's rate: a summary request, or a request from before
    a reduction, holds history the new one does not.

    A request is passed over when it has no size, which a request saved
    before sizes were saved does not, or when it names another model,
    because two models' tokenizers count the same text differently. A
    reply is passed over when any of its three input counts is missing.
    """
    asked: dict[str, tuple[int, bool]] = {}
    newest: Anchor | None = None
    extended: Anchor | None = None
    for event in events:
        if event.type in _REQUESTS:
            size = event.payload.get("size_bytes")
            named = event.payload.get("model_name") == model_name
            if named and type(size) is int and size >= 1:
                extends = (
                    extends_after is not None
                    and event.type == MODEL_REQUEST
                    and event.seq > extends_after
                )
                asked[event.event_id] = (size, extends)
        elif event.type in _REPLIES and event.cause in asked:
            tokens = input_tokens(event.payload)
            if tokens is not None:
                size, extends = asked[event.cause]
                newest = Anchor(size, tokens, extended=False)
                if extends:
                    extended = Anchor(size, tokens)
    return extended or newest


def session_rate(anchor: Anchor | None, fixed: Rate) -> Rate:
    """Give the rate the session's own requests were counted at, and a tenth more.

    With no anchor it is the fixed rate, which takes text to hold more
    tokens than almost any does.
    """
    if anchor is None:
        return fixed
    return Rate(anchor.tokens * 11, anchor.size_bytes * 10)


def estimate(size_bytes: int, anchor: Anchor | None, fixed: Rate) -> int:
    """Give the tokens of a request of `size_bytes`, on the safe side.

    With no anchor, every byte is at the fixed rate. A request that extends
    its anchor is the anchor's count, plus its new bytes at the session's
    rate or the fixed rate, whichever gives more. Any other, which follows
    a reduction or asks for a summary, is at the session's rate and a
    tenth more.
    """
    if anchor is None:
        return tokens_at(fixed, size_bytes)
    session = Rate(anchor.tokens, anchor.size_bytes)
    if anchor.extended and size_bytes >= anchor.size_bytes:
        new = size_bytes - anchor.size_bytes
        return anchor.tokens + max(tokens_at(session, new), tokens_at(fixed, new))
    rated = tokens_at(session_rate(anchor, fixed), size_bytes)
    return max(rated, tokens_at(fixed, size_bytes))


def _utf8(text: str) -> int:
    return len(text.encode("utf-8"))
