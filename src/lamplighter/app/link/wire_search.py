"""The parts of a search, built on the store's database."""

from lamplighter.adapters.sqlite import SqliteMissedRunSearch, SqliteSessionSearch
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.search import SearchParts


def wire_search(sources: WireSources) -> SearchParts:
    """Give the parts in the service and in the reader alike: a search only reads."""
    connection = sources.stores.connection
    return SearchParts(
        sessions=SqliteSessionSearch(connection),
        missed=SqliteMissedRunSearch(connection),
    )
