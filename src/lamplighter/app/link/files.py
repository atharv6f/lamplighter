"""The capability `files`: a file added in pieces, then named by a message."""

from collections.abc import Mapping, Sequence

from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.pieces import Pieces
from lamplighter.core.kept_file import EMPTY, TOO_LARGE, FileReaders, keep_file
from lamplighter.core.link import message_file
from lamplighter.core.session_files import sent_files
from lamplighter.ports import (
    MOST_FILE_BYTES,
    AttachedFile,
    BlobHandle,
    BlobStore,
    Failure,
    SentFile,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

FILE_NOT_HERE = "A file of this message isn't here any more. Add it again."


class FileParts:
    """The files clients are adding, and those that are ready to send."""

    def __init__(self, readers: FileReaders, blobs: BlobStore) -> None:
        """Hold no file yet. `blobs` is where a ready one is saved."""
        self.readers = readers
        self.blobs = blobs
        self.pieces = Pieces(2 * MOST_FILE_BYTES)
        # Every file read since the service started, by its blob's id. Only
        # these can be sent, since a message holds what was read of them.
        self.ready: dict[str, AttachedFile] = {}


async def file_add(
    context: LinkContext, params: records.FileAddParams
) -> records.FileAddReturns | Refusal | Failure:
    """Take one piece of a file, and read the file with the last.

    Refused with `bad_file` when it is empty, cannot be opened or is too large. A
    piece out of order is `bad_request`, and the client starts it over.
    """
    parts = context.own.get(FileParts)
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    if params.size == 0:
        return refusal("bad_file", EMPTY)
    if params.size > MOST_FILE_BYTES:
        return refusal("bad_file", TOO_LARGE)
    held = parts.pieces.add(params.upload, params.size, params.offset, params.base64)
    if isinstance(held, Refusal):
        return held
    if len(held) < params.size:
        return records.FileAddReturns(received=len(held), file=None, at_pos=head)
    file = await keep_file(parts.readers, parts.blobs, params.name, bytes(held))
    if isinstance(file, Failure):
        if file.kind in ("invalid_input", "denied", "too_large"):
            return refusal("bad_file", file.message)
        return file
    parts.ready[file.original.sha256] = file
    return records.FileAddReturns(
        received=len(held), file=message_file(file, len(file.pictures)), at_pos=head
    )


async def files_named(
    context: LinkContext,
    ids: Sequence[str] | None,
    own_images: int,
    held: Sequence[SentFile] = (),
    beside: Sequence[int] = (),
) -> tuple[SentFile, ...] | Refusal | Failure:
    """Give the files a message names, each kept until the message is saved.

    `own_images` is how many images it holds itself, which take their room
    first. `held` are the files of the message it is sent in place of, which
    its log keeps, so they need not be added again. `beside` are the lengths
    of what the message links, which shares the files' room.

    Refused as `no_such` when one is not here, as after the service was
    started again: the client then adds it again.
    """
    if not ids:
        return ()
    parts = context.own.get(FileParts)
    by_id = {sent.file.original.sha256: sent.file for sent in held}
    found: list[tuple[AttachedFile, str]] = []
    for name in ids:
        file = by_id.get(name) or parts.ready.get(name)
        kept = False if file is None else await _renewed(parts.blobs, file)
        if isinstance(kept, Failure):
            return kept
        if file is None or not kept:
            return refusal("no_such", FILE_NOT_HERE)
        text = await parts.blobs.get(file.text)
        if isinstance(text, Failure):
            return text
        found.append((file, text.decode()))
    return sent_files(found, own_images, beside)


async def _renewed(blobs: BlobStore, file: AttachedFile) -> bool | Failure:
    # Its blobs may be gone when it was added more than an hour ago.
    for handle in _handles(file):
        held = await blobs.renew(handle)
        if isinstance(held, Failure) or not held:
            return held
    return True


def _handles(file: AttachedFile) -> list[BlobHandle]:
    handles = [file.original, file.text]
    for picture in file.pictures:
        handles.append(picture.image.handle)
        if picture.image.original is not None:
            handles.append(picture.image.original)
    return handles


READS: Mapping[str, ReadHandler] = {"file.add": file_add}
