"""The read_file tool: a text file's or a PDF's numbered lines, or an image."""

import asyncio
import os
import re
from dataclasses import replace

from lamplighter.adapters.builtin_tools.image_use import ImageUse
from lamplighter.adapters.builtin_tools.pdf_text import pdf_text
from lamplighter.adapters.builtin_tools.work_paths import (
    MOST_BYTES,
    Refused,
    WorkFolder,
    open_existing,
    path_parts,
    read_up_to,
)
from lamplighter.ports import (
    MOST_IMAGE_BYTES,
    Failure,
    JsonObject,
    ToolResult,
    ToolSpec,
)

MOST_LINES = 2_000
MOST_LINE_CHARS = 2_000
MOST_PDF_CHARS = MOST_BYTES
# Room left under the cap for the last line, so the result is never cut.
_ROOM = 500
# Where a zero byte says a file is not text.
_TEXT_TEST_BYTES = 8_192
_PDF_START = b"%PDF-"
_PDF_SECONDS = 30
# How a PNG, a JPEG, a GIF and a WebP file begin. Dots stand for any byte.
_IMAGE_STARTS = re.compile(rb"\x89PNG|\xff\xd8\xff|GIF8[79]a|RIFF....WEBP", re.DOTALL)
_START_BYTES = 12

_HOW_TO_READ = (
    " A path is relative to the work folder. Use offset to start at a later line"
    f" and limit to give fewer lines. Gives at most {MOST_LINES} lines, and at most"
    f" {MOST_LINE_CHARS} characters of a line."
)

# With no model that sees images.
SPEC = ToolSpec(
    name="read_file",
    description=(
        "Read a text file or a PDF in the work folder. Gives its lines with their"
        " numbers, and a last line that says which lines these are and how"
        f" to read on.{_HOW_TO_READ}"
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "path": {"type": "string", "minLength": 1, "maxLength": 4_096},
            "offset": {"type": "integer", "minimum": 1},
            "limit": {"type": "integer", "minimum": 1, "maximum": MOST_LINES},
        },
        "required": ["path"],
        "additionalProperties": False,
    },
)

SPEC_WITH_IMAGES = replace(
    SPEC,
    description=(
        "Read a text file, a PDF or an image in the work folder. Text comes as"
        " lines with their numbers, and a last line that says which lines these"
        f" are and how to read on.{_HOW_TO_READ}"
    ),
)


async def read_file(
    work: WorkFolder,
    arguments: JsonObject,
    cap: int,
    images: ImageUse | None,
    pdf_wall: tuple[str, ...],
) -> ToolResult:
    """Give the lines the arguments ask for, or an error result.

    `cap` is the tool's output cap. A PDF's lines are those of its text. An
    image is given as itself, unless `images` is None. `pdf_wall` goes before the
    command that opens a PDF.
    """
    path, offset, limit = (
        arguments.get("path"),
        arguments.get("offset", 1),
        arguments.get("limit", MOST_LINES),
    )
    if not (
        isinstance(path, str)
        and type(offset) is int
        and type(limit) is int
        and offset >= 1
        and 1 <= limit <= MOST_LINES
    ):
        return _error(
            "read_file needs a path, an offset from 1 and a limit from 1"
            f" to {MOST_LINES}."
        )
    data = await asyncio.to_thread(_bytes_of, work, path)
    if isinstance(data, ToolResult):
        return data
    if _IMAGE_STARTS.match(data):
        return await _image(path, data, images)
    if data.startswith(_PDF_START):
        read = await pdf_text(data, MOST_PDF_CHARS, _PDF_SECONDS, pdf_wall)
        if isinstance(read, Failure):
            return _error(f"{path}: {read.message}")
        if not read.text:
            return _error(f"{path} holds no text. Its pages may be pictures.")
        cut = f"\n[The text after {MOST_PDF_CHARS} characters is left out.]"
        data = (read.text + (cut if read.cut else "")).encode()
    elif b"\0" in data[:_TEXT_TEST_BYTES]:
        reads = "text and PDFs" if images is None else "text, PDFs and images"
        return _error(f"{path} is not a text file. read_file reads {reads}.")
    if not data:
        return ToolResult(f"{path} is empty.", False, "none")
    return _lines(path, data, offset, limit, cap)


def _bytes_of(work: WorkFolder, path: str) -> bytes | ToolResult:
    parts = path_parts(path, work.root)
    if isinstance(parts, Refused):
        return _error(parts.text)
    found = open_existing(work, parts, path)
    if isinstance(found, Refused):
        return _error(found.text)
    if found is None:
        return _error(f"There is no file at {path}.")
    size = os.fstat(found).st_size
    is_image = _IMAGE_STARTS.match(os.pread(found, _START_BYTES, 0)) is not None
    most = MOST_IMAGE_BYTES if is_image else MOST_BYTES
    data = read_up_to(found, most)
    if len(data) > most and is_image:
        return _error(f"{path} is an image of over {most} bytes, too large to open.")
    if len(data) > most:
        return _error(
            f"{path} is {max(size, len(data))} bytes. read_file reads files of up to"
            f" {most} bytes. Search it with search_files, or read part of it"
            " with a command."
        )
    return data


async def _image(path: str, data: bytes, images: ImageUse | None) -> ToolResult:
    if images is None:
        return _error(f"{path} is an image, and your model can't see images.")
    kept = await images.keep(data)
    if isinstance(kept, Failure):
        return _error(f"{path}: {kept.message}")
    return ToolResult(f"{path} is an image.", False, "none", images=(kept,))


def _lines(path: str, data: bytes, offset: int, limit: int, cap: int) -> ToolResult:
    lines = data.decode("utf-8", errors="replace").split("\n")
    if data.endswith(b"\n"):
        lines.pop()
    total = len(lines)
    if offset > total:
        return _error(f"{path} has {total} lines. offset={offset} is past the end.")
    shown: list[str] = []
    used = 0
    for number in range(offset, min(offset + limit, total + 1)):
        line = _numbered(number, lines[number - 1])
        added = len(line) + (1 if shown else 0)
        if shown and used + added > cap - _ROOM:
            break
        shown.append(line)
        used += added
    last = offset + len(shown) - 1
    where = (
        "That is the end of the file."
        if last == total
        else f"Use offset={last + 1} to continue."
    )
    shown.append(f"[Lines {offset} to {last} of {total}. {where}]")
    return ToolResult("\n".join(shown), False, "none")


def _numbered(number: int, line: str) -> str:
    if len(line) > MOST_LINE_CHARS:
        more = len(line) - MOST_LINE_CHARS
        line = f"{line[:MOST_LINE_CHARS]} [... {more} more characters on this line]"
    return f"{number:>6}\t{line}"


def _error(text: str) -> ToolResult:
    return ToolResult(text, True, "none")
