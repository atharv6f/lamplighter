"""The read `artifact.file`: an artifact as a file, such as an Excel file of a sheet."""

import base64
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import date

from lamplighter.app.link.artifacts import artifact_at
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.sheets import not_worked_out, owner_day
from lamplighter.ports import ArtifactAt, ArtifactType, Failure
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ArtifactFile,
    ArtifactFileParams,
    ArtifactFileReturns,
)

# Of bytes, which take a third more room as base64. It stays inside one line.
MOST_PIECE_BYTES = 600_000
_MOST_NAME_CHARS = 100
_ENDINGS: Mapping[ArtifactFile, str] = {
    "word": ".docx",
    "excel": ".xlsx",
    "csv": ".csv",
    "powerpoint": ".pptx",
    "web_page": ".html",
}
# What each file is, as the web and the apps that read it name it.
_OFFICE = "application/vnd.openxmlformats-officedocument."
MEDIA_TYPES: Mapping[ArtifactFile, str] = {
    "word": _OFFICE + "wordprocessingml.document",
    "excel": _OFFICE + "spreadsheetml.sheet",
    "csv": "text/csv",
    "powerpoint": _OFFICE + "presentationml.presentation",
    "web_page": "text/html",
}

_NO_FILE = "An artifact of this type can't be made into such a file."
_OFFSET_OUTSIDE = "offset: must be from 0 to the end of the file."


@dataclass(frozen=True, slots=True)
class Zipped:
    """Several files of the kind asked for, in one zip, for a kind that holds one."""

    data: bytes


@dataclass(frozen=True, slots=True)
class StoreFailed:
    """A maker that reads a store met a failure of it, and not of its own work."""

    failure: Failure


# Makes a file from an artifact on a day. The same artifact on the same day
# gives the same bytes, so its pieces fit together.
type MakeFile = Callable[
    [ArtifactAt, date], Awaitable[bytes | Zipped | StoreFailed | Failure]
]


@dataclass(frozen=True)
class FileMakers:
    """What makes each file, by the type of the artifact and the file it is."""

    by_type: Mapping[tuple[ArtifactType, ArtifactFile], MakeFile]


async def artifact_file(
    context: LinkContext, params: ArtifactFileParams
) -> ArtifactFileReturns | Refusal | Failure:
    """Make the file, and give the piece of it at `offset`."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    at = await artifact_at(context, params.artifact, params.version)
    if isinstance(at, Refusal | Failure):
        return at
    make = context.own.get(FileMakers).by_type.get((at.head.type, params.as_))
    if make is None:
        return refusal("no_such", _NO_FILE)
    made = await make(at, owner_day(context))
    if isinstance(made, StoreFailed):
        return made.failure
    if isinstance(made, Failure):
        return not_worked_out(made)
    ending = _ENDINGS[params.as_]
    if isinstance(made, Zipped):
        made, ending = made.data, ".zip"
    offset = params.offset or 0
    if not 0 <= offset <= len(made):
        return refusal("bad_request", _OFFSET_OUTSIDE)
    end = offset + MOST_PIECE_BYTES
    return ArtifactFileReturns(
        version=at.version,
        name=file_name(at.head.title, ending),
        size=len(made),
        base64=base64.b64encode(made[offset:end]).decode("ascii"),
        next_offset=end if end < len(made) else None,
        at_pos=at_pos,
    )


def file_named(title: str, kind: ArtifactFile) -> str:
    """Give the name of the file of one kind made from an artifact with this title."""
    return file_name(title, _ENDINGS[kind])


def file_name(title: str, ending: str) -> str:
    """Give a file's name made from a title, with nothing in it that names a folder."""
    plain = "".join(
        letter if letter.isprintable() and letter not in '/\\:*?"<>|' else " "
        for letter in title
    )
    # A name that starts with a dot is a hidden file.
    name = " ".join(plain.split()).lstrip(". ")[:_MOST_NAME_CHARS].rstrip(". ")
    return (name or "Untitled") + ending


READS: Mapping[str, ReadHandler] = {"artifact.file": artifact_file}
