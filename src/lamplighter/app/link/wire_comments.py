"""The parts of the comments on artifacts, for the link."""

from lamplighter.adapters import XlsxWorkbooks
from lamplighter.adapters.docx_reader import CHILD as WORD_CHILD
from lamplighter.adapters.docx_reader import DocxReader
from lamplighter.adapters.ironcalc_calculator import CHILD as SHEET_CHILD
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.openpyxl_workbooks import CHILD, OpenpyxlReader
from lamplighter.adapters.seatbelt import opener_wall
from lamplighter.adapters.sqlite import (
    SqliteArtifactComments,
    SqliteArtifactStore,
)
from lamplighter.app.link.comments import CommentsLink
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.wire_library import wire_library
from lamplighter.core import ArtifactParts
from lamplighter.core.sheet_excel import ExcelMaker


def wire_comments(sources: WireSources) -> CommentsLink:
    """Give the service's own stores, or stores to read from in the reader.

    The reader refuses every act, so nothing is ever saved through its
    stores, and it has no forms, so it names no part.
    """
    service = sources.service
    if service is not None:
        opened, wake_lanes = service.opened, service.wake_lanes

        def changed() -> None:
            opened.signals.collections_changed(("artifacts", "comments"))
            wake_lanes()

        return CommentsLink(opened.artifacts, changed)
    connection, clock = sources.stores.connection, sources.clock
    config = sources.config
    largest = config.store.max_record_bytes
    sheets = opener_wall(str(CHILD), config.store.dir, config.protected)
    words = opener_wall(str(WORD_CHILD), config.store.dir, config.protected)
    sums = opener_wall(str(SHEET_CHILD), config.store.dir, config.protected)
    artifacts = ArtifactParts(
        SqliteArtifactStore(connection, clock, largest),
        wire_library(sources),
        SqliteArtifactComments(connection, clock, largest),
        {},
        OpenpyxlReader(sheets),
        DocxReader(words),
        ExcelMaker(IronCalcCalculator(sums), XlsxWorkbooks()),
    )
    return CommentsLink(artifacts, lambda: None)
