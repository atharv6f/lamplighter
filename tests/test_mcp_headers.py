"""The headers of a modern MCP request: which values go as they are, and the rest."""

import base64

import pytest

from lamplighter.adapters.mcp_http import header_value, modern_headers
from lamplighter.adapters.mcp_wire import MODERN, request


def packed(text: str) -> str:
    return "=?base64?" + base64.b64encode(text.encode()).decode() + "?="


@pytest.mark.parametrize(
    "text",
    [
        "a\r\nX-Made-Up: injected",
        "trailing space ",
        " leading space",
        "=?base64?abc?=",
        "café",
        "tab\there",
        "",
    ],
    ids=[
        "a line break",
        "a space at the end",
        "a space at the start",
        "the form's own mark",
        "a byte over 0x7E",
        "a tab",
        "nothing",
    ],
)
def test_a_value_a_header_cannot_carry_as_it_is_is_sent_in_base64(text: str) -> None:
    assert header_value(text) == packed(text)


@pytest.mark.parametrize("text", ["echo", "made-up org", "a=b?c", "~"])
def test_plain_printable_ascii_goes_as_it_is(text: str) -> None:
    assert header_value(text) == text


def test_a_tool_s_name_that_is_not_ascii_is_sent_as_its_utf8_bytes() -> None:
    message = request(1, "tools/call", {"name": "créer_note", "arguments": {}})
    headers = modern_headers(message, {})
    assert headers["Mcp-Name"] == packed("créer_note")
    assert base64.b64decode(headers["Mcp-Name"][9:-2]).decode() == "créer_note"


def test_only_a_text_a_whole_number_or_a_boolean_argument_becomes_a_header() -> None:
    arguments = {
        "owner": "made-up",
        "count": 3,
        "loud": False,
        "ratio": 0.5,
        "tags": ["a"],
    }
    message = request(1, "tools/call", {"name": "echo", "arguments": arguments})
    wanted = {name: name.title() for name in arguments}
    headers = modern_headers(message, wanted)
    params = {
        name: value for name, value in headers.items() if name.startswith("Mcp-Param-")
    }
    assert params == {
        "Mcp-Param-Owner": "made-up",
        "Mcp-Param-Count": "3",
        "Mcp-Param-Loud": "false",
    }


def test_a_request_other_than_a_call_names_only_its_method() -> None:
    headers = modern_headers(request(1, "tools/list", {}), {})
    assert headers == {"MCP-Protocol-Version": MODERN, "Mcp-Method": "tools/list"}
