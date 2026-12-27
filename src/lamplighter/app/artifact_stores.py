"""The stores of the artifacts, built together on one store file."""

from dataclasses import dataclass

from lamplighter.ports import ArtifactComments, ArtifactLibrary, ArtifactStore


@dataclass(frozen=True, slots=True)
class ArtifactStores:
    """What changes artifacts, what reads them, and the comments on them."""

    store: ArtifactStore
    library: ArtifactLibrary
    comments: ArtifactComments
