"""Finds the numbers in a document that follow a sheet in another tab. Pure.

Such a number is a run of the text with a `number`: the id of a number above a table,
or of a column with a total. A person and a model know it by its name, `Budget!Total`.
"""

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import replace
from typing import cast

from lamplighter.core.sheet_beside import tables_elsewhere
from lamplighter.ports import ArtifactPart, JsonObject, JsonValue

NUMBER = "number"
_PART_ID = re.compile(r"p-[0-9a-f]{12}")


def is_part_id(said: str) -> bool:
    """Say whether a number is named by the id it is saved with."""
    return _PART_ID.fullmatch(said) is not None


def number_names(others: Sequence[ArtifactPart]) -> dict[str, str]:
    """Give what a document can follow in the other tabs: each name by its id."""
    return {
        part_id: f"{table_name}!{name}"
        for table_name, table in tables_elsewhere(others, ()).items()
        for part_id, name in (
            *((c.part_id, c.name) for c in table.columns if c.total is not None),
            *((n.part_id, n.name) for n in table.numbers),
        )
    }


def numbers_in(value: JsonValue) -> Iterator[JsonObject]:
    """Give each run in a part's body that follows a sheet."""
    match value:
        case Mapping():
            if isinstance(value.get(NUMBER), str) and "text" in value:
                yield value
                return
            for each in value.values():
                yield from numbers_in(each)
        case list() | tuple():
            for each in value:
                yield from numbers_in(each)
        case _:
            return


def with_each_number(
    value: JsonValue, changed: Callable[[JsonObject], JsonObject]
) -> JsonValue:
    """Give a part's body with each run that follows a sheet changed."""
    match value:
        case Mapping():
            if isinstance(value.get(NUMBER), str) and "text" in value:
                return changed(value)
            return {
                name: with_each_number(each, changed) for name, each in value.items()
            }
        case list() | tuple():
            return [with_each_number(each, changed) for each in value]
        case _:
            return value


def part_with_each_number(
    part: ArtifactPart, changed: Callable[[JsonObject], JsonObject]
) -> ArtifactPart:
    """Give a part with each run that follows a sheet changed, or as it is."""
    if next(numbers_in(part.body), None) is None:
        return part
    return replace(part, body=cast(JsonObject, with_each_number(part.body, changed)))
