"""What the capability `files` is given: the PDF reader and the blob store."""

from dataclasses import dataclass

from lamplighter.app.link.files import FileParts
from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import PdfReader


@dataclass(frozen=True)
class FileSource:
    """The reader that opens PDFs, built by `app/main.py`."""

    reader: PdfReader


def wire_files(sources: WireSources) -> FileParts | None:
    """Give the parts in the service, and none in the reader, which saves nothing."""
    built = sources.built.find(FileSource)
    if sources.service is None or built is None:
        return None
    return FileParts(built.reader, sources.service.opened.stores.blobs)
