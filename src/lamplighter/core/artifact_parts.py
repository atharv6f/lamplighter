"""What a run needs to work with artifacts and their comments, handed in together."""

from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.ports import (
    ArtifactComments,
    ArtifactForm,
    ArtifactLibrary,
    ArtifactStore,
    ArtifactType,
    WorkbookReader,
)


@dataclass(frozen=True, slots=True)
class ArtifactParts:
    """The artifacts as they are saved and read, their comments and each type's form.

    A type with no form can't be made, read or changed by a run. `workbooks`
    opens an Excel file of yours that a sheet is made from.
    """

    store: ArtifactStore
    library: ArtifactLibrary
    comments: ArtifactComments
    forms: Mapping[ArtifactType, ArtifactForm]
    workbooks: WorkbookReader
