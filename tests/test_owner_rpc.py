"""Reading a JSON-RPC line for the owner link, and the shape of each answer."""

import asyncio

import pytest

from lamplighter.adapters.owner_rpc import (
    NOT_A_REQUEST,
    REFUSED,
    NotARequest,
    Notification,
    Request,
    Unreadable,
    answer,
    line_of,
    not_a_request,
    parse,
)
from lamplighter.ports.json_value import JsonObject
from tests.owner_link.fake import FakeService


def test_a_request_is_read_with_its_id_method_and_params() -> None:
    line = b'{"jsonrpc":"2.0","id":7,"method":"status.get","params":{"a":1}}'

    assert parse(line) == Request(7, "status.get", {"a": 1})


def test_a_request_with_no_params_has_empty_ones() -> None:
    assert parse(b'{"jsonrpc":"2.0","id":"x","method":"status.get"}') == Request(
        "x", "status.get", {}
    )


@pytest.mark.parametrize(
    "line",
    [
        b"not json",
        b"[1, 2]",
        b'"text"',
        b"\xff\xfe",
        b"{",
        b"[" * 100_000,
        b'{"jsonrpc":"2.0","id":1,"method":"status.get","params":{"a":NaN}}',
        b'{"jsonrpc":"2.0","id":1,"method":"status.get","params":{"a":-Infinity}}',
        b'{"jsonrpc":"2.0","id":1,"method":"status.get","params":{"a":"s-\\ud800"}}',
        b'{"jsonrpc":"2.0","id":1,"method":"status.get","params":{"\\udfff":1}}',
    ],
    ids=[
        "words",
        "list",
        "text",
        "not utf-8",
        "cut",
        "deep",
        "nan",
        "infinity",
        "lone surrogate",
        "lone surrogate key",
    ],
)
def test_a_line_that_is_not_a_json_object_is_unreadable(line: bytes) -> None:
    assert isinstance(parse(line), Unreadable)


@pytest.mark.parametrize(
    ("line", "request_id"),
    [
        (b'{"jsonrpc":"2.0","id":3}', 3),
        (b'{"jsonrpc":"2.0","id":3,"method":"status.get","params":[1]}', 3),
        (b'{"jsonrpc":"1.0","id":"a","method":"status.get"}', "a"),
        (b'{"jsonrpc":"2.0","id":[1],"method":7}', None),
        (b'{"jsonrpc":"2.0","id":[1],"method":"status.get"}', None),
        (b'{"jsonrpc":"2.0","id":true,"method":"status.get"}', None),
        (b'{"jsonrpc":"2.0","id":1.5,"method":"status.get"}', None),
        (b'{"jsonrpc":"2.0","id":null,"method":"status.get"}', None),
    ],
)
def test_an_object_that_is_not_a_request_keeps_its_id_if_it_has_one(
    line: bytes, request_id: object
) -> None:
    found = parse(line)

    assert isinstance(found, NotARequest)
    assert found.id == request_id
    assert not_a_request(found)["error"] == {
        "code": NOT_A_REQUEST,
        "message": found.problem,
    }


def test_a_request_with_no_id_is_a_notification() -> None:
    assert parse(b'{"jsonrpc":"2.0","method":"status.get"}') == Notification(
        "status.get"
    )


def test_a_refusal_is_an_error_with_the_refusal_as_its_data() -> None:
    connection = FakeService().connect()

    line = asyncio.run(answer(connection, Request(1, "status.get", {}))).message

    error = line["error"]
    assert isinstance(error, dict) and isinstance(error["data"], dict)
    assert error["code"] == REFUSED
    assert error["data"]["reason"] == "bad_request"
    assert error["message"] == "The first call on a connection is link.hello."


@pytest.mark.parametrize("method", ["watch.open", "watch.close", "made_up.call"])
def test_the_links_gates_decide_in_their_order(method: str) -> None:
    async def scenario() -> list[object]:
        service = FakeService()
        before = await answer(service.connect(), Request(1, method, {}))
        # A call before hello ends its connection, so hello comes on another.
        connection = service.connect()
        hello = {"protocols": [1], "client": {"name": "test", "version": "1"}}
        await answer(connection, Request(2, "link.hello", hello))
        after = await answer(connection, Request(3, method, {}))
        return [reason_of(before.message), reason_of(after.message)]

    assert asyncio.run(scenario()) == ["bad_request", "not_offered"]


def reason_of(message: JsonObject) -> object:
    error = message["error"]
    assert isinstance(error, dict)
    data = error["data"]
    assert isinstance(data, dict)
    return data["reason"]


def test_a_line_ends_in_one_line_feed_and_holds_no_other() -> None:
    line = line_of({"text": "two\nlines", "word": "café"})

    assert line.endswith(b"\n")
    assert line.count(b"\n") == 1
    assert "café".encode() in line
