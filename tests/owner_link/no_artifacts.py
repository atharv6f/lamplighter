"""The artifacts of the tests' link: none was ever made, so each is `no_such`."""

import sqlite3

from lamplighter.adapters.sqlite import SqliteArtifactLibrary
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.core import Deleted, Thing, Things
from lamplighter.ports import ThingName
from tests.loop_kit import Loop
from tests.things_kit import things_with


async def _none_made(name: ThingName) -> Thing | Deleted | None:
    del name
    return None


def no_things(loop: Loop) -> Things:
    """Give the look-up, which finds no artifact."""
    del loop
    return things_with({"artifact": _none_made})


def artifact_parts(loop: Loop) -> ArtifactParts:
    """Give the read's parts on a database with nothing in it, which is never read."""
    del loop
    return ArtifactParts(SqliteArtifactLibrary(sqlite3.connect(":memory:")))
