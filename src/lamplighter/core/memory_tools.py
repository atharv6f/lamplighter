"""The three memory tools as the model is told of them: remember, recall and forget.

Each runs in core over the memory store, never through the tool provider.
Each is a read with no flag set: it touches only the store's own folder,
sends nothing off this Mac, and its text is the harness's own words. A
recall that gives a tainted item marks its own result tainted.
"""

from collections.abc import Sequence

from lamplighter.core.memory_replies import MOST_FORGET_REASON_CHARS
from lamplighter.core.memory_settings import MemorySettings
from lamplighter.ports import (
    MEMORY_TYPES,
    MOST_QUOTE_CHARS,
    MOST_TEXT_CHARS,
    JsonObject,
    ToolEntry,
    ToolSpec,
)

REMEMBER = "remember"
RECALL = "recall"
FORGET = "forget"
MEMORY_TOOL_NAMES = frozenset({REMEMBER, RECALL, FORGET})
# The target every memory call is decided on, set by core and never by a
# tool provider.
MEMORY_TARGET = "memory"
# What a recall gives when the call leaves `k` out, or the most it may give.
DEFAULT_RECALL = 5
# An id is `m-` and 12 hex digits. A little room is left for a wrong one,
# which the gate refuses with a line that says why.
_MOST_ID_CHARS = 20
_MOST_QUERY_CHARS = 500
# The longest result is a recall of 20 items of at most 300 characters,
# each with a naming line and perhaps the wrapper for outside text.
_OUTPUT_CAP = 26_000

# Without it, a model on this Mac proposed a memory in chats that held nothing
# to keep, and each one waited for your review.
WHEN_TO_REMEMBER = (
    " Use it when they ask you to keep something, correct how you work, or state"
    " a fact that will still matter in a later session, even in passing. A"
    " detail that only serves what they ask now is not one."
)
_REMEMBER_TEXT = (
    "Save one fact about the person, their work, or how they want you to work,"
    " for later sessions."
    + WHEN_TO_REMEMBER
    + " One short fact a call, in plain words, with their name"
    ' or "the person" rather than "you". Give quote: their own words from this'
    " conversation that the fact rests on, copied exactly. A fact with no quote"
    " of their words, or one from a session that has read text from outside"
    " this Mac, waits for their review and is not used until they approve it."
    " Do not save secrets, what happened in this session, how to do a task, or"
    " what their standing instructions already say. Say what you saved, or"
    " that it waits for review."
)
_RECALL_TEXT = (
    "Search the person's saved memories by keyword. Use it when the answer may"
    " be something they told you in an earlier session and the memory index"
    " does not have it. Put several words in query, with other words for the"
    " same thing, since the search matches words, not meaning."
)
_FORGET_TEXT = (
    "Stop using one saved memory, by its id, when the person asks you to forget"
    " it or says it is wrong. Give reason in a few words."
)


def memory_entries(settings: MemorySettings) -> tuple[ToolEntry, ...]:
    """Give the entries of the three tools, with recall's `k` up to `recall_max`."""
    return tuple(_entry(spec) for spec in memory_specs(settings))


def memory_specs(settings: MemorySettings) -> tuple[ToolSpec, ToolSpec, ToolSpec]:
    """Give what the model is told of remember, recall and forget, in that order."""
    remember = ToolSpec(
        name=REMEMBER,
        description=_REMEMBER_TEXT,
        arguments_schema={
            "type": "object",
            "properties": {
                "text": _text("The fact.", MOST_TEXT_CHARS),
                "type": {
                    "type": "string",
                    "enum": list(MEMORY_TYPES),
                    "description": "feedback (how they want you to work), user"
                    " (who they are), project (their work and plans), reference"
                    " (where things are).",
                },
                "quote": _text(
                    "Their own words from this conversation, copied exactly.",
                    MOST_QUOTE_CHARS,
                ),
                "replaces": _text(
                    "The id of a memory this fact corrects.", _MOST_ID_CHARS
                ),
            },
            "required": ["text", "type"],
            "additionalProperties": False,
        },
    )
    most = settings.recall_max
    recall = ToolSpec(
        name=RECALL,
        description=_RECALL_TEXT,
        arguments_schema={
            "type": "object",
            "properties": {
                "query": _text("The words to search for.", _MOST_QUERY_CHARS),
                "k": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": most,
                    "description": f"How many to give, 1 to {most},"
                    f" {min(DEFAULT_RECALL, most)} when left out.",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    )
    forget = ToolSpec(
        name=FORGET,
        description=_FORGET_TEXT,
        arguments_schema={
            "type": "object",
            "properties": {
                "id": _text("The id of the memory.", _MOST_ID_CHARS),
                "reason": _text(
                    "Why it is forgotten, in a few words.", MOST_FORGET_REASON_CHARS
                ),
            },
            "required": ["id", "reason"],
            "additionalProperties": False,
        },
    )
    return remember, recall, forget


def _text(description: str, most: int) -> JsonObject:
    return {
        "type": "string",
        "minLength": 1,
        "maxLength": most,
        "description": description,
    }


def _entry(spec: ToolSpec) -> ToolEntry:
    return ToolEntry(
        spec=spec,
        action_class="read",
        output_cap=_OUTPUT_CAP,
        taints=False,
        outward=False,
        outside=False,
        seen_by_others=False,
    )


def with_memory(
    entries: Sequence[ToolEntry], memory: MemorySettings | None
) -> tuple[ToolEntry, ...]:
    """Give the provider's entries with the memory tools when memory is on, by name.

    Raises ValueError when memory is on and a provider tool has the name of
    a memory tool, since a call to it would run the wrong one.
    """
    if memory is None or not memory.enabled:
        return tuple(entries)
    taken = sorted(MEMORY_TOOL_NAMES & {entry.spec.name for entry in entries})
    if taken:
        raise ValueError(
            f"a tool is named {', '.join(taken)}, which memory's tools use: rename"
            " it or set memory.enabled to false"
        )
    joined = (*entries, *memory_entries(memory))
    return tuple(sorted(joined, key=lambda entry: entry.spec.name))
