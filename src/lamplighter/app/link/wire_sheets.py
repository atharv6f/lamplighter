"""The parts of a sheet's reads and of the files made from artifacts."""

from dataclasses import dataclass

from lamplighter.adapters.sqlite import SqliteArtifactLibrary
from lamplighter.app.link.artifact_files import FileMakers
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.sheets import SheetParts
from lamplighter.app.page_files import PageFiles
from lamplighter.app.sheet_files import SheetFiles
from lamplighter.ports import SheetCalculator, WorkbookWriter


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
    built = sources.built.find(SheetSource)
    if built is None:
        return None
    sheets = SheetFiles(built.calculator, built.writer)
    library = SqliteArtifactLibrary(sources.stores.connection)
    return FileMakers(
        {
            ("sheet", "excel"): sheets.excel,
            ("sheet", "csv"): sheets.csv,
            ("page", "web_page"): PageFiles(library, built.calculator).web_page,
        }
    )
