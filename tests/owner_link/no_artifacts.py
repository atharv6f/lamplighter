"""The artifacts of the tests' link: none was ever made, so each is `no_such`."""

import sqlite3

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.markdown_documents import DocumentTyping
from lamplighter.adapters.sqlite import (
    SqliteArtifactComments,
    SqliteArtifactLibrary,
    SqliteArtifactStore,
)
from lamplighter.adapters.sqlite.database import (
    ARTIFACTS_LAYOUT,
    CHANGES_LAYOUT,
    DELETED_LAYOUT,
    KEPT_HERE_NAME_LAYOUT,
)
from lamplighter.app.chat import Connectors
from lamplighter.app.link.artifact_change import ChangeParts
from lamplighter.app.link.artifact_files import FileMakers
from lamplighter.app.link.artifact_sends import SendParts
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.came_back import CameBackParts
from lamplighter.app.link.document_typing import TypingParts
from lamplighter.app.link.handed_calls import HandedCallParts
from lamplighter.app.link.sheets import SheetParts
from lamplighter.core import Deleted, Thing, Things
from lamplighter.core import artifact_parts as core
from lamplighter.ports import ArtifactSend, Failure, ThingName
from tests.loop_kit import Loop
from tests.sheet_kit import NO_EXCEL
from tests.things_kit import things_with


async def _none_made(name: ThingName) -> Thing | Deleted | None:
    del name
    return None


def no_things(loop: Loop) -> Things:
    """Give the look-up, which finds no artifact."""
    del loop
    return things_with({"artifact": _none_made})


def sheet_parts(loop: Loop) -> SheetParts:
    """Give the calculator of a sheet's reads, which finds no sheet to work out."""
    del loop
    return SheetParts(IronCalcCalculator(()))


def change_parts(loop: Loop) -> ChangeParts:
    """Give what changes an artifact, on a database with none in it."""
    connection = sqlite3.connect(":memory:")
    store = SqliteArtifactStore(connection, loop.deps.clock, 1_000)
    return ChangeParts(
        core.ArtifactParts(
            store,
            SqliteArtifactLibrary(connection),
            SqliteArtifactComments(connection, loop.deps.clock, 1_000),
            {},
            FakeWorkbookReader(),
            FakeWordReader(),
            NO_EXCEL,
        )
    )


def typing_parts(loop: Loop) -> TypingParts:
    """Give what works typing out, which finds no document to type in."""
    del loop
    return TypingParts(DocumentTyping())


def file_makers(loop: Loop) -> FileMakers:
    """Give no maker of a file, since there is no artifact to make one from."""
    del loop
    return FileMakers({})


def artifact_parts(loop: Loop) -> ArtifactParts:
    """Give the read's parts on a database with no artifact in it."""
    del loop
    # The laws read it from more than one thread, one after the other.
    connection = sqlite3.connect(
        ":memory:", check_same_thread=False, isolation_level=None
    )
    for step in (
        *CHANGES_LAYOUT,
        *ARTIFACTS_LAYOUT,
        *DELETED_LAYOUT,
        *KEPT_HERE_NAME_LAYOUT,
    ):
        connection.execute(step)
    return ArtifactParts(SqliteArtifactLibrary(connection))


class _NoSends:
    """The copies of artifacts, of which there are none. Satisfies ArtifactSends."""

    async def of(self, artifact_id: str) -> tuple[ArtifactSend, ...] | Failure:
        """Give no copy."""
        return ()

    async def get(self, send_id: str) -> ArtifactSend | None | Failure:
        """Find no copy."""
        return None


def send_parts(loop: Loop) -> SendParts:
    """Give the copies that were sent out, of which there are none."""
    del loop
    return SendParts(_NoSends(), {})


def handed_call_parts(loop: Loop) -> HandedCallParts:
    """Give no account, so nothing is handed over."""
    del loop
    return HandedCallParts(lambda: (), 1_000)


def came_back_parts(loop: Loop) -> CameBackParts:
    """Give what reads a copy back, which finds no copy to read."""
    return CameBackParts(FakeWordReader(), loop.blobs, Connectors)
