"""How a call asks Claude for its thinking in words, which it is billed for anyway.

Unasked, the newer models think and send back empty text. What a model gives
as it thinks, and what it must not be asked, is its own:
https://platform.claude.com/docs/en/build-with-claude/extended-thinking
"""

import re
from dataclasses import dataclass

from lamplighter.ports import Effort, JsonValue

# These think only when told to. The older of them refuse to be told in this
# way, and have no effort to choose:
# https://platform.claude.com/docs/en/build-with-claude/thinking/reference/configuration
_THINKS_ONLY_WHEN_TOLD = re.compile(r"claude-(?:3|[a-z]+-[34])(?:-|$)")
_CAN_BE_TOLD = re.compile(r"claude-(?:opus-4-[678]|sonnet-4-6)(?:-|$)")
# What is more than Anthropic's own effort for those that can be.
_MORE_THAN_USUAL = ("xhigh", "max")
# These write a summary as they think. Later models write theirs only once
# they are done, and send short titles meanwhile when asked for those instead.
_SUMMARY_AS_IT_THINKS = frozenset(
    {
        "claude-opus-5",
        "claude-opus-5-5",
        "claude-sonnet-5",
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
        "claude-fable-5",
        "claude-fable-5-1",
        "claude-fable-5-2",
        "claude-mythos-5",
        "claude-mythos-5-1",
        "claude-mythos-5-2",
    }
)


@dataclass(frozen=True, slots=True)
class AskedThinking:
    """What asks for the thinking: a field of the body, and a header or none."""

    field: dict[str, JsonValue]
    beta: str | None


_SUMMARY = AskedThinking({"type": "adaptive", "display": "summarized"}, None)
_TITLES = AskedThinking(
    {"type": "adaptive", "display": "titles"}, "thinking-display-titles-2026-12-01"
)


def asked_thinking(model: str, effort: Effort | None) -> AskedThinking | None:
    """Give what asks this model for its thinking, or None to ask for nothing."""
    if _THINKS_ONLY_WHEN_TOLD.match(model):
        # At a usual effort or less they stay as they are with none sent, or
        # asking for less thinking would give more.
        told = effort in _MORE_THAN_USUAL and _CAN_BE_TOLD.match(model)
        return _SUMMARY if told else None
    return _SUMMARY if model in _SUMMARY_AS_IT_THINKS else _TITLES
