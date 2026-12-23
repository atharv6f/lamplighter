"""Writes a span's content under the names Phoenix draws a trace from. Pure.

Phoenix fills its input and output columns, its chat view of a model call
and its cards from OpenInference's attribute names. Each message is one row
of names with its place in them, so a list is written flat.
"""

import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import replace

from lamplighter.ports import (
    MODEL_LABEL_ATTRIBUTE,
    ImagePart,
    JsonObject,
    JsonValue,
    Message,
    ModelContent,
    ReasoningPart,
    Span,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    ToolSpec,
)

_INPUT = "input.value"
_INPUT_TYPE = "input.mime_type"
_OUTPUT = "output.value"
_METADATA = "metadata"
_MODEL_NAME = "llm.model_name"
_JSON = "application/json"
NOT_SHOWN = "What the model was sent is not here. {why}"

type _Row = dict[str, JsonValue]
type _Words = TextPart | ToolCallPart | ToolResultPart | ReasoningPart


def shown_attributes(span: Span) -> JsonObject:
    """Give the attributes that show the span's content and its facts in words."""
    shown: _Row = {}
    if isinstance(span.content, ModelContent):
        shown |= _model_call(span.content)
    elif span.content is not None:
        shown |= _given_and_gave(span.content.given, span.content.gave)
    label = span.attributes.get(MODEL_LABEL_ATTRIBUTE)
    if label is not None:
        # Phoenix shows this as the call's model. Without it, that is what the
        # request calls the model, which is no more than "local" for one here.
        shown[_MODEL_NAME] = label
    if span.at_a_glance:
        shown[_METADATA] = _json(span.at_a_glance)
    return shown


def _given_and_gave(given: str | None, gave: str | None) -> _Row:
    shown: _Row = {}
    if given is not None:
        shown[_INPUT] = given
        if _is_json_object(given):
            # Phoenix draws it with its fields on lines of their own.
            shown[_INPUT_TYPE] = _JSON
    if gave is not None:
        shown[_OUTPUT] = gave
    return shown


def _model_call(content: ModelContent) -> _Row:
    # The columns of a list have room for one text each, so they get what was
    # new in this call: the last message, and the reply. The rows below hold
    # all of it.
    new = content.messages[-1:]
    replied = () if content.reply is None else (content.reply,)
    shown: _Row = {}
    if content.not_shown is not None:
        shown[_INPUT] = NOT_SHOWN.format(why=content.not_shown)
    elif new:
        shown[_INPUT] = _as_text(new[0])
    # Phoenix fills an empty output with the model's name, so an empty reply
    # is written as one.
    shown[_OUTPUT] = "\n\n".join(_as_text(message) for message in replied)
    system = [_said("system", text) for text in content.system]
    asked = [row for message in content.messages for row in _rows(message)]
    shown |= _listed("llm.input_messages", "message", [*system, *asked])
    answered = [row for message in replied for row in _rows(message)]
    shown |= _listed("llm.output_messages", "message", answered)
    tools: list[_Row] = [{"json_schema": _tool(tool)} for tool in content.tools]
    return shown | _listed("llm.tools", "tool", tools)


def _listed(name: str, of: str, rows: Sequence[_Row]) -> _Row:
    """Write rows flat: `name.<place>.of.<key>` for each key of each row."""
    return {
        f"{name}.{place}.{of}.{key}": value
        for place, row in enumerate(rows)
        for key, value in row.items()
    }


def _rows(message: Message) -> Iterator[_Row]:
    """Give the rows of one message: one for each tool result, then the rest.

    OpenInference has one result in a message, and this repo's messages hold
    all the results of a step in one.
    """
    rest: list[_Words] = []
    for part in _in_words(message):
        if isinstance(part, ToolResultPart):
            yield {**_said("tool", part.text), "tool_call_id": part.call_id}
        else:
            rest.append(part)
    if rest:
        yield _written(message.role, rest)


def _in_words(message: Message) -> list[_Words]:
    """Give the message's parts, with a line in the place of each image.

    The images a tool gave stand in its result, and their lines after its text.

    A later request holds the same image again, so a copy in every span would
    make one trace many megabytes. The hash names the file in the blob store.
    """
    words: list[_Words] = []
    for part in message.parts:
        if isinstance(part, ImagePart):
            words.append(_image_line(part))
        elif isinstance(part, ToolResultPart) and part.images:
            shown = [
                _image_line(given) if isinstance(given, ImagePart) else given
                for given in part.images
            ]
            text = "\n".join([part.text, *(line.text for line in shown)])
            words.append(replace(part, text=text, images=()))
        else:
            words.append(part)
    return words


def _image_line(image: ImagePart) -> TextPart:
    return TextPart(
        f"[image, {image.width} by {image.height} pixels, sha256 {image.handle.sha256}]"
    )


def _written(role: str, parts: Sequence[_Words]) -> _Row:
    texts = [part for part in parts if isinstance(part, TextPart)]
    calls = [part for part in parts if isinstance(part, ToolCallPart)]
    # A provider may keep its reasoning to itself, and then the part is empty.
    thoughts = [part for part in parts if isinstance(part, ReasoningPart) and part.text]
    row: _Row
    if len(texts) == 1 and not thoughts:
        row = _said(role, texts[0].text)
    else:
        contents: list[_Row] = [
            {"type": part.kind, "text": part.text}
            for part in parts
            if part in texts or part in thoughts
        ]
        row = {"role": role, **_listed("contents", "message_content", contents)}
    return row | _listed("tool_calls", "tool_call", [_call(call) for call in calls])


def _said(role: str, text: str) -> _Row:
    return {"role": role, "content": text}


def _call(call: ToolCallPart) -> _Row:
    return {
        "id": call.id,
        "function.name": call.name,
        "function.arguments": _arguments(call),
    }


def _arguments(call: ToolCallPart) -> str:
    # Arguments that did not parse are shown as the model wrote them.
    if call.arguments is None:
        return call.raw_arguments or ""
    return _json(call.arguments)


def _tool(tool: ToolSpec) -> str:
    return _json(
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.arguments_schema,
            },
        }
    )


def _as_text(message: Message) -> str:
    """Give a message as one text: its words, its results and its calls."""
    lines: list[str] = []
    for part in _in_words(message):
        if isinstance(part, ToolCallPart):
            lines.append(f"{part.name} {_arguments(part)}")
        elif isinstance(part, ImagePart):
            # The text after it is its label, so its size is all that is new.
            lines.append(f"[Image, {part.width} x {part.height} pixels]")
        elif not isinstance(part, ReasoningPart):
            lines.append(part.text)
    return "\n\n".join(lines)


def _is_json_object(text: str) -> bool:
    try:
        return isinstance(json.loads(text), dict)
    except (ValueError, RecursionError):
        return False


def _json(value: Mapping[str, JsonValue]) -> str:
    return json.dumps(value, ensure_ascii=False)
