"""Works out what an artifact says once edits are saved, without saving them. Pure.

A call may change several places at once, and a later change of it may be in
what an earlier one wrote. So each is worked out on the parts as the ones
before it leave them, and all are saved together.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import cast

from lamplighter.ports import (
    FIRST,
    LAST,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactPart,
    JsonObject,
    JsonValue,
    MovePart,
    SetLook,
    SetTitle,
    ShapePart,
    TakeOutPart,
    WriteCells,
    WritePart,
)


def with_edits(at: ArtifactAt, edits: Sequence[ArtifactEdit]) -> ArtifactAt:
    """Give the artifact as it will be with the edits saved.

    The version stays the one `at` was read at, since that is what each
    further edit must say it was read at. Raises ValueError for an edit that
    names a part or a place that is not there, and for one that goes back to
    an earlier version, whose parts are only in the store.
    """
    tree = _Tree(at.parts)
    for edit in edits:
        match edit:
            case SetLook():
                at = replace(at, look=edit.look)
            case SetTitle():
                at = replace(at, head=replace(at.head, title=edit.title))
            case (
                AddPart()
                | WritePart()
                | WriteCells()
                | MovePart()
                | ShapePart()
                | TakeOutPart()
            ):
                tree.take(edit, at.version)
            case _:
                raise ValueError("an earlier version can't be worked out here")
    return replace(at, parts=tree.in_order())


def edited_parts(edits: Sequence[ArtifactEdit]) -> tuple[str, ...]:
    """Give the ids of the parts the edits name."""
    ids = (getattr(edit, "part_id", None) for edit in edits)
    return tuple(each for each in ids if isinstance(each, str))


class _Tree:
    """The parts by their ids, and the ids under each part in their order."""

    def __init__(self, parts: Sequence[ArtifactPart]) -> None:
        self._parts = {part.part_id: part for part in parts}
        self._under: dict[str | None, list[str]] = {None: []}
        for part in parts:
            self._under.setdefault(part.parent, []).append(part.part_id)

    def in_order(self) -> tuple[ArtifactPart, ...]:
        """Give the parts in reading order, each before those under it."""
        found: list[ArtifactPart] = []
        left = list(reversed(self._under[None]))
        while left:
            part_id = left.pop()
            found.append(self._parts[part_id])
            left += reversed(self._under.get(part_id, []))
        return tuple(found)

    def take(
        self,
        edit: AddPart | WritePart | WriteCells | MovePart | ShapePart | TakeOutPart,
        version: int,
    ) -> None:
        """Make one edit."""
        if isinstance(edit, AddPart):
            self._add(edit, version)
            return
        part = self._parts.get(edit.part_id)
        if part is None:
            raise ValueError(f"no part {edit.part_id} is there")
        match edit:
            case WritePart():
                self._parts[part.part_id] = replace(part, body=edit.body)
            case WriteCells():
                self._parts[part.part_id] = _with_cells(part, edit.cells)
            case ShapePart():
                self._parts[part.part_id] = replace(
                    part, name=edit.name, settings=edit.settings
                )
            case MovePart():
                self._under[part.parent].remove(part.part_id)
                self._put(part.part_id, edit.parent, edit.after)
                self._parts[part.part_id] = replace(part, parent=edit.parent)
            case TakeOutPart():
                self._under[part.parent].remove(part.part_id)
                self._forget(part.part_id)

    def _add(self, edit: AddPart, version: int) -> None:
        self._put(edit.part_id, edit.parent, edit.after)
        self._parts[edit.part_id] = ArtifactPart(
            part_id=edit.part_id,
            kind=edit.kind,
            parent=edit.parent,
            name=edit.name,
            settings=edit.settings,
            body=edit.body,
            layout_since=version,
            contents_since=version,
        )

    def _put(self, part_id: str, parent: str | None, after: str) -> None:
        if parent is not None and parent not in self._parts:
            raise ValueError(f"no part {parent} is there")
        beside = self._under.setdefault(parent, [])
        if after == FIRST:
            beside.insert(0, part_id)
        elif after == LAST:
            beside.append(part_id)
        else:
            beside.insert(beside.index(after) + 1, part_id)

    def _forget(self, part_id: str) -> None:
        for under in self._under.pop(part_id, []):
            self._forget(under)
        del self._parts[part_id]


def _with_cells(part: ArtifactPart, cells: Mapping[str, JsonValue]) -> ArtifactPart:
    body = {**part.body, **cells}
    return replace(part, body={key: v for key, v in body.items() if v is not None})


def object_in(text: str) -> JsonObject:
    """Give the fields of a text that is an object, and none of any other text."""
    try:
        value: object = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    return cast(JsonObject, value) if isinstance(value, dict) else {}
