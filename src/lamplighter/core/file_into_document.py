"""Makes the text of a document from a Word file you added, and never touches it."""

from dataclasses import dataclass

from lamplighter.core.word_text import word_text
from lamplighter.ports import (
    ArtifactForm,
    AttachedFile,
    BlobStore,
    Failure,
    WordReader,
)

NOT_WORD = "Only a Word file makes a document. Read the file, and write the text."
NO_TEXT = "The file has no text."


@dataclass(frozen=True, slots=True)
class FileText:
    """A document as a model writes one, and what of the file is not in it."""

    text: str
    left_out: tuple[str, ...]


async def file_into_document(
    reader: WordReader, documents: ArtifactForm, blobs: BlobStore, file: AttachedFile
) -> FileText | str | Failure:
    """Give the text and what is left out of the file, or why it makes none.

    The same file gives the same text each time.
    """
    if file.kind != "word":
        return NOT_WORD
    data = await blobs.get(file.original)
    if isinstance(data, Failure):
        return data
    found = await word_text(reader, documents, data)
    if isinstance(found, Failure):
        return found
    if not found.text:
        return NO_TEXT
    left_out = ", ".join(found.left_out)
    told = (f"Not brought along: {left_out}.",) if left_out else ()
    return FileText(found.text, told)
