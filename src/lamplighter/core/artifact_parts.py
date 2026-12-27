"""What a run needs to make, read and change artifacts, handed in together."""

from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.ports import (
    ArtifactForm,
    ArtifactLibrary,
    ArtifactStore,
    ArtifactType,
    WorkbookReader,
)


@dataclass(frozen=True, slots=True)
class ArtifactParts:
    """The artifacts as they are saved and read, and the form of each type.

    A type with no form can't be made, read or changed by a run. `workbooks`
    opens an Excel file of yours that a sheet is made from.
    """

    store: ArtifactStore
    library: ArtifactLibrary
    forms: Mapping[ArtifactType, ArtifactForm]
    workbooks: WorkbookReader
