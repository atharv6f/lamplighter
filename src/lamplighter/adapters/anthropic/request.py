"""Writes a model request as the body of an Anthropic Messages API call."""

import hashlib
import json
import re
from collections.abc import Sequence

from lamplighter.adapters.anthropic.blocks import (
    ADAPTER,
    Block,
    can_carry_cache_mark,
    made_under,
    to_block,
)
from lamplighter.adapters.request_images import LoadedImages
from lamplighter.ports import (
    JsonValue,
    KeptFor,
    Message,
    ModelRequest,
    Part,
    ReasoningPart,
    TextPart,
    ToolSpec,
)

# These think only in a call that says so, and by the other models' rules once it
# does. Older ones refuse to be told in this way, and have no effort to choose:
# https://platform.claude.com/docs/en/build-with-claude/thinking/reference/configuration
_THINKS_WHEN_TOLD = re.compile(r"claude-(?:opus-4-[678]|sonnet-4-6)(?:-|$)")
# What is more than Anthropic's own effort for those models.
_MORE_THAN_USUAL = ("xhigh", "max")


def render_request(model: str, request: ModelRequest, images: LoadedImages) -> bytes:
    """Give the bytes of the body of a call for a streamed reply.

    The same request always gives the same bytes: each object is put together
    in one order here, and tools and their fields stay in the order the
    request gives them, since a model writes a call's fields in the order it
    read them. The provider's cache matches on an exact prefix, so one moved
    key would make every later call pay full price.
    """
    body = _prompt(model, request, images)
    body["max_tokens"] = request.max_output
    body["stream"] = True
    if request.effort is not None:
        # Another effort than the last call's makes the provider read the
        # messages again at the full price, once.
        body["output_config"] = {"effort": request.effort}
        # At less than that they stay as they are with no effort sent, or asking
        # for less thinking would give more.
        if request.effort in _MORE_THAN_USUAL and _THINKS_WHEN_TOLD.match(model):
            body["thinking"] = {"type": "adaptive"}
    return _to_bytes(body)


def render_count_request(
    model: str, request: ModelRequest, images: LoadedImages
) -> bytes:
    """Give the bytes of the body of a call that only counts the prompt's tokens."""
    return _to_bytes(_prompt(model, request, images))


def _prompt(
    model: str, request: ModelRequest, images: LoadedImages
) -> dict[str, JsonValue]:
    messages = _messages(model, request, images)
    body: dict[str, JsonValue] = {"model": model, "messages": messages}
    if request.system:
        body["system"] = _system(request)
    if request.tools:
        body["tools"] = [_tool(tool) for tool in request.tools]
    return body


def _to_bytes(body: dict[str, JsonValue]) -> bytes:
    text = json.dumps(body, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8")


def _system(request: ModelRequest) -> list[Block]:
    blocks: list[Block] = [{"type": "text", "text": text} for text in request.system]
    for hint in request.cache_hints:
        if hint.after == "system":
            _mark(blocks[hint.index], hint.kept_for)
    return blocks


def front_of(model: str, request: ModelRequest) -> str:
    """Give a fingerprint of the model, system texts and tools of a call.

    The API binds each thinking block to the model, system texts and tools
    of the call that made it, and refuses a call that sends the block back
    under others. A reply's reasoning carries the fingerprint of its call,
    so a later request can tell which of it still holds.
    """
    front: dict[str, JsonValue] = {
        "model": model,
        "system": list(request.system),
        "tools": [_tool(tool) for tool in request.tools],
    }
    return hashlib.sha256(_to_bytes(front)).hexdigest()


def _messages(
    model: str, request: ModelRequest, images: LoadedImages
) -> list[JsonValue]:
    # The front changes within a session: an opened account adds tools, a
    # run may use another config, and the router may move to another model.
    # Reasoning made before the change is left out, and so is all reasoning
    # before it, because the API takes a block only when every block before
    # it in the conversation was sent too.
    stale = _last_stale(request.messages, front_of(model, request))
    sent = [
        _without_reasoning(message) if at <= stale else message
        for at, message in enumerate(request.messages)
    ]
    contents = [_content(message, images) for message in sent]
    for hint in request.cache_hints:
        if hint.after == "message":
            _mark_last(contents[hint.index], hint.kept_for)
    # A message can come out with no content, when all it held was reasoning
    # left out above or made by another adapter. The API refuses an empty
    # message, so it is left out.
    return [
        {"role": message.role, "content": content}
        for message, content in zip(request.messages, contents, strict=True)
        if content
    ]


def _last_stale(messages: Sequence[Message], front: str) -> int:
    """Give the place of the last message with this adapter's reasoning made
    under another front, or -1 when there is none."""
    stale = -1
    for at, message in enumerate(messages):
        for part in message.parts:
            if not isinstance(part, ReasoningPart) or part.made_by != ADAPTER:
                continue
            if made_under(part) != front:
                stale = at
    return stale


def _without_reasoning(message: Message) -> Message:
    kept = (part for part in message.parts if not isinstance(part, ReasoningPart))
    return Message(message.role, tuple(kept))


def _content(message: Message, images: LoadedImages) -> list[Block]:
    parts = _texts_joined(message.parts) if message.role == "user" else message.parts
    blocks = [to_block(part, images) for part in parts]
    return [block for block in blocks if block is not None]


def _texts_joined(parts: Sequence[Part]) -> list[Part]:
    # The API runs back-to-back text blocks together with nothing between,
    # so two messages sent while a run was busy would read as one word.
    # They are joined with a blank line, as the chat-completions adapter
    # joins them. Only the user side is joined: the model's own text blocks
    # go back as it wrote them.
    joined: list[Part] = []
    for part in parts:
        last = joined[-1] if joined else None
        if isinstance(part, TextPart) and isinstance(last, TextPart):
            joined[-1] = TextPart(text=f"{last.text}\n\n{part.text}")
        else:
            joined.append(part)
    return joined


def _tool(tool: ToolSpec) -> Block:
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": tool.arguments_schema,
    }


def _mark_last(blocks: list[Block], kept_for: KeptFor) -> None:
    for block in reversed(blocks):
        if can_carry_cache_mark(block):
            _mark(block, kept_for)
            return


def _mark(block: Block, kept_for: KeptFor) -> None:
    # "ephemeral" with no lifetime is the 5-minute cache.
    mark: dict[str, JsonValue] = {"type": "ephemeral"}
    if kept_for == "an_hour":
        mark["ttl"] = "1h"
    block["cache_control"] = mark
