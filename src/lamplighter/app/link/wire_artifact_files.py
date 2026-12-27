"""The parts of the files made from artifacts."""

from dataclasses import dataclass
from datetime import date

from lamplighter.app.link.artifact_files import FileMakers
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.wire_sheets import SheetSource
from lamplighter.app.sheet_files import SheetFiles
from lamplighter.ports import ArtifactAt, DocumentWriter, Failure


@dataclass(frozen=True)
class WordSource:
    """What writes a Word file, built by `app/main.py`."""

    writer: DocumentWriter

    async def word(self, at: ArtifactAt, today: date) -> bytes | Failure:
        """Make the Word file. Nothing in a document depends on the day."""
        del today
        return await self.writer.write(at)


def wire_artifact_files(sources: WireSources) -> FileMakers | None:
    """Give what makes a file from each type of artifact."""
    built = sources.built.find(SheetSource)
    documents = sources.built.find(WordSource)
    if built is None or documents is None:
        return None
    sheets = SheetFiles(built.calculator, built.writer)
    return FileMakers(
        {
            ("document", "word"): documents.word,
            ("sheet", "excel"): sheets.excel,
            ("sheet", "csv"): sheets.csv,
        }
    )
