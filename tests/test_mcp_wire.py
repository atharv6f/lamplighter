"""The JSON-RPC messages of MCP: ids, the shapes of a reply, and the size cap."""

import pytest

from lamplighter.adapters.mcp_wire import (
    Notification,
    Reply,
    RequestIds,
    ServerRequest,
    encoded,
    error_failure,
    incoming,
    parsed,
    request,
)


def test_ids_are_whole_numbers_from_one_never_given_twice() -> None:
    ids = RequestIds()
    given = [ids.next() for _ in range(1_000)]
    assert given == list(range(1, 1_001))


def test_a_reply_with_a_result_is_read() -> None:
    got = incoming({"jsonrpc": "2.0", "id": 4, "result": {"tools": []}})
    assert got == Reply(4, {"tools": []}, None)


def test_a_reply_with_an_error_is_read() -> None:
    error = {"code": -32602, "message": "made-up refusal"}
    got = incoming({"jsonrpc": "2.0", "id": 4, "error": error})
    assert got == Reply(4, None, error)


@pytest.mark.parametrize(
    "message",
    [
        {"jsonrpc": "2.0", "id": 1, "result": {}, "error": {"code": 1, "message": ""}},
        {"jsonrpc": "2.0", "id": 1},
        {"jsonrpc": "2.0", "id": 1, "result": ["not", "an", "object"]},
        {"jsonrpc": "2.0", "id": 1, "error": {"code": "1", "message": "x"}},
        {"jsonrpc": "2.0", "id": 1, "error": {"code": 1}},
        {"jsonrpc": "2.0", "id": True, "result": {}},
        {"jsonrpc": "2.0", "id": 1.5, "result": {}},
        {"jsonrpc": "1.0", "id": 1, "result": {}},
        ["a", "list"],
    ],
    ids=[
        "result and error both",
        "neither result nor error",
        "a result that is not an object",
        "an error code that is not a number",
        "an error with no message",
        "an id that is a bool",
        "an id that is a fraction",
        "another JSON-RPC version",
        "not an object",
    ],
)
def test_a_message_of_no_known_shape_is_none(message: object) -> None:
    # The transport drops and counts these, so a broken reply never
    # answers the call that waits.
    assert incoming(message) is None


def test_a_request_and_a_notification_from_the_server_are_told_apart() -> None:
    assert incoming({"jsonrpc": "2.0", "id": "s1", "method": "ping"}) == (
        ServerRequest("s1", "ping")
    )
    logged = {"jsonrpc": "2.0", "method": "notifications/message"}
    assert incoming(logged) == Notification("notifications/message")


def test_a_server_error_is_a_protocol_error_with_its_words_kept_for_logs() -> None:
    words = "made-up " * 100
    failure = error_failure({"code": -32602, "message": words})
    assert (failure.kind, failure.code) == ("protocol_error", -32602)
    assert failure.detail == words[:200]
    assert "made-up" not in failure.message


def test_an_unsupported_version_error_gives_the_versions_it_names() -> None:
    error = {
        "code": -32022,
        "message": "Unsupported version",
        "data": {"supported": ["2027-01-01", 7, "2025-11-25"]},
    }
    assert error_failure(error).supported == ("2027-01-01", "2025-11-25")


def test_an_encoded_message_is_one_line_even_with_a_line_break_in_a_text() -> None:
    line = encoded(request(1, "tools/call", {"arguments": {"text": "a\nb\r\nc é"}}))
    assert b"\n" not in line and b"\r" not in line
    assert "é".encode() in line


def test_parsed_reads_json_and_keeps_floats_and_text_beyond_ascii() -> None:
    assert parsed(b'{"a": [1, 2.5, "\\u00e9"]}') == {"a": [1, 2.5, "é"]}


@pytest.mark.parametrize(
    "text",
    [
        '{"n": NaN}',
        '{"n": Infinity}',
        '{"n": -Infinity}',
        '{"n": 1e400}',
        '{"t": "\\ud800"}',
        '{"\\udc00": 1}',
        "not json",
    ],
    ids=[
        "nan",
        "infinity",
        "minus infinity",
        "too large",
        "lone surrogate",
        "lone surrogate in a key",
        "not json",
    ],
)
def test_parsed_refuses_what_saved_json_cannot_hold(text: str) -> None:
    with pytest.raises(ValueError):
        parsed(text)
