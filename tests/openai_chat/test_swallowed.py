"""An argument that the server read into an empty one before it is given back."""

import json
from typing import Any

import httpx
import pytest

from lamplighter.adapters.openai_chat.swallowed import give_back_swallowed
from lamplighter.ports import (
    JsonObject,
    JsonValue,
    Message,
    ModelRequest,
    TextPart,
    ToolCallEvent,
    ToolCallPart,
    ToolSpec,
)
from tests.openai_chat.fake_server import answering, client_for
from tests.openai_chat.wire_text import DIALECTS, DONE, Dialect, chunk
from tests.streams import collect

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string"},
        "new_text": {"type": "string"},
        "old_text": {"type": "string"},
        "note": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "label": {"type": ["string", "null"]},
        "times": {"type": "integer"},
    },
}
TOOLS = ("edit_list", "end_job")


def swallowed(name: str, text: str) -> str:
    """Give an empty value as llama.cpp reads it, with the argument after it."""
    return f"</parameter>\n<parameter={name}>\n{text}"


def test_the_argument_after_an_empty_one_is_given_back() -> None:
    came = {"path": "list.txt", "new_text": swallowed("old_text", "- tea\n- milk")}
    assert give_back_swallowed(came, SCHEMA, TOOLS) == {
        "path": "list.txt",
        "new_text": "",
        "old_text": "- tea\n- milk",
    }


def test_an_empty_one_before_an_empty_last_one_is_given_back() -> None:
    came = {"new_text": "</parameter>\n<parameter=old_text>"}
    assert give_back_swallowed(came, SCHEMA, TOOLS) == {"new_text": "", "old_text": ""}


def test_two_empty_ones_in_a_row_are_both_given_back() -> None:
    came = {"new_text": swallowed("note", swallowed("old_text", "- tea"))}
    assert give_back_swallowed(came, SCHEMA, TOOLS) == {
        "new_text": "",
        "note": "",
        "old_text": "- tea",
    }


CALL_ENDED = "</parameter>\n</function>\n</tool_call>"
NEXT = "<tool_call>\n<function=end_job>\n<parameter=ending>\ndone"


@pytest.mark.parametrize("after", ["", NEXT, f"\n{NEXT}"])
def test_an_empty_last_one_holds_nothing_of_what_comes_after_its_call(
    after: str,
) -> None:
    last = CALL_ENDED + after
    came = {"new_text": "- tea", "old_text": last}
    given = give_back_swallowed(came, SCHEMA, TOOLS)
    assert given == {"new_text": "- tea", "old_text": ""}
    # So a local model leaves two empty in a row.
    came = {"new_text": "</parameter>\n<parameter=old_text>", "old_text": last}
    given = give_back_swallowed(came, SCHEMA, TOOLS)
    assert given == {"new_text": "", "old_text": ""}


@pytest.mark.parametrize(
    ("name", "text", "read"),
    [
        ("times", "2", 2),
        ("times", "two", "two"),
        ("old_text", "2", "2"),
        ("note", "2", "2"),
        ("label", "2", "2"),
    ],
)
def test_it_is_read_as_its_own_kind(name: str, text: str, read: object) -> None:
    given = give_back_swallowed({"new_text": swallowed(name, text)}, SCHEMA, TOOLS)
    assert given == {"new_text": "", name: read}


@pytest.mark.parametrize(
    ("name", "text", "read"), [("times", "2", 2), ("path", "a", "a")]
)
def test_one_the_model_wrote_once_more_is_there_once(
    name: str, text: str, read: JsonValue
) -> None:
    came: JsonObject = {"new_text": swallowed(name, text), name: read}
    assert give_back_swallowed(came, SCHEMA, TOOLS) == {"new_text": "", name: read}


@pytest.mark.parametrize(
    "came",
    [
        # The tool has no such argument.
        {"new_text": swallowed("colour", "red")},
        # The markup is further on in a text about it.
        {"new_text": "It ends with " + swallowed("old_text", "- tea")},
        # Its name is followed by more on the same line.
        {"new_text": "</parameter>\n<parameter=old_text>- tea"},
        # A text about the end of a call goes on, or names a tool nobody has.
        {"new_text": f"{CALL_ENDED} ends a call."},
        {"new_text": CALL_ENDED + NEXT.replace("end_job", "made_up")},
        {"new_text": f"It ends with {CALL_ENDED}"},
        {"new_text": "", "old_text": "- tea"},
        {"times": 2},
    ],
)
def test_any_other_call_stays_as_it_came(came: dict[str, Any]) -> None:
    assert give_back_swallowed(came, SCHEMA, TOOLS) == came


def the_call(dialect: Dialect, came: dict[str, Any]) -> ToolCallPart:
    """Give the call of a reply whose arguments came so from a server."""
    function = {"name": "edit_list", "arguments": json.dumps(came)}
    piece = {"index": 0, "id": "c1", "type": "function", "function": function}
    body = chunk({"tool_calls": [piece]}) + chunk({}, "tool_calls") + DONE
    serve, _ = answering(dialect, httpx.Response(200, content=body))
    request = ModelRequest(
        system=(),
        messages=(Message("user", (TextPart("Take the tea off the list."),)),),
        tools=(ToolSpec("edit_list", "Changes the list.", SCHEMA),),
        max_output=500,
        cache_hints=(),
        deadline_ms=5_000,
        retries=0,
    )
    events = collect(client_for(serve, dialect), request)
    [call] = [e.part for e in events if isinstance(e, ToolCallEvent)]
    return call


@pytest.mark.parametrize("dialect", DIALECTS)
def test_a_reply_gives_its_call_with_the_argument_given_back(dialect: Dialect) -> None:
    call = the_call(dialect, {"new_text": swallowed("old_text", "- tea")})
    assert call.arguments == {"new_text": "", "old_text": "- tea"}


@pytest.mark.parametrize("dialect", DIALECTS)
def test_an_argument_with_two_values_is_a_call_nobody_can_read(
    dialect: Dialect,
) -> None:
    came = {"new_text": swallowed("old_text", "- tea"), "old_text": "- milk"}
    call = the_call(dialect, came)
    assert call.arguments is None and call.raw_arguments == json.dumps(came)
    assert call.parse_error == "an argument was written twice, with two values"


BEGUN = "</think><tool_call>\n<function=edit_list>\n<parameter=path>\nlist.txt"


@pytest.mark.parametrize("dialect", DIALECTS)
def test_a_text_that_ends_in_the_next_call_makes_one_nobody_can_read(
    dialect: Dialect,
) -> None:
    came = {"new_text": f"- tea\n{BEGUN}"}
    call = the_call(dialect, came)
    assert call.arguments is None and call.raw_arguments == json.dumps(came)
    assert call.parse_error == "a text in it was not ended before the next call began"


@pytest.mark.parametrize(
    "text",
    [
        # A whole call, as a text about such markup shows it.
        f"{BEGUN}\n</parameter>\n</function>\n</tool_call>",
        # The request has no such tool.
        BEGUN.replace("edit_list", "made_up"),
        "It begins with <tool_call>.",
        "It begins with <tool_call>\n<function=edit_list> and goes on from there.",
    ],
)
def test_a_text_about_calls_stays_as_it_came(text: str) -> None:
    call = the_call(DIALECTS[0], {"new_text": text})
    assert call.arguments == {"new_text": text}
