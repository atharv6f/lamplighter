"""The parts of a search, built on the process's stores."""

from lamplighter.adapters.sqlite import (
    SqliteArtifactLibrary,
    SqliteDeletedStore,
    SqliteJobStore,
    SqliteLinkStore,
    SqliteSessionSearch,
)
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.search import SearchParts
from lamplighter.app.link.wire_memory import wire_memory


def wire_search(sources: WireSources) -> SearchParts:
    """Give the parts in the service and in the reader alike: a search only reads."""
    connection = sources.stores.connection
    return SearchParts(
        sessions=SqliteSessionSearch(connection),
        artifacts=SqliteArtifactLibrary(connection),
        links=SqliteLinkStore(connection),
        deleted=SqliteDeletedStore(connection),
        memory=wire_memory(sources).store,
        jobs=SqliteJobStore(connection),
        configs=sources.configs,
        rollout=sources.rollout,
    )
