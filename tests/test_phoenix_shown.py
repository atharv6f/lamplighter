"""What a span's content becomes in Phoenix: its columns, its chat view, its cards."""

import dataclasses
import json

import pytest

from lamplighter.adapters.phoenix.filing import Filing
from lamplighter.adapters.phoenix.otlp import encoded
from lamplighter.adapters.phoenix.shown import shown_attributes
from lamplighter.ports import (
    BlobHandle,
    ImagePart,
    JsonObject,
    Message,
    ModelContent,
    Part,
    ReasoningPart,
    Span,
    TextContent,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    ToolSpec,
)
from tests.phoenix_stand_in import decoded_attributes
from tests.test_phoenix_sink import made_span

READ = ToolCallPart("c1", "read_file", {"path": "é.md"})
NOTE = ToolCallPart("c2", "note", None, raw_arguments='{"n": ', parse_error="cut")
SPEC = ToolSpec("read_file", "Read a file.", {"type": "object", "maximum": 0.5})


def of(content: TextContent | ModelContent) -> JsonObject:
    return shown_attributes(dataclasses.replace(made_span(1), content=content))


def asked(*messages: Message, reply: Message | None = None) -> JsonObject:
    return of(ModelContent(("Be brief.",), messages, (SPEC,), reply, None))


def under(shown: JsonObject, start: str) -> JsonObject:
    """Give the attributes below `start`, with `start` cut off their names."""
    return {
        name.removeprefix(start): value
        for name, value in shown.items()
        if name.startswith(start)
    }


def user(*parts: Part) -> Message:
    return Message("user", parts)


def assistant(*parts: Part) -> Message:
    return Message("assistant", parts)


def test_a_run_shows_the_message_and_the_reply_in_its_two_columns() -> None:
    assert of(TextContent("What is new?", "Nothing.")) == {
        "input.value": "What is new?",
        "output.value": "Nothing.",
    }


def test_what_was_not_given_or_gave_nothing_is_left_out() -> None:
    assert of(TextContent(None, None)) == {}
    assert shown_attributes(made_span(1)) == {}


@pytest.mark.parametrize(
    ("given", "is_json"),
    [('{"path": "a.md"}', True), ('{"n": ', False), ("[1]", False), ("Hi.", False)],
)
def test_arguments_are_marked_as_json_only_when_they_are(
    given: str, is_json: bool
) -> None:
    shown = of(TextContent(given, None))

    assert shown["input.value"] == given
    assert ("input.mime_type" in shown) == is_json


def test_the_facts_in_words_are_one_card_in_their_order() -> None:
    glance: JsonObject = {"cost": "$0.001234", "tokens sent": 150}
    span = dataclasses.replace(made_span(1), at_a_glance=glance)

    assert shown_attributes(span) == {
        "metadata": '{"cost": "$0.001234", "tokens sent": 150}'
    }


def test_a_model_call_shows_every_message_it_was_sent_in_order() -> None:
    shown = asked(
        user(TextPart("Read it.")),
        assistant(TextPart("I will."), READ, NOTE),
        user(
            ToolResultPart("c1", "It says hello.", False),
            ToolResultPart("c2", "Bad arguments.", True),
            TextPart("Go on."),
        ),
    )

    assert under(shown, "llm.input_messages.") == {
        "0.message.role": "system",
        "0.message.content": "Be brief.",
        "1.message.role": "user",
        "1.message.content": "Read it.",
        "2.message.role": "assistant",
        "2.message.content": "I will.",
        "2.message.tool_calls.0.tool_call.id": "c1",
        "2.message.tool_calls.0.tool_call.function.name": "read_file",
        "2.message.tool_calls.0.tool_call.function.arguments": '{"path": "é.md"}',
        "2.message.tool_calls.1.tool_call.id": "c2",
        "2.message.tool_calls.1.tool_call.function.name": "note",
        "2.message.tool_calls.1.tool_call.function.arguments": '{"n": ',
        # One message holds every result of a step, and each is shown.
        "3.message.role": "tool",
        "3.message.content": "It says hello.",
        "3.message.tool_call_id": "c1",
        "4.message.role": "tool",
        "4.message.content": "Bad arguments.",
        "4.message.tool_call_id": "c2",
        "5.message.role": "user",
        "5.message.content": "Go on.",
    }
    # The column of a list shows what was new in this call.
    assert shown["input.value"] == "It says hello.\n\nBad arguments.\n\nGo on."


