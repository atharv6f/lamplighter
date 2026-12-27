"""What each span was given and what came out of it, as the log saved it. Pure.

A model call's request is not here: the log saves its size and what it was
built under, and `span_requests.py` builds it again.
"""

import json
from collections.abc import Sequence

from lamplighter.core.event_types import REPLY_READY, TOOL_RESULT
from lamplighter.core.rebuilt_request import NOT_KEPT
from lamplighter.core.reply import Reply
from lamplighter.core.session_files import files_of
from lamplighter.core.session_images import images_of
from lamplighter.core.session_links import links_of
from lamplighter.ports import (
    USER_MESSAGE,
    Event,
    Message,
    ModelContent,
    TextContent,
    TextPart,
    ToolCallPart,
    from_stored,
)


def run_content(events: Sequence[Event]) -> TextContent:
    """Give the messages a run answered, and the replies it sent."""
    return TextContent(
        given=_joined([line for event in events for line in _asked(event)]),
        gave=_joined(_texts(events, REPLY_READY)),
    )


def step_content(reply: Event | None) -> TextContent:
    """Give what the model wrote in a step, with a line for each call it made."""
    message = _message(reply)
    if message is None:
        return TextContent(given=None, gave=None)
    lines: list[str] = []
    for part in message.parts:
        if isinstance(part, TextPart):
            lines.append(part.text)
        elif isinstance(part, ToolCallPart):
            lines.append(f"{part.name} {_arguments(part) or ''}".rstrip())
    return TextContent(given=None, gave=_joined(lines))


def model_content(reply: Event | None) -> ModelContent:
    """Give a model call's reply, with its request still to be built again."""
    return ModelContent(
        system=(),
        messages=(),
        tools=(),
        reply=_message(reply),
        not_shown=NOT_KEPT,
    )


def tool_content(result: Event, reply: Event | None) -> TextContent:
    """Give a call's arguments, and the result as the model was given it.

    The arguments are left out when the reply has no call of the result's
    id or more than one, since then nothing says which call it was.
    """
    call_id = result.payload.get("call_id")
    message = _message(reply)
    parts = () if message is None else message.parts
    named = [p for p in parts if isinstance(p, ToolCallPart) and p.id == call_id]
    return TextContent(
        given=_arguments(named[0]) if len(named) == 1 else None,
        gave=_joined([*_texts([result], TOOL_RESULT), *_image_lines(result)]),
    )


def check_content(verdict: Event) -> TextContent:
    """Give what a check found, one line for each piece of its evidence."""
    evidence = verdict.payload.get("evidence")
    items = evidence if isinstance(evidence, list) else []
    found = [item.get("text") for item in items if isinstance(item, dict)]
    return TextContent(
        given=None, gave=_joined([text for text in found if isinstance(text, str)])
    )


def _message(reply: Event | None) -> Message | None:
    if reply is None:
        return None
    try:
        return from_stored(Reply, reply.payload).message
    except ValueError:
        # A reply another version of the loop saved in another shape.
        return None


def _arguments(call: ToolCallPart) -> str | None:
    # Arguments that did not parse were kept as the model wrote them.
    if call.arguments is None:
        return call.raw_arguments
    return json.dumps(call.arguments, ensure_ascii=False)


def _texts(events: Sequence[Event], kind: str) -> list[str]:
    found = [event.payload.get("text") for event in events if event.type == kind]
    return [text for text in found if isinstance(text, str)]


def _asked(event: Event) -> list[str]:
    """Give a message's text and a line for each image, file and link in it."""
    if event.type != USER_MESSAGE:
        return []
    files = [f"[file, {sent.file.name}]" for sent in files_of(event.payload)]
    links = [f"[{link.kind}, {link.title}]" for link in links_of(event.payload)]
    return [*_texts([event], USER_MESSAGE), *_image_lines(event), *files, *links]


def _image_lines(event: Event) -> list[str]:
    return [
        f"[image, {image.width} by {image.height} pixels]"
        for image in images_of(event.payload)
    ]


def _joined(texts: Sequence[str]) -> str | None:
    # Nothing said is None and never an empty text.
    return "\n\n".join(text for text in texts if text) or None
