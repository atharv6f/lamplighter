"""The parts of the read of an artifact, built on the store's database."""

from lamplighter.adapters.sqlite import SqliteArtifactLibrary
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.own_parts import WireSources


def wire_artifacts(sources: WireSources) -> ArtifactParts:
    """Give the parts in the service and in the reader alike: they only read."""
    return ArtifactParts(SqliteArtifactLibrary(sources.stores.connection))
