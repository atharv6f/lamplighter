"""Writes a request's history as one log to read, for a summary call. Pure.

A summary request that looks like the next turn of the task is answered
like one by some models: they carry the work on, or write the next call.
So the history goes to the summary call as a log to read, not as turns
to answer.

Each line of the log is one JSON object, so a text's own newlines are
escaped inside it. A tool's output that holds a line written like the
log's own cannot pass for a line of the log: in the agent's requests the
roles are kept apart by the request's structure, and here by this.
"""

import json
from collections.abc import Sequence

from lamplighter.ports import (
    ImagePart,
    JsonValue,
    Message,
    Part,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
)


def work_log(messages: Sequence[Message]) -> str:
    """Give the messages as a log: each side's text, each call and each result.

    Every line says whom it is from: a side, or the tool a result came
    from. Reasoning is left out, since the summary is of what was said and
    done. Every result answers a call made before it.
    """
    names: dict[str, str] = {}
    lines: list[str] = []
    for message in messages:
        for part in message.parts:
            line = _line(message.role, part, names)
            if line is not None:
                lines.append(json.dumps(line, ensure_ascii=False))
    return "\n".join(lines)


def _line(role: str, part: Part, names: dict[str, str]) -> dict[str, JsonValue] | None:
    match part:
        case TextPart():
            return {"from": role, "text": part.text}
        case ImagePart():
            return {"from": role, "image": f"{part.width} by {part.height} pixels"}
        case ToolCallPart():
            names[part.id] = part.name
            return {"from": role, "call": part.name, "arguments": _arguments(part)}
        case ToolResultPart():
            outcome = "error" if part.is_error else "result"
            line: dict[str, JsonValue] = {
                "from": names[part.call_id],
                outcome: part.text,
            }
            labels = [
                shown.text for shown in part.images if isinstance(shown, TextPart)
            ]
            # The model that sums up reads that there was an image, never
            # the image.
            return {**line, "images": "\n".join(labels)} if labels else line
        case ReasoningPart():
            return None


def _arguments(call: ToolCallPart) -> JsonValue:
    # Arguments that did not parse are shown as the model wrote them.
    if call.arguments is None:
        return call.raw_arguments or ""
    return call.arguments
