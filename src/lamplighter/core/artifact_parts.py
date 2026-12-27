"""What a run needs to make, read and change artifacts, handed in together."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from lamplighter.core.page_breaks import PageBreaks
from lamplighter.ports import (
    ArtifactForm,
    ArtifactLibrary,
    ArtifactStore,
    ArtifactType,
)


@dataclass(frozen=True, slots=True)
class ArtifactParts:
    """The artifacts as they are saved and read, and the form of each type.

    A type with no form can't be made, read or changed by a run. `page_breaks`
    is what broke in pages while they were used, which the form of pages reads.
    """

    store: ArtifactStore
    library: ArtifactLibrary
    forms: Mapping[ArtifactType, ArtifactForm]
    page_breaks: PageBreaks = field(default_factory=PageBreaks)
