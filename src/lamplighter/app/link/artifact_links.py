"""What an artifact was made in, where its rows are, and who keeps and uses it."""

from lamplighter.app.link.artifacts import artifact_at
from lamplighter.app.link.chat_links import (
    ChatLinkParts,
    chats_that_link,
    on_one_line,
)
from lamplighter.app.link.context import LinkContext
from lamplighter.core import Thing, Things
from lamplighter.core.page_rows import SHEET_SETTING, may_hold_rows, sheet_named
from lamplighter.ports import (
    ROW,
    ArtifactAt,
    ArtifactHead,
    Asker,
    Failure,
    ThingName,
    may_know,
    run_asker,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ArtifactLink,
    ArtifactLinkKind,
    ArtifactLinksParams,
    ArtifactLinksReturns,
    LinkedKind,
)


async def artifact_links(
    context: LinkContext, params: ArtifactLinksParams
) -> ArtifactLinksReturns | Refusal | Failure:
    """Give every thing the artifact is linked with that may be named beside it."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    artifact = await artifact_at(context, params.artifact, None)
    if isinstance(artifact, Refusal | Failure):
        return artifact
    links: list[ArtifactLink] = []
    # A private thing is named beside a private artifact alone.
    asker = run_asker(artifact.head.private)
    for read in (_made_in, _rows_in, _kept_by, _used_in):
        found = await read(context, artifact, asker)
        if isinstance(found, Failure):
            return found
        links += found
    return ArtifactLinksReturns(links=tuple(links), at_pos=at_pos)


async def _made_in(
    context: LinkContext, artifact: ArtifactAt, asker: Asker
) -> list[ArtifactLink] | Failure:
    name = ThingName("artifact", artifact.head.artifact_id)
    links = await context.own.get(ChatLinkParts).links.linked_from(name)
    if isinstance(links, Failure):
        return links
    found: list[ArtifactLink] = []
    for link in links:
        if link.how != "made_in":
            continue
        chat = await context.own.get(Things).look(link.target, asker)
        if isinstance(chat, Failure):
            return chat
        if isinstance(chat, Thing):
            found.append(_thing("made_in", "chat", chat, link.at))
    return found


async def _rows_in(
    context: LinkContext, artifact: ArtifactAt, asker: Asker
) -> list[ArtifactLink] | Failure:
    del asker  # `may_hold_rows` holds the rule for a page's sheet.
    named = sheet_named(artifact.parts)
    if named is None:
        return []
    sheet = await context.own.get(ChatLinkParts).artifacts.get(named)
    if isinstance(sheet, Failure):
        return sheet
    if sheet is None or not may_hold_rows(artifact.head, sheet.head):
        return []
    rows = sum(part.kind == ROW for part in sheet.parts)
    return [_artifact("rows_in", sheet.head, rows)]


async def _kept_by(
    context: LinkContext, artifact: ArtifactAt, asker: Asker
) -> list[ArtifactLink] | Failure:
    name = ThingName("artifact", artifact.head.artifact_id)
    links = await context.own.get(ChatLinkParts).links.linked_to(name)
    if isinstance(links, Failure):
        return links
    found: list[ArtifactLink] = []
    for link in links:
        if link.how != "keeps":
            continue
        job = await context.own.get(Things).look(link.source, asker)
        if isinstance(job, Failure):
            return job
        if isinstance(job, Thing):
            found.append(_thing("kept_by", "job", job, link.at))
    return found


async def _used_in(
    context: LinkContext, artifact: ArtifactAt, asker: Asker
) -> list[ArtifactLink] | Failure:
    name = ThingName("artifact", artifact.head.artifact_id)
    chats = await chats_that_link(context, name, asker)
    if isinstance(chats, Failure):
        return chats
    pages = await context.own.get(ChatLinkParts).artifacts.with_setting(
        SHEET_SETTING, name.id, private=may_know(asker, True)
    )
    if isinstance(pages, Failure):
        return pages
    found = [_thing("used_in", "chat", chat, at) for chat, at in chats]
    found += [_artifact("used_in", page) for page in pages]
    return sorted(found, key=lambda each: (each.at, each.id), reverse=True)


def _thing(
    how: ArtifactLinkKind, kind: LinkedKind, thing: Thing, at: str
) -> ArtifactLink:
    return ArtifactLink(
        how=how,
        thing_kind=kind,
        id=thing.name.id,
        title=on_one_line(thing.title),
        at=at,
    )


def _artifact(
    how: ArtifactLinkKind, head: ArtifactHead, rows: int | None = None
) -> ArtifactLink:
    return ArtifactLink(
        how=how,
        thing_kind="artifact",
        id=head.artifact_id,
        title=on_one_line(head.title),
        artifact_type=head.type,
        rows=rows,
        at=head.changed_at,
    )


READS = {"artifact.links": artifact_links}
