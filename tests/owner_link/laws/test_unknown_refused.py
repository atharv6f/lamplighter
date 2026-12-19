"""What the service does not know gets a refusal, and the connection stays open.

The one exception is a call before `link.hello`, which ends the connection.
"""

import asyncio
import dataclasses
from typing import Any, Literal, cast, get_origin, get_type_hints

import pytest

from lamplighter.adapters.owner_rpc import Request, answer
from lamplighter.ports import owner_records, owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import OwnerLink, Refusal, connection_ended
from lamplighter.ports.owner_records import LinkHelloReturns
from tests.owner_link.greeted import HELLO, greeted
from tests.owner_link.links import LinkUnderTest
from tests.owner_link.samples import sample_record


def offered_calls(hello: LinkHelloReturns, kind: str) -> list[str]:
    """Give the calls of one kind whose capability the service lists."""
    return [
        name
        for name, row in owner_records.CALLS.items()
        if row.kind == kind and row.capability in hello.capabilities
    ]


def fitting_params(call: str) -> dict[str, Any]:
    """Give made-up params that fit the call."""
    return owner_wire.to_wire(sample_record(owner_records.CALLS[call].params))


async def call(connection: OwnerLink, name: str, params: JsonObject) -> object:
    row = owner_records.CALLS[name]
    method = connection.read if row.kind == "read" else connection.act
    return await method(name, params)


async def still_answers(connection: OwnerLink) -> None:
    status = await connection.read("status.get", {})
    assert not isinstance(status, Refusal), status


def refused_as(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    assert found.effect == "none"
    return found


async def first_call(connection: OwnerLink, kind: str, name: str) -> object:
    if kind == "watch":
        return await connection.watch(None)
    if kind == "read":
        return await connection.read(name, {})
    return await connection.act(name, {"request_id": "q1"})


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        ("read", "status.get"),
        ("read", "made_up.call"),
        ("act", "status.get"),
        ("act", "session.send"),
        ("watch", "watch.open"),
    ],
)
def test_a_call_before_hello_is_refused_and_ends_the_connection(
    link_under_test: LinkUnderTest, kind: str, name: str
) -> None:
    # The one client mistake that ends a connection: a client that skips
    # `link.hello` does not know what it talks to.
    async def scenario() -> None:
        connection = link_under_test.connect()
        refused_as(await first_call(connection, kind, name), "bad_request")
        assert await connection.hello(HELLO) == connection_ended()
        assert await connection.read("status.get", {}) == connection_ended()
        another, _ = await greeted(link_under_test)
        await still_answers(another)

    asyncio.run(scenario())


def test_a_known_call_whose_capability_is_not_listed_is_not_offered(
    link_under_test: LinkUnderTest,
) -> None:
    async def scenario() -> None:
        connection, hello = await greeted(link_under_test)
        unlisted = [
            name
            for name, row in owner_records.CALLS.items()
            if row.kind in ("read", "act") and row.capability not in hello.capabilities
        ]
        # A service that lists every capability has no such call.
        every = set(owner_records.CAPABILITIES)
        assert unlisted or set(hello.capabilities) == every
        for name in unlisted:
            refused_as(
                await call(connection, name, fitting_params(name)), "not_offered"
            )
        await still_answers(connection)

    asyncio.run(scenario())


@pytest.mark.parametrize("name", ["made_up.call", "status", "", "status.get.more"])
def test_a_call_the_service_does_not_know_is_not_offered(
    link_under_test: LinkUnderTest, name: str
) -> None:
    async def scenario() -> None:
        connection, _ = await greeted(link_under_test)
        refused_as(await connection.read(name, {}), "not_offered")
        refused_as(await connection.act(name, {"request_id": "q1"}), "not_offered")
        await still_answers(connection)

    asyncio.run(scenario())


def test_a_read_sent_as_an_act_is_not_offered(link_under_test: LinkUnderTest) -> None:
    async def scenario() -> None:
        connection, _ = await greeted(link_under_test)
        refused_as(
            await connection.act("status.get", {"request_id": "q1"}), "not_offered"
        )
        await still_answers(connection)

    asyncio.run(scenario())


def test_a_field_no_call_has_is_refused_and_named(
    link_under_test: LinkUnderTest,
) -> None:
    async def scenario() -> None:
        connection, hello = await greeted(link_under_test)
        for kind in ("read", "act"):
            for name in offered_calls(hello, kind):
                params = {**fitting_params(name), "made_up_field": 1}
                refused = refused_as(
                    await call(connection, name, params), "bad_request"
                )
                assert "made_up_field" in refused.message.text, name
        await still_answers(connection)

    asyncio.run(scenario())


def test_a_value_no_list_has_is_refused_and_named(
    link_under_test: LinkUnderTest,
) -> None:
    async def scenario() -> None:
        connection, hello = await greeted(link_under_test)
        for kind in ("read", "act"):
            for name in offered_calls(hello, kind):
                for field, params in made_up_values(name):
                    refused = refused_as(
                        await call(connection, name, params), "bad_request"
                    )
                    assert field in refused.message.text, name
        await still_answers(connection)

    asyncio.run(scenario())


def made_up_values(call: str) -> list[tuple[str, dict[str, Any]]]:
    """Give, for each field that takes a list's value, params with a made-up one."""
    record = owner_records.CALLS[call].params
    hints = get_type_hints(record)
    found: list[tuple[str, dict[str, Any]]] = []
    for f in dataclasses.fields(cast(Any, record)):
        hint = hints[f.name]
        if get_origin(getattr(hint, "__value__", hint)) is Literal:
            found.append((f.name, {**fitting_params(call), f.name: "made_up_value"}))
    return found


@pytest.mark.parametrize(
    "params",
    [
        {"protocols": "1", "client": {"name": "test", "version": "1"}},
        {"protocols": [True], "client": {"name": "test", "version": "1"}},
        {"protocols": [1]},
        {"protocols": [1], "client": {"name": "test", "version": "1", "mood": "x"}},
    ],
)
def test_a_hello_of_the_wrong_form_is_refused_and_the_next_one_taken(
    link_under_test: LinkUnderTest, params: dict[str, Any]
) -> None:
    async def scenario() -> None:
        connection = link_under_test.connect()
        wrong = (await answer(connection, Request(1, "link.hello", params))).message
        right = (
            await answer(
                connection, Request(2, "link.hello", owner_wire.to_wire(HELLO))
            )
        ).message
        error = wrong["error"]
        assert isinstance(error, dict) and isinstance(error["data"], dict)
        assert error["data"]["reason"] == "bad_request"
        assert "result" in right

    asyncio.run(scenario())


def test_a_wrong_type_in_a_reads_params_is_refused(
    link_under_test: LinkUnderTest,
) -> None:
    async def scenario() -> None:
        connection, hello = await greeted(link_under_test)
        for name in offered_calls(hello, "read"):
            for field, value in fitting_params(name).items():
                wrong = {**fitting_params(name), field: wrong_type(value)}
                refused_as(await call(connection, name, wrong), "bad_request")
        await still_answers(connection)

    asyncio.run(scenario())


def wrong_type(value: Any) -> Any:
    """Give a value of another JSON type than the one given."""
    return [value] if not isinstance(value, list) else "made-up text"


def test_a_version_the_service_does_not_speak_is_refused(
    link_under_test: LinkUnderTest,
) -> None:
    async def scenario() -> object:
        connection = link_under_test.connect()
        return await connection.hello(dataclasses.replace(HELLO, protocols=(99,)))

    refused = refused_as(asyncio.run(scenario()), "version_not_spoken")
    assert refused.message.text
