"""Every text in every result is marked with who wrote it, and outside text says so."""

import asyncio
import dataclasses
import types
from typing import Any, TypeAliasType, get_args, get_origin, get_type_hints

from lamplighter.ports import owner_records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal
from tests.owner_link.greeted import greeted
from tests.owner_link.links import LinkUnderTest

MARKS = {"text", "source", "unseen", "cut"}


def marked_texts(value: JsonValue) -> list[dict[str, JsonValue]]:
    """Give every object in the value that has the shape of a marked text."""
    if isinstance(value, dict):
        own = [dict(value)] if value.keys() >= MARKS else []
        return own + [found for item in value.values() for found in marked_texts(item)]
    if isinstance(value, list):
        return [found for item in value for found in marked_texts(item)]
    return []


def test_text_the_service_wrote_is_marked_as_the_harness(
    link_under_test: LinkUnderTest,
) -> None:
    link_under_test.world.jobs_file_broke(
        "The jobs file has a made-up error on line 3."
    )

    async def scenario() -> JsonValue:
        connection, _ = await greeted(link_under_test)
        status = await connection.read("status.get", {})
        assert not isinstance(status, Refusal), status
        return dict(status)

    status = asyncio.run(scenario())

    texts = marked_texts(status)
    assert [t["text"] for t in texts] == [
        "The jobs file has a made-up error on line 3."
    ]
    assert [t["source"] for t in texts] == ["harness"]


def test_every_text_of_a_refusal_is_marked(link_under_test: LinkUnderTest) -> None:
    async def scenario() -> Refusal:
        connection, _ = await greeted(link_under_test)
        refused = await connection.read("made_up.call", {})
        assert isinstance(refused, Refusal)
        return refused

    refused = asyncio.run(scenario())

    assert refused.message.source == "harness"
    assert refused.message.text


def records_in(hint: Any) -> list[type]:
    """Give the records a type names, through lists, tables, options and unions."""
    if hint is JsonValue:
        return []
    if isinstance(hint, TypeAliasType):
        tagged = owner_records.UNIONS.get(hint.__name__)
        return list(tagged.cases.values()) if tagged else records_in(hint.__value__)
    if isinstance(hint, type) and dataclasses.is_dataclass(hint):
        return [hint]
    return [found for arg in get_args(hint) for found in records_in(arg)]


def records_a_client_reads() -> set[type]:
    """Give every record that a result or a stream message can hold."""
    todo: list[type] = [row.returns for row in owner_records.CALLS.values()]
    todo += owner_records.MESSAGES.values()
    seen: set[type] = set()
    while todo:
        record = todo.pop()
        if record not in seen:
            seen.add(record)
            todo += [
                r for hint in get_type_hints(record).values() for r in records_in(hint)
            ]
    return seen


def test_every_text_field_a_client_reads_is_a_marked_text() -> None:
    # A client shows no text that does not say who wrote it, so no record it
    # reads holds such text as a bare string. The bare strings that remain
    # are ids, names, times and the like, never words for the owner. A field
    # that holds an id under such a name has the id's own type, not `str`.
    shown_words = {"message", "text", "summary", "statement", "line", "problem"}
    for record in records_a_client_reads() - {owner_records.MarkedText}:
        for name, hint in get_type_hints(record).items():
            while get_origin(hint) in (types.UnionType, tuple):
                hint = get_args(hint)[0]
            assert not (name in shown_words and hint is str), (
                f"{record.__name__}.{name}"
            )
