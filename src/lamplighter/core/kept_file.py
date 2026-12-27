"""Reads a file that came in once, and keeps it for a message to name."""

import asyncio
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from lamplighter.core.kept_image import ORIGINAL
from lamplighter.core.tool_step import SAVED_TEXT
from lamplighter.core.word_text import word_text
from lamplighter.core.workbook_text import workbook_text
from lamplighter.ports import (
    MOST_FILE_BYTES,
    MOST_FILE_CHARS,
    MOST_FILE_NAME,
    ArtifactForm,
    AttachedFile,
    BlobStore,
    DrawnPage,
    Failure,
    FailureKind,
    ImagePart,
    PagePicture,
    PageStart,
    PdfReader,
    WordReader,
    WorkbookReader,
)

_SOURCE = "kept_file"
# Where a PDF's mark may stand: some have other bytes before it, and every
# reader takes them.
_PDF_MARK_WITHIN = 1_024
# The most places given for the pages of a long PDF.
_MOST_STARTS = 20
# How an Excel or Word file starts: as a zip, or, before 2007 and with a
# password, as a kind of its own. The reader says what it is once it is open.
_OFFICE = (b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
_WORKBOOK_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_WORKBOOK_NAMES = (".xlsx", ".xlsm", ".xltx", ".xls")
_WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_WORD_NAMES = (".docx", ".docm", ".dotx", ".doc")
# The letters of text from an old Windows program, which is not UTF-8.
_OLD_TEXT = "cp1252"
# What no text holds. A program's file or an archive does, all over it.
_NOT_TEXT = re.compile(r"[\0-\x08\x0e-\x1a\x1c-\x1f\x7f]")
# What a line of text can't show, or shows as something else: control characters,
# line ends, marks that turn the reading order round, and half characters.
_UNSEEN = re.compile(
    r"[\0-\x1f\x7f-\x9f\u200e\u200f\u2028-\u202e\u2066-\u2069\ud800-\udfff]+"
)

NOT_TAKEN = (
    "This kind of file can't be opened."
    " PDFs, Word and Excel files, images and text files can."
)
EMPTY = "This file is empty."
NO_WORDS = "This Word file has no text, only pictures or the like."
TOO_LARGE = f"This file is over {MOST_FILE_BYTES // 1_000_000} MB."
TOO_MUCH_TEXT = "This file holds too much text to open."


@dataclass(frozen=True, slots=True)
class FileReaders:
    """What opens the files that are no plain text.

    A Word file's text is written the way `documents` writes a document.
    """

    pdfs: PdfReader
    workbooks: WorkbookReader
    words: WordReader
    documents: ArtifactForm


async def keep_file(
    readers: FileReaders, blobs: BlobStore, name: str, data: bytes
) -> AttachedFile | Failure:
    """Give what the file holds, once it and its text are in the blob store.

    What it is goes by its bytes, and for an Excel or Word file by its name too.
    `invalid_input`, `denied` and `too_large` say the file itself is why, so
    the same bytes never do better. After any other failure they may.
    """
    if not data:
        return _refused("invalid_input", EMPTY)
    if len(data) > MOST_FILE_BYTES:
        return _refused("too_large", TOO_LARGE)
    text = _text_of(data)
    # A text about PDFs may name the mark near its start.
    near = b"%PDF-" in data[:_PDF_MARK_WITHIN] and text is None
    if near or data.startswith(b"%PDF-"):
        return await _keep_pdf(readers.pdfs, blobs, name, data)
    if data.startswith(_OFFICE):
        return await _keep_office(readers, blobs, name, data)
    if text is None:
        return _refused("invalid_input", NOT_TAKEN)
    if len(text) > MOST_FILE_CHARS:
        return _refused("too_large", TOO_MUCH_TEXT)
    original = await blobs.put(data, ORIGINAL)
    saved = await blobs.put(text.encode(), SAVED_TEXT)
    if isinstance(original, Failure):
        return original
    if isinstance(saved, Failure):
        return saved
    return AttachedFile(plain_name(name), "text", original, saved, len(text))


async def keep_page(
    reader: PdfReader, blobs: BlobStore, file: AttachedFile, page: int
) -> ImagePart | Failure:
    """Give one page of a PDF kept before as an image, once that is kept too."""
    data = await blobs.get(file.original)
    if isinstance(data, Failure):
        return data
    drawn = await reader.draw(data, page)
    if isinstance(drawn, Failure):
        return drawn
    return await _kept_picture(blobs, drawn)


def plain_name(name: str) -> str:
    """Give a file's name without its folder, or anything a line can't show."""
    last = _UNSEEN.sub(" ", PurePosixPath(name).name).strip()
    return last[:MOST_FILE_NAME] or "file"


async def _keep_pdf(
    reader: PdfReader, blobs: BlobStore, name: str, data: bytes
) -> AttachedFile | Failure:
    found = await reader.read(data)
    if isinstance(found, Failure):
        return found
    text, starts = _joined(found.texts)
    pictures: list[PagePicture] = []
    for drawn in found.drawn:
        image = await _kept_picture(blobs, drawn)
        if isinstance(image, Failure):
            return image
        pictures.append(PagePicture(drawn.number, image))
    original = await blobs.put(data, "application/pdf")
    saved = await blobs.put(text.encode(), SAVED_TEXT)
    if isinstance(original, Failure):
        return original
    if isinstance(saved, Failure):
        return saved
    return AttachedFile(
        name=plain_name(name),
        kind="pdf",
        original=original,
        text=saved,
        characters=len(text),
        pages=len(found.texts),
        starts=starts,
        pictures=tuple(pictures),
    )


async def _keep_office(
    readers: FileReaders, blobs: BlobStore, name: str, data: bytes
) -> AttachedFile | Failure:
    # Archives start the same way, so here the name decides.
    if name.lower().endswith(_WORKBOOK_NAMES):
        return await _keep_workbook(readers.workbooks, blobs, name, data)
    if name.lower().endswith(_WORD_NAMES):
        return await _keep_word(readers, blobs, name, data)
    return _refused("invalid_input", NOT_TAKEN)


async def _keep_workbook(
    reader: WorkbookReader, blobs: BlobStore, name: str, data: bytes
) -> AttachedFile | Failure:
    found = await reader.read(data)
    if isinstance(found, Failure):
        return found
    if not any(tab.cells for tab in found.tabs):
        return _refused("invalid_input", EMPTY)
    # A large file takes seconds, in which the service must do other things.
    text = await asyncio.to_thread(workbook_text, found)
    if len(text) > MOST_FILE_CHARS:
        return _refused("too_large", TOO_MUCH_TEXT)
    original = await blobs.put(data, _WORKBOOK_TYPE)
    saved = await blobs.put(text.encode(), SAVED_TEXT)
    if isinstance(original, Failure):
        return original
    if isinstance(saved, Failure):
        return saved
    return AttachedFile(plain_name(name), "workbook", original, saved, len(text))


async def _keep_word(
    readers: FileReaders, blobs: BlobStore, name: str, data: bytes
) -> AttachedFile | Failure:
    found = await word_text(readers.words, readers.documents, data)
    if isinstance(found, Failure):
        return found
    if not found.text:
        return _refused("invalid_input", NO_WORDS if found.left_out else EMPTY)
    text = found.text
    if found.left_out:
        text = f"{text}\n\n[Not shown here: {', '.join(found.left_out)}]"
    if len(text) > MOST_FILE_CHARS:
        return _refused("too_large", TOO_MUCH_TEXT)
    original = await blobs.put(data, _WORD_TYPE)
    saved = await blobs.put(text.encode(), SAVED_TEXT)
    if isinstance(original, Failure):
        return original
    if isinstance(saved, Failure):
        return saved
    return AttachedFile(plain_name(name), "word", original, saved, len(text))


async def _kept_picture(blobs: BlobStore, drawn: DrawnPage) -> ImagePart | Failure:
    # The large one is kept as its original, for a closer look at a part of it.
    large = await blobs.put(drawn.large.data, drawn.large.media_type)
    if isinstance(large, Failure):
        return large
    handle = await blobs.put(drawn.image.data, drawn.image.media_type)
    if isinstance(handle, Failure):
        return handle
    return ImagePart(handle, drawn.image.width, drawn.image.height, large)


def _joined(texts: Sequence[str]) -> tuple[str, tuple[PageStart, ...]]:
    """Give the pages as one text, each under its number, and where some start."""
    every = -(-len(texts) // _MOST_STARTS)
    parts: list[str] = []
    starts: list[PageStart] = []
    offset = 0
    for page, text in enumerate(texts, 1):
        part = f"[Page {page}]\n{text}\n\n" if text else f"[Page {page}, no text]\n\n"
        if (page - 1) % every == 0:
            starts.append(PageStart(page, offset))
        parts.append(part)
        offset += len(part)
    return "".join(parts), tuple(starts)


def _text_of(data: bytes) -> str | None:
    """Give the file as text, or None when it is something else."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = _decoded(data, "utf-16")
    else:
        text = _decoded(data, "utf-8-sig")
        text = _decoded(data, _OLD_TEXT) if text is None else text
    if text is None or _NOT_TEXT.search(text):
        return None
    return text.replace("\r\n", "\n")


def _decoded(data: bytes, coding: str) -> str | None:
    try:
        return data.decode(coding)
    except UnicodeDecodeError:
        return None


def _refused(kind: FailureKind, message: str) -> Failure:
    return Failure(kind, "none", message, _SOURCE)
