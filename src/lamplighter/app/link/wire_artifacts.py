"""The parts of the read of an artifact, built on the store's database."""

from lamplighter.adapters.markdown_documents import DocumentTyping
from lamplighter.adapters.sqlite import SqliteArtifactLibrary
from lamplighter.app.link.artifact_change import ChangeParts
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.document_typing import TypingParts
from lamplighter.app.link.own_parts import WireSources


def wire_artifacts(sources: WireSources) -> ArtifactParts:
    """Give the parts in the service and in the reader alike: they only read."""
    return ArtifactParts(SqliteArtifactLibrary(sources.stores.connection))


def wire_artifact_changes(sources: WireSources) -> ChangeParts | None:
    """Give what the running service's chats change artifacts with.

    The reader has none, since it refuses every act.
    """
    service = sources.service
    return None if service is None else ChangeParts(service.opened.artifacts)


def wire_document_typing(sources: WireSources) -> TypingParts:
    """Give what turns typing in a document into edits. It keeps nothing."""
    del sources
    return TypingParts(DocumentTyping())
