"""The parts of the files made from artifacts."""

from dataclasses import dataclass
from datetime import date

from lamplighter.adapters.sqlite import SqliteArtifactLibrary
from lamplighter.app.link.artifact_files import FileMakers, MakeFile
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.wire_sheets import SheetSource
from lamplighter.app.page_files import PageFiles
from lamplighter.app.sheet_files import SheetFiles
from lamplighter.app.slides_files import SlidesFiles
from lamplighter.core.sheet_excel import ExcelMaker
from lamplighter.ports import (
    ArtifactAt,
    ArtifactType,
    DiagramLayout,
    DocumentWriter,
    Failure,
    needs_places,
)
from lamplighter.ports.owner_records import ArtifactFile


@dataclass(frozen=True)
class WordSource:
    """What writes a Word file, built by `app/main.py`."""

    writer: DocumentWriter
    layout: DiagramLayout

    async def word(self, at: ArtifactAt, today: date) -> bytes | Failure:
        """Make the Word file. Nothing in a document depends on the day."""
        del today
        # Only the app can place a diagram. A document without one needs no app.
        if not any(map(needs_places, at.parts)):
            return await self.writer.write(at, {})
        diagrams = await self.layout.lay_out(at.head.artifact_id, at.version)
        if isinstance(diagrams, Failure):
            return diagrams
        return await self.writer.write(at, diagrams)


def wire_artifact_files(sources: WireSources) -> FileMakers | None:
    """Give what makes a file from each type of artifact."""
    makers: dict[tuple[ArtifactType, ArtifactFile], MakeFile] = {}
    if (documents := sources.built.find(WordSource)) is not None:
        makers[("document", "word")] = documents.word
    if (built := sources.built.find(SheetSource)) is not None:
        sheets = SheetFiles(ExcelMaker(built.calculator, built.writer))
        makers[("sheet", "excel")] = sheets.excel
        makers[("sheet", "csv")] = sheets.csv
        library = SqliteArtifactLibrary(sources.stores.connection)
        makers[("page", "web_page")] = PageFiles(library, built.calculator).web_page
    if (slides := sources.built.find(SlidesFiles)) is not None:
        makers[("slides", "powerpoint")] = slides.powerpoint
    return FileMakers(makers) if makers else None
