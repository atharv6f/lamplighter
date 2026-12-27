"""A plain picture of an artifact, to hold the real store against.

It keeps a whole copy of every version and works out each edit on lists,
so it shares no way of thinking with the store's rows.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from lamplighter.ports import (
    FIRST,
    LAST,
    ROW,
    AddPart,
    ArtifactAt,
    JsonObject,
    JsonValue,
    Look,
    MovePart,
    ShapePart,
    TakeOutPart,
    WriteCells,
    WritePart,
)

type PlainEdit = AddPart | WritePart | WriteCells | MovePart | ShapePart | TakeOutPart


@dataclass(frozen=True)
class PlainPart:
    """A part without where it is, which the lists say."""

    kind: str
    name: str
    settings: JsonObject
    body: JsonObject


@dataclass(frozen=True)
class PlainVersion:
    """One version, whole: its look, its parts and the parts under each part."""

    look: Look
    parts: Mapping[str, PlainPart] = field(default_factory=dict[str, PlainPart])
    under: Mapping[str | None, tuple[str, ...]] = field(
        default_factory=dict[str | None, tuple[str, ...]]
    )

    def parent(self, part_id: str) -> str | None:
        """Give what the part is under."""
        return next(p for p, below in self.under.items() if part_id in below)

    def tree(self, part_id: str) -> list[str]:
        """Give the part and all that is under it."""
        below = [self.tree(each) for each in self.under.get(part_id, ())]
        return [part_id, *(each for parts in below for each in parts)]

    def after(self, edit: PlainEdit) -> "PlainVersion":
        """Give the version with the edit made."""
        match edit:
            case AddPart():
                body = without_empty(edit.body) if edit.kind == ROW else edit.body
                part = PlainPart(edit.kind, edit.name, edit.settings, body)
                return replace(
                    self,
                    parts={**self.parts, edit.part_id: part},
                    under=self._put(edit.part_id, edit.parent, edit.after),
                )
            case WritePart():
                return self._with(edit.part_id, body=edit.body)
            case WriteCells():
                cells = {**self.parts[edit.part_id].body, **edit.cells}
                return self._with(edit.part_id, body=without_empty(cells))
            case MovePart():
                return replace(
                    self, under=self._put(edit.part_id, edit.parent, edit.after)
                )
            case ShapePart():
                return self._with(edit.part_id, name=edit.name, settings=edit.settings)
            case TakeOutPart():
                return self.without(self.tree(edit.part_id))

    def without(self, gone: list[str]) -> "PlainVersion":
        """Give the version without these parts."""
        return replace(
            self,
            parts={p: part for p, part in self.parts.items() if p not in gone},
            under={
                parent: tuple(p for p in below if p not in gone)
                for parent, below in self.under.items()
                if parent not in gone
            },
        )

    def _with(
        self,
        part_id: str,
        name: str | None = None,
        settings: JsonObject | None = None,
        body: JsonObject | None = None,
    ) -> "PlainVersion":
        part = self.parts[part_id]
        part = PlainPart(
            part.kind,
            part.name if name is None else name,
            part.settings if settings is None else settings,
            part.body if body is None else body,
        )
        return replace(self, parts={**self.parts, part_id: part})

    def _put(
        self, part_id: str, parent: str | None, after: str
    ) -> dict[str | None, tuple[str, ...]]:
        if after == part_id:
            return dict(self.under)
        under = {
            each: tuple(p for p in below if p != part_id)
            for each, below in self.under.items()
        }
        beside = under.get(parent, ())
        if after == FIRST:
            at = 0
        elif after == LAST:
            at = len(beside)
        else:
            at = beside.index(after) + 1
        under[parent] = (*beside[:at], part_id, *beside[at:])
        return under


def without_empty(cells: Mapping[str, JsonValue]) -> JsonObject:
    """Give a row's cells without the empty ones."""
    return {column: cell for column, cell in cells.items() if cell is not None}


def plain_of(artifact: ArtifactAt) -> PlainVersion:
    """Give the plain picture of what the store gives back."""
    under: dict[str | None, tuple[str, ...]] = {}
    for part in artifact.parts:
        under[part.parent] = (*under.get(part.parent, ()), part.part_id)
    parts = {
        part.part_id: PlainPart(part.kind, part.name, part.settings, part.body)
        for part in artifact.parts
    }
    return PlainVersion(artifact.look, parts, under)


def same(one: PlainVersion, other: PlainVersion) -> bool:
    """Say whether two versions hold the same, in the same order."""
    return (one.look, one.parts, _filled(one)) == (
        other.look,
        other.parts,
        _filled(other),
    )


def _filled(version: PlainVersion) -> dict[str | None, tuple[str, ...]]:
    return {parent: below for parent, below in version.under.items() if below}
