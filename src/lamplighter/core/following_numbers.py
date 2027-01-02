"""Reads artifacts with each number in a document as its sheet has it now.

The text keeps the words the number had when it was written. Whoever reads the
artifact, the app, a file or a model, gets it through here and sees it follow.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date

from lamplighter.core.artifact_tabs import held_as
from lamplighter.core.sheet import SheetTable
from lamplighter.core.sheet_beside import tables_of
from lamplighter.core.sheet_numbers import (
    NUMBER,
    numbers_in,
    part_with_each_number,
)
from lamplighter.core.sheet_shown import worked_shown
from lamplighter.core.sheet_values import work_out
from lamplighter.ports import (
    ROW,
    ArtifactAt,
    ArtifactHead,
    ArtifactLibrary,
    ArtifactPart,
    ArtifactVersion,
    Failure,
    FoundArtifact,
    JsonObject,
    SavedLookUp,
    SheetCalculator,
    YourHand,
)


@dataclass(frozen=True, slots=True)
class FollowingNumbers:
    """A library whose documents say what their sheets work out. An ArtifactLibrary.

    `today` is the day it is for you, which a sheet's formula may ask for. A number
    that is gone, or can't be worked out, keeps the words it was written with.
    """

    library: ArtifactLibrary
    calculator: SheetCalculator
    today: Callable[[], date]

    async def head(self, artifact_id: str) -> ArtifactHead | None | Failure:
        """Give what the artifact is, without its parts."""
        return await self.library.head(artifact_id)

    async def get(self, artifact_id: str) -> ArtifactAt | None | Failure:
        """Give the artifact as it is now."""
        return await self._followed(await self.library.get(artifact_id))

    async def get_at(
        self, artifact_id: str, version: int
    ) -> ArtifactAt | None | Failure:
        """Give the artifact as it was at a version."""
        return await self._followed(await self.library.get_at(artifact_id, version))

    async def part_at(
        self, artifact_id: str, version: int, part_id: str
    ) -> ArtifactPart | None | Failure:
        """Give one part as it was at a version, or None when it was not there."""
        part = await self.library.part_at(artifact_id, version, part_id)
        if not isinstance(part, ArtifactPart) or not any(numbers_in(part.body)):
            return part
        at = await self.get_at(artifact_id, version)
        if not isinstance(at, ArtifactAt):
            return at
        return next((each for each in at.parts if each.part_id == part_id), None)

    async def versions(self, artifact_id: str) -> tuple[ArtifactVersion, ...] | Failure:
        """Give every version, newest first."""
        return await self.library.versions(artifact_id)

    async def your_hand(self, artifact_id: str, version: int) -> YourHand | Failure:
        """Give what you wrote and took out yourself, as it was at a version."""
        return await self.library.your_hand(artifact_id, version)

    async def look_ups(self, artifact_id: str) -> tuple[SavedLookUp, ...] | Failure:
        """Give what last filled the tables of a sheet, in order, or none."""
        return await self.library.look_ups(artifact_id)

    async def all(self, kept_here: bool) -> tuple[ArtifactHead, ...] | Failure:
        """Give every artifact that is not deleted, newest change first."""
        return await self.library.all(kept_here)

    async def with_setting(
        self, name: str, value: str, kept_here: bool
    ) -> tuple[ArtifactHead, ...] | Failure:
        """Give each with a part whose setting `name` is `value`, newest first."""
        return await self.library.with_setting(name, value, kept_here)

    async def mark(self) -> str | Failure:
        """Give the mark of all artifacts together, as they are now."""
        return await self.library.mark()

    async def deleted(self) -> tuple[ArtifactHead, ...] | Failure:
        """Give every deleted artifact not emptied yet, the newest delete first."""
        return await self.library.deleted()

    async def find(
        self, typed: str, limit: int, kept_here: bool
    ) -> tuple[FoundArtifact, ...] | Failure:
        """Give at most `limit` artifacts that hold what was typed."""
        return await self.library.find(typed, limit, kept_here)

    async def _followed(
        self, at: ArtifactAt | None | Failure
    ) -> ArtifactAt | None | Failure:
        if not isinstance(at, ArtifactAt):
            return at
        # A sheet may have 20,000 rows, and none of them follows anything.
        said = [part for part in at.parts if part.kind != ROW]
        wanted = {str(run[NUMBER]) for part in said for run in numbers_in(part.body)}
        if not wanted:
            return at
        found: dict[str, str] = {}
        for _, sheet in held_as(at, "sheet"):
            for table in tables_of(sheet):
                if wanted & {*_named(table)}:
                    found |= await self._worked_out(table)

        def followed(run: JsonObject) -> JsonObject:
            return {**run, "text": found.get(str(run[NUMBER]), str(run["text"]))}

        parts = tuple(part_with_each_number(part, followed) for part in at.parts)
        return replace(at, parts=parts)

    async def _worked_out(self, table: SheetTable) -> Mapping[str, str]:
        """Give each total and each number above a table, as the sheet shows it."""
        today = self.today()
        values = await work_out(self.calculator, table, today)
        if isinstance(values, Failure):
            return {}
        forms = {each.part_id: each.form for each in (*table.columns, *table.numbers)}
        return {
            part_id: worked_shown(value, forms[part_id], today.year)
            for part_id, value in (*values.totals.items(), *values.numbers.items())
        }


def _named(table: SheetTable) -> tuple[str, ...]:
    return tuple(each.part_id for each in (*table.columns, *table.numbers))
