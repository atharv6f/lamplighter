"""The library the app and its files read artifacts from, built on the store."""

from lamplighter.adapters.sqlite import SqliteArtifactLibrary
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.wire_sheets import SheetSource
from lamplighter.app.owner import today_for_you
from lamplighter.core.following_numbers import FollowingNumbers
from lamplighter.ports import ArtifactLibrary


def wire_library(sources: WireSources) -> ArtifactLibrary:
    """Give the library whose documents follow the numbers of their sheets.

    Where no sheet can be worked out, a number keeps the words it was written with.
    """
    library = SqliteArtifactLibrary(sources.stores.connection)
    sheets = sources.built.find(SheetSource)
    if sheets is None:
        return library
    return FollowingNumbers(
        library, sheets.calculator, lambda: today_for_you(sources.folder, sources.clock)
    )
