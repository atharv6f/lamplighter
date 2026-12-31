"""Numbers of a sheet in a document's text: by id as saved, by name as written."""

from collections.abc import Iterable, Sequence
from dataclasses import replace
from typing import cast

from lamplighter.core.sheet_beside import tables_elsewhere
from lamplighter.core.sheet_formula import plain_name
from lamplighter.core.sheet_numbers import (
    NUMBER,
    is_part_id,
    number_names,
    numbers_in,
    part_with_each_number,
    with_each_number,
)
from lamplighter.ports import ArtifactPart, JsonObject, PartDraft, Unreadable


def by_name(
    parts: Iterable[ArtifactPart], others: Sequence[ArtifactPart]
) -> list[ArtifactPart]:
    """Give parts whose numbers have their names, to be written."""
    names = number_names(others) if others else {}

    def named(run: JsonObject) -> JsonObject:
        return {**run, NUMBER: names.get(str(run[NUMBER]), run[NUMBER])}

    return [part_with_each_number(part, named) for part in parts]


def by_id(
    drafts: Sequence[PartDraft],
    old: Iterable[ArtifactPart],
    others: Sequence[ArtifactPart],
) -> tuple[PartDraft, ...] | Unreadable:
    """Give what was read with each number's id, or which of them there isn't.

    A number that was there says what it said in the `old` parts: a model writes
    it as it was when it read it, and that alone is no change.
    """
    if not any(run for draft in drafts for run in numbers_in(draft.body)):
        return tuple(drafts)
    names = number_names(others)
    ids = _ids(others, names)
    said = {run[NUMBER]: run["text"] for part in old for run in numbers_in(part.body)}
    missing: dict[str, None] = {}

    def found(run: JsonObject) -> JsonObject:
        name = str(run[NUMBER])
        part_id = name if is_part_id(name) else ids.get(plain_name(name))
        if part_id is None:
            missing[name] = None
            return run
        return {**run, NUMBER: part_id, "text": said.get(part_id, run["text"])}

    read = tuple(
        replace(draft, body=cast(JsonObject, with_each_number(draft.body, found)))
        for draft in drafts
    )
    if missing:
        there = ", ".join(names.values()) or "none in another tab"
        return Unreadable(
            tuple(
                f"There is no number {name} in a sheet. The numbers above a table and"
                f" the columns with a total are: {there}."
                for name in missing
            )
        )
    return read


def _ids(others: Sequence[ArtifactPart], names: dict[str, str]) -> dict[str, str]:
    """Give the ids by name. A table alone in its tab has its own name as well."""
    ids: dict[str, str] = {}
    for called, table in tables_elsewhere(others, ()).items():
        for each in (*table.columns, *table.numbers):
            if each.part_id in names:
                name = names[each.part_id].removeprefix(f"{called}!")
                ids[plain_name(f"{table.name}!{name}")] = each.part_id
    return ids | {plain_name(name): part_id for part_id, name in names.items()}


def numbers_gone(
    parts: Iterable[ArtifactPart], others: Sequence[ArtifactPart]
) -> Iterable[str]:
    """Say which numbers follow nothing any more, each with the part it is in."""
    names = number_names(others)
    for part in parts:
        for run in numbers_in(part.body):
            if run[NUMBER] not in names:
                yield (
                    f"{part.part_id}: {run['text']} followed a number of a sheet that"
                    " is gone. Write it as plain text, or follow another number."
                )
