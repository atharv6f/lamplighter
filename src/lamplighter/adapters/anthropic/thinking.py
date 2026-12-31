"""How a call asks Claude for its thinking in words, which it is billed for anyway.

Unasked, the newer models think and send back empty text. What a model gives
as it thinks, and what it must not be asked, is its own:
https://platform.claude.com/docs/en/build-with-claude/extended-thinking
"""

import re
from dataclasses import dataclass

from lamplighter.ports import JsonValue

# These think only when told to, and it would cost you more. The oldest of
# them refuse the field.
_THINKS_ONLY_WHEN_TOLD = re.compile(r"claude-(?:3|[a-z]+-[34])(?:-|$)")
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


def asked_thinking(model: str) -> AskedThinking | None:
    """Give what asks this model for its thinking, or None to ask for nothing."""
    if _THINKS_ONLY_WHEN_TOLD.match(model):
        return None
    return _SUMMARY if model in _SUMMARY_AS_IT_THINKS else _TITLES
