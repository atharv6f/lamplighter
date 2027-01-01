"""The stores of the artifacts, built together on one store file."""

from dataclasses import dataclass

from lamplighter.ports import (
    ArtifactComments,
    ArtifactLibrary,
    ArtifactSends,
    ArtifactStore,
)


@dataclass(frozen=True, slots=True)
class ArtifactStores:
    """What changes artifacts and reads them, their comments, and their sends."""

    store: ArtifactStore
    library: ArtifactLibrary
    comments: ArtifactComments
    sends: ArtifactSends
