"""The reads of artifacts: one with its look and parts, a folder's and a chat's."""

import json
from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folders import FolderParts, folder_row
from lamplighter.core import Deleted, Things
from lamplighter.core.artifact_tabs import tab_view, tabs_of
from lamplighter.ports import (
    ArtifactAt,
    ArtifactHead,
    ArtifactLibrary,
    ArtifactPart,
    Failure,
    FolderRow,
    LinkStore,
    Look,
    ThingName,
    may_know,
    thing_name,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Artifact,
    ArtifactGetParams,
    ArtifactGetReturns,
    ArtifactListParams,
    ArtifactListReturns,
    ArtifactLook,
    ArtifactOfChatParams,
    ArtifactOfChatReturns,
    ArtifactTab,
    FolderArtifact,
)

# The most characters of the parts in one answer. On the link one character
# takes at most 4 bytes, so this stays inside one line of it. Each piece reads
# the whole artifact again, so there should be few.
MOST_PIECE_CHARS = 250_000

NONE_THERE = "No artifact has that id."
_NO_TAB = "There is no such tab. In an artifact with tabs, name one."
_NO_VERSION = "The artifact has no such version."
_OFFSET_OUTSIDE = "offset: must be from 0 to the end of the parts."


@dataclass(frozen=True)
class ArtifactParts:
    """What the reads use: the saved artifacts."""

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
    head, tabs = found.head, tabs_of(found)
    if tabs:
        asked = (tab for tab in tabs if tab.part_id == params.tab)
        found = tab_view(found, next(asked, tabs[0]))
    text = _parts_text(found.parts)
    offset = params.offset or 0
    if not 0 <= offset <= len(text):
        return refusal("bad_request", _OFFSET_OUTSIDE)
    end = offset + MOST_PIECE_CHARS
    return ArtifactGetReturns(
        artifact=artifact_shown(head),
        version=found.version,
        look=_look_shown(found.look),
        tabs=tuple(ArtifactTab(id=t.part_id, name=t.name, type=t.type) for t in tabs),
        tab=found.tab,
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


async def tab_at(
    context: LinkContext, artifact: str, version: int | None, tab: str | None
) -> ArtifactAt | Refusal | Failure:
    """Give what one tab holds, or all of an artifact that has no tabs."""
    at = await artifact_at(context, artifact, version)
    return at if isinstance(at, Refusal | Failure) else tab_in(at, tab)


def tab_in(at: ArtifactAt, tab: str | None) -> ArtifactAt | Refusal:
    """Give what the tab holds, or all of an artifact that has no tabs."""
    tabs = tabs_of(at)
    if not tabs and tab is None:
        return at
    found = next((each for each in tabs if each.part_id == tab), None)
    return refusal("no_such", _NO_TAB) if found is None else tab_view(at, found)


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


def artifact_shown(head: ArtifactHead) -> Artifact:
    """Give what an artifact is, as the link tells it."""
    return Artifact(
        id=head.artifact_id,
        type=head.type,
        title=head.title,
        kept_here=head.kept_here,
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


async def artifact_list(
    context: LinkContext, params: ArtifactListParams
) -> ArtifactListReturns | Refusal | Failure:
    """Give the artifacts made in the folder's chats, the newest change first."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    folder = await folder_row(context, params.folder)
    if not isinstance(folder, FolderRow):
        return folder
    links = context.own.get(FolderParts).links
    made = await _made_in_folder(links, folder.folder_id)
    if isinstance(made, Failure):
        return made
    found = await _as_they_are(context, made)
    if isinstance(found, Failure):
        return found
    return ArtifactListReturns(artifacts=found, at_pos=at_pos)


async def artifact_of_chat(
    context: LinkContext, params: ArtifactOfChatParams
) -> ArtifactOfChatReturns | Failure:
    """Give the artifacts made in the chat, the newest change first."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    chat = thing_name("chat", params.session)
    if chat is None:
        return ArtifactOfChatReturns(artifacts=(), at_pos=at_pos)
    made = await _made_in_chat(context.own.get(FolderParts).links, chat.id)
    if isinstance(made, Failure):
        return made
    found = await _as_they_are(context, made)
    if isinstance(found, Failure):
        return found
    return ArtifactOfChatReturns(artifacts=found, at_pos=at_pos)


async def _as_they_are(
    context: LinkContext, made: list[tuple[str, str]]
) -> tuple[FolderArtifact, ...] | Failure:
    # What each artifact is now, without the deleted ones and what you may not see.
    library = context.own.get(ArtifactParts).library
    found: list[FolderArtifact] = []
    for artifact_id, chat in made:
        head = await library.head(artifact_id)
        if isinstance(head, Failure):
            return head
        if head is None or head.deleted_at is not None:
            continue
        if may_know("you", head.kept_here):
            found.append(
                FolderArtifact(
                    artifact=artifact_shown(head),
                    session=chat,
                    changed_at=head.changed_at,
                )
            )
    found.sort(key=lambda each: each.changed_at, reverse=True)
    return tuple(found)


async def _made_in_folder(
    links: LinkStore, folder_id: str
) -> list[tuple[str, str]] | Failure:
    # Each artifact's id with the chat it was made in. A deleted chat has left
    # its folder.
    filed = await links.linked_to(ThingName("folder", folder_id))
    if isinstance(filed, Failure):
        return filed
    made: list[tuple[str, str]] = []
    for chat in (link.source.id for link in filed if link.how == "in"):
        in_chat = await _made_in_chat(links, chat)
        if isinstance(in_chat, Failure):
            return in_chat
        made.extend(in_chat)
    return made


async def _made_in_chat(links: LinkStore, chat: str) -> list[tuple[str, str]] | Failure:
    to_chat = await links.linked_to(ThingName("chat", chat))
    if isinstance(to_chat, Failure):
        return to_chat
    return [(link.source.id, chat) for link in to_chat if link.how == "made_in"]


READS = {
    "artifact.get": artifact_get,
    "artifact.list": artifact_list,
    "artifact.of_chat": artifact_of_chat,
}
