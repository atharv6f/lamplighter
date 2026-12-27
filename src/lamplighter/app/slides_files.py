"""Makes the PowerPoint file of a deck, from the slides as the app lays them out."""

import asyncio
from dataclasses import dataclass, field
from datetime import date

from lamplighter.ports import ArtifactAt, Failure, SlidesFile, SlidesLayout


@dataclass
class SlidesFiles:
    """Makes the file of a deck, and holds the last one made.

    A file is asked for in pieces, and two files of the same deck differ in the
    time they were made. So each piece is cut from the one that is held.
    """

    layout: SlidesLayout
    writer: SlidesFile
    _made: tuple[tuple[str, int], bytes] | None = field(default=None, init=False)

    async def powerpoint(self, at: ArtifactAt, today: date) -> bytes | Failure:
        """Make the PowerPoint file, with each slide's notes."""
        which = (at.head.artifact_id, at.version)
        if self._made is not None and self._made[0] == which:
            return self._made[1]
        slides = await self.layout.lay_out(*which)
        if isinstance(slides, Failure):
            return slides
        said = {part.part_id: str(part.body.get("notes", "")) for part in at.parts}
        notes = tuple(said.get(each.part_id, "") for each in slides.slides)
        # A long deck takes seconds, and the service must answer others meanwhile.
        file = await asyncio.to_thread(self.writer.write, at.head.title, slides, notes)
        self._made = (which, file)
        return file
