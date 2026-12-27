"""The parts of a sheet's reads and of the files made from artifacts."""

from dataclasses import dataclass

from lamplighter.adapters.sqlite import SqliteArtifactLibrary
from lamplighter.app.link.artifact_files import FileMakers, MakeFile
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.sheets import SheetParts
from lamplighter.app.page_files import PageFiles
from lamplighter.app.sheet_files import SheetFiles
from lamplighter.app.slides_files import SlidesFiles
from lamplighter.ports import ArtifactType, SheetCalculator, WorkbookWriter
from lamplighter.ports.owner_records import ArtifactFile


@dataclass(frozen=True)
class SheetSource:
    """What works out a sheet and what writes an Excel file, built by `app/main.py`."""

    calculator: SheetCalculator
    writer: WorkbookWriter


def wire_sheets(sources: WireSources) -> SheetParts | None:
    """Give the calculator in the service and in the reader alike: it saves nothing."""
    built = sources.built.find(SheetSource)
    return None if built is None else SheetParts(built.calculator)


def wire_artifact_files(sources: WireSources) -> FileMakers | None:
    """Give what makes a file from each type of artifact."""
    makers: dict[tuple[ArtifactType, ArtifactFile], MakeFile] = {}
    if (built := sources.built.find(SheetSource)) is not None:
        sheets = SheetFiles(built.calculator, built.writer)
        makers[("sheet", "excel")] = sheets.excel
        makers[("sheet", "csv")] = sheets.csv
        library = SqliteArtifactLibrary(sources.stores.connection)
        makers[("page", "web_page")] = PageFiles(library, built.calculator).web_page
    if (slides := sources.built.find(SlidesFiles)) is not None:
        makers[("slides", "powerpoint")] = slides.powerpoint
    return FileMakers(makers) if makers else None
