"""Writes a provider's chat completions request, and reads its token counts."""

from typing import Any, cast

from lamplighter.adapters.openai_chat.chat_provider import ChatProvider
from lamplighter.adapters.openai_chat.parts import conversation, streamed
from lamplighter.adapters.request_images import LoadedImages
from lamplighter.adapters.wire_calls import to_bytes
from lamplighter.adapters.wire_json import object_or_empty, whole_or_none
from lamplighter.ports import JsonValue, ModelRequest, Usage

# How hard Google lets a call that asks for thoughts think. It takes no other
# word there, and no `reasoning_effort` beside it.
_GOOGLE_LEVELS = ("minimal", "low", "medium", "high")


def render_hosted(
    provider: ChatProvider, model: str, request: ModelRequest, images: LoadedImages
) -> bytes:
    """Give the bytes of a streamed call. The same request gives the same bytes."""
    return to_bytes(_hosted(provider, model, request, images))


def render_asking_thoughts(
    provider: ChatProvider, model: str, request: ModelRequest, images: LoadedImages
) -> bytes:
    """Give the bytes of a streamed call to Google that asks for its thoughts too.

    https://ai.google.dev/gemini-api/docs/openai
    """
    body = _hosted(provider, model, request, images)
    if request.effort is not None and request.effort not in _GOOGLE_LEVELS:
        return to_bytes(body)
    thinking: dict[str, JsonValue] = {"include_thoughts": True}
    if body.pop("reasoning_effort", None) is not None:
        thinking["thinking_level"] = request.effort
    body["extra_body"] = {"google": {"thinking_config": thinking}}
    return to_bytes(body)


def _hosted(
    provider: ChatProvider, model: str, request: ModelRequest, images: LoadedImages
) -> dict[str, JsonValue]:
    body = conversation(model, request, images, provider.name)
    body |= streamed(request.max_output)
    for message in cast(list[dict[str, JsonValue]], body["messages"]):
        if "tool_calls" in message:
            _sign(message, provider)
    if request.effort is not None:
        body["reasoning_effort"] = request.effort
    return body


def _sign(turn: dict[str, JsonValue], provider: ChatProvider) -> None:
    """Put on a turn with tool calls what the provider wants and did not write."""
    for name, value in provider.unsigned_turn.items():
        turn.setdefault(name, value)
    calls = cast(list[dict[str, JsonValue]], turn["tool_calls"])
    if not any("extra_content" in call for call in calls):
        calls[0].update(provider.unsigned_call)


def hosted_usage(usage: dict[str, Any]) -> Usage:
    """Read the token counts of a reply.

    A provider that says nothing of a cache bills the whole prompt as new,
    so the whole prompt is counted as not cached.
    """
    prompt = whole_or_none(usage, "prompt_tokens")
    if prompt is None:
        return Usage(None, None, None, whole_or_none(usage, "completion_tokens"))
    details = object_or_empty(usage.get("prompt_tokens_details"))
    cached = whole_or_none(details, "cached_tokens")
    # DeepSeek's own name for it, beside or in place of the other.
    read = cached or whole_or_none(usage, "prompt_cache_hit_tokens") or 0
    return Usage(prompt - read, read, 0, _output(usage, prompt))


def _output(usage: dict[str, Any], prompt: int) -> int | None:
    # Google leaves thinking out of `completion_tokens` and bills it as
    # output. Only the total has it:
    # https://github.com/pydantic/pydantic-ai/issues/14291
    said = whole_or_none(usage, "completion_tokens")
    total = whole_or_none(usage, "total_tokens")
    if said is None or total is None:
        return said
    return max(said, total - prompt)