def test_a_model_call_shows_its_reply_and_its_reasoning() -> None:
    kept_back = ReasoningPart("", "made_up", {"signature": "x"})
    thought = ReasoningPart("Let me see.", "made_up", {"signature": "y"})
    shown = asked(reply=assistant(kept_back, thought, TextPart("Found it."), READ))

    assert under(shown, "llm.output_messages.0.message.") == {
        "role": "assistant",
        "contents.0.message_content.type": "reasoning",
        "contents.0.message_content.text": "Let me see.",
        "contents.1.message_content.type": "text",
        "contents.1.message_content.text": "Found it.",
        "tool_calls.0.tool_call.id": "c1",
        "tool_calls.0.tool_call.function.name": "read_file",
        "tool_calls.0.tool_call.function.arguments": '{"path": "é.md"}',
    }
    assert shown["output.value"] == 'Found it.\n\nread_file {"path": "é.md"}'
    assert "signature" not in json.dumps(dict(shown))


def test_two_texts_of_one_message_are_both_shown_even_when_the_same() -> None:
    shown = asked(user(TextPart("Again."), TextPart("Again.")))

    assert under(shown, "llm.input_messages.1.message.contents.") == {
        "0.message_content.type": "text",
        "0.message_content.text": "Again.",
        "1.message_content.type": "text",
        "1.message_content.text": "Again.",
    }


def test_an_image_is_shown_as_a_line_that_names_its_file() -> None:
    image = ImagePart(BlobHandle("9" * 64, 1_204, "image/jpeg"), 1_120, 840)
    line = f"[image, 1120 by 840 pixels, sha256 {'9' * 64}]"

    shown = asked(user(image, TextPart("What is this?")))

    assert under(shown, "llm.input_messages.1.message.contents.") == {
        "0.message_content.type": "text",
        "0.message_content.text": line,
        "1.message_content.type": "text",
        "1.message_content.text": "What is this?",
    }
    assert shown["input.value"] == f"{line}\n\nWhat is this?"


def test_a_tool_s_images_are_lines_under_the_text_of_its_result() -> None:
    image = ImagePart(BlobHandle("9" * 64, 1_204, "image/jpeg"), 1_120, 840)
    label = TextPart("Image 1:")
    result = ToolResultPart("c1", "Your lamp.", False, images=(label, image))
    line = f"[image, 1120 by 840 pixels, sha256 {'9' * 64}]"

    shown = asked(user(result))

    assert under(shown, "llm.input_messages.1.message.") == {
        "role": "tool",
        "content": f"Your lamp.\nImage 1:\n{line}",
        "tool_call_id": "c1",
    }


def test_a_model_call_shows_each_tool_it_could_call() -> None:
    shown = asked(user(TextPart("Hi.")))

    assert json.loads(str(shown["llm.tools.0.tool.json_schema"])) == {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a file.",
            "parameters": {"type": "object", "maximum": 0.5},
        },
    }


def test_a_request_that_is_not_here_says_why_where_the_input_would_be() -> None:
    reply = assistant(TextPart("Hello."))
    shown = of(ModelContent((), (), (), reply, "It was not kept."))

    assert shown["input.value"] == (
        "What the model was sent is not here. It was not kept."
    )
    assert shown["output.value"] == "Hello."
    assert under(shown, "llm.input_messages.") == {}


def test_a_call_with_no_reply_says_nothing_came_out() -> None:
    shown = asked(user(TextPart("Hi.")))

    assert shown["output.value"] == ""
    assert under(shown, "llm.output_messages.") == {}


def test_the_content_is_sent_beside_the_facts() -> None:
    span: Span = dataclasses.replace(made_span(1), content=TextContent("In.", "Out."))

    filing = Filing(project="Travel", session="Flights (sess-a)", chat="sess-a")
    [sent] = decoded_attributes(encoded([span], filing))
    assert sent == {
        "lamp.step": 1,
        "input.value": "In.",
        "output.value": "Out.",
        "session.id": "Flights (sess-a)",
        "lamp.chat_id": "sess-a",
    }


def test_a_model_on_this_mac_is_shown_by_the_name_a_person_knows() -> None:
    call = dataclasses.replace(
        made_span(1),
        attributes={"gen_ai.request.model": "local", "lamp.model_label": "Made-up 35B"},
    )
    assert shown_attributes(call) == {"llm.model_name": "Made-up 35B"}
