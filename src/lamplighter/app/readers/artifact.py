"""Reads what an artifact is."""

from dataclasses import dataclass

from lamplighter.core import Deleted, Thing
from lamplighter.ports import (
    COLUMN,
    ROW,
    ArtifactLibrary,
    Failure,
    ThingName,
)


@dataclass(frozen=True)
class ArtifactReader:
    """Reads the artifacts, also one that is deleted, by its marks."""

    library: ArtifactLibrary

    async def __call__(self, name: ThingName) -> Thing | Deleted | None | Failure:
        """Give the artifact, titled by its own title."""
        head = await self.library.head(name.id)
        if head is None or isinstance(head, Failure):
            return head
        if head.deleted_at is not None:
            return Deleted(name, head.kept_here)
        if name.at is not None and name.at > head.version:
            return None
        if name.part is not None:
            at = head.version if name.at is None else name.at
            has = await self._has(name.id, at, name.part)
            if has is not True:
                return has or None
        return Thing(name, head.title, head.kept_here, head.outside, str(head.version))

    async def _has(self, artifact_id: str, at: int, part: str) -> bool | Failure:
        # A cell is named by its row and its column, which are beside each
        # other. Only those two are read, however long the artifact is.
        row_id, dot, column_id = part.partition(".")
        row = await self.library.part_at(artifact_id, at, row_id)
        if row is None or isinstance(row, Failure):
            return row or False
        if not dot:
            return True
        column = await self.library.part_at(artifact_id, at, column_id)
        if column is None or isinstance(column, Failure):
            return column or False
        kinds = (row.kind, column.kind)
        return kinds == (ROW, COLUMN) and row.parent == column.parent
