"""What the capability `files` is given: the readers and the blob store."""

from dataclasses import dataclass

from lamplighter.app.link.files import FileParts
from lamplighter.app.link.own_parts import WireSources
from lamplighter.core.kept_file import FileReaders


@dataclass(frozen=True)
class FileSource:
    """What opens the files, built by `app/main.py`."""

    readers: FileReaders


def wire_files(sources: WireSources) -> FileParts | None:
    """Give the parts in the service, and none in the reader, which saves nothing."""
    built = sources.built.find(FileSource)
    if sources.service is None or built is None:
        return None
    return FileParts(built.readers, sources.service.opened.stores.blobs)
