"""The parts of a sheet's reads."""

from dataclasses import dataclass

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.sheets import SheetParts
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
