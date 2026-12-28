"""The read `artifact.get`: one artifact with its look and its parts."""

import json
from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.core import Deleted, Things
from lamplighter.ports import (
    ArtifactAt,
    ArtifactHead,
    ArtifactLibrary,
    ArtifactPart,
    Failure,
    Look,
    thing_name,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Artifact,
    ArtifactGetParams,
    ArtifactGetReturns,
    ArtifactLook,
)

# The most characters of the parts in one answer. On the link one character
# takes at most 4 bytes, so this stays inside one line of it. Each piece reads
# the whole artifact again, so there should be few.
MOST_PIECE_CHARS = 250_000

NONE_THERE = "No artifact has that id."
_NO_VERSION = "The artifact has no such version."
_OFFSET_OUTSIDE = "offset: must be from 0 to the end of the parts."


@dataclass(frozen=True)
class ArtifactParts:
    """What the read uses: the saved artifacts."""

    library: ArtifactLibrary


async def artifact_get(
    context: LinkContext, params: ArtifactGetParams
) -> ArtifactGetReturns | Refusal | Failure:
    """Give the artifact at a version, with the piece of its parts at `offset`."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    refused = await unseen(context, params.artifact)
    if refused is not None:
        return refused
    library = context.own.get(ArtifactParts).library
    # Taken before the artifact is read, so a change in between is read again.
    rev = await library.mark()
    if isinstance(rev, Failure):
        return rev
    found = await _read(library, params.artifact, params.version)
    if isinstance(found, Refusal | Failure):
        return found
    text = _parts_text(found.parts)
    offset = params.offset or 0
    if not 0 <= offset <= len(text):
        return refusal("bad_request", _OFFSET_OUTSIDE)
    end = offset + MOST_PIECE_CHARS
    return ArtifactGetReturns(
        artifact=_shown(found.head),
        version=found.version,
        look=_look_shown(found.look),
        parts=text[offset:end],
        next_offset=end if end < len(text) else None,
        rev=rev,
        at_pos=at_pos,
    )


async def artifact_at(
    context: LinkContext, artifact: str, version: int | None
) -> ArtifactAt | Refusal | Failure:
    """Give an artifact you may see at a version, or the refusal to answer with."""
    refused = await unseen(context, artifact)
    if refused is not None:
        return refused
    return await _read(context.own.get(ArtifactParts).library, artifact, version)


async def unseen(context: LinkContext, artifact: str) -> Refusal | Failure | None:
    """Give the refusal for an artifact you may not see, or None when you may."""
    name = thing_name("artifact", artifact)
    if name is None:
        return refusal("no_such", NONE_THERE)
    thing = await context.own.get(Things).look(name, "you")
    if isinstance(thing, Failure):
        return thing
    if thing is None or isinstance(thing, Deleted):
        return refusal("no_such", NONE_THERE)
    return None


async def _read(
    library: ArtifactLibrary, artifact: str, version: int | None
) -> ArtifactAt | Refusal | Failure:
    if version is None:
        found = await library.get(artifact)
    else:
        found = await library.get_at(artifact, version)
    return refusal("no_such", _NO_VERSION) if found is None else found


def _parts_text(parts: tuple[ArtifactPart, ...]) -> str:
    return json.dumps(
        [
            {
                "id": part.part_id,
                "kind": part.kind,
                "parent": part.parent,
                "name": part.name,
                "settings": part.settings,
                "body": part.body,
            }
            for part in parts
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _shown(head: ArtifactHead) -> Artifact:
    return Artifact(
        id=head.artifact_id,
        type=head.type,
        title=head.title,
        private=head.private,
        outside=head.outside,
        version=head.version,
    )


def _look_shown(look: Look) -> ArtifactLook:
    return ArtifactLook(
        name=look.name,
        page_color=look.page,
        text_color=look.text,
        quiet_color=look.quiet,
        accent_color=look.accent,
        heading_font=look.heading_font,
        text_font=look.text_font,
        heading_size=look.heading_size,
        text_size=look.text_size,
        spacing=look.spacing,
        corners=look.corners,
    )


READS = {"artifact.get": artifact_get}
