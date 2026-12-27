"""The parts of the comments on artifacts, for the link."""

from lamplighter.adapters.sqlite import (
    SqliteArtifactComments,
    SqliteArtifactLibrary,
    SqliteArtifactStore,
)
from lamplighter.app.comment_delete import NO_HELPERS
from lamplighter.app.link.comments import CommentsLink
from lamplighter.app.link.own_parts import WireSources
from lamplighter.core import ArtifactParts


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

        return CommentsLink(opened.artifacts, changed, service.comment_helpers)
    connection, clock = sources.stores.connection, sources.clock
    largest = sources.config.store.max_record_bytes
    artifacts = ArtifactParts(
        SqliteArtifactStore(connection, clock, largest),
        SqliteArtifactLibrary(connection),
        SqliteArtifactComments(connection, clock, largest),
        {},
    )
    return CommentsLink(artifacts, lambda: None, NO_HELPERS)
