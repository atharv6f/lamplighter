"""What a run needs to work with artifacts and their comments, handed in together."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from lamplighter.core.page_breaks import PageBreaks
from lamplighter.ports import (
    ArtifactComments,
    ArtifactForm,
    ArtifactLibrary,
    ArtifactStore,
    ArtifactType,
    WordReader,
    WorkbookReader,
)


@dataclass(frozen=True, slots=True)
class ArtifactParts:
    """The artifacts as they are saved and read, their comments and each type's form.

    A type with no form can't be made, read or changed by a run. `workbooks`
    and `words` open a file of yours that a sheet or a document is made from.
    `page_breaks` is what broke in pages while they were used, which the form of
    pages reads.
    """

    store: ArtifactStore
    library: ArtifactLibrary
    comments: ArtifactComments
    forms: Mapping[ArtifactType, ArtifactForm]
    workbooks: WorkbookReader
    words: WordReader
    page_breaks: PageBreaks = field(default_factory=PageBreaks)
