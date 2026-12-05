"""Writes a request's history as one plain document, for a summary call. Pure.

A summary request that looks like the next turn of the task is answered
like one by some models: they carry the work on, or write the next call.
So the history goes to the summary call as a log to read, not as turns
to answer.
"""

import json
from collections.abc import Sequence

from lamplighter.ports import (
    Message,
    Part,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
)

# How a call starts its line in the log. A summary is never written in it,
# so a summary that holds a line starting with it copied the log's way of
# writing a call instead of summing up.
CALL_MARK = "[call "


def work_log(messages: Sequence[Message]) -> str:
    """Give the messages as a log: each side's text, each call and each result.

    Reasoning is left out, since the summary is of what was said and done.
    A result is headed by the name of the call it answers.
    """
    names: dict[str, str] = {}
    blocks: list[str] = []
    for message in messages:
        for part in message.parts:
            block = _block(message.role, part, names)
            if block is not None:
                blocks.append(block)
    return "\n\n".join(blocks)


def _block(role: str, part: Part, names: dict[str, str]) -> str | None:
    match part:
        case TextPart():
            return f"--- {role} ---\n{part.text}"
        case ToolCallPart():
            names[part.id] = part.name
            return f"{CALL_MARK}{part.name} {_arguments(part)}]"
        case ToolResultPart():
            name = names.get(part.call_id, "a tool")
            heading = "error from" if part.is_error else "result of"
            return f"--- {heading} {name} ---\n{part.text}"
        case ReasoningPart():
            return None


def _arguments(call: ToolCallPart) -> str:
    # Arguments that did not parse are shown as the model wrote them.
    if call.arguments is None:
        return call.raw_arguments or ""
    return json.dumps(call.arguments, ensure_ascii=False, sort_keys=True)
