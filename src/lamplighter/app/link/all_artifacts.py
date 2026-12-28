"""The read behind the page of everything Lamplighter made: a list, newest first."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.app.link.artifacts import ArtifactParts, artifact_shown
from lamplighter.app.link.chat_links import ChatLinkParts
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core import Thing, Things
from lamplighter.core.kept_artifact import Kept, kept_artifact
from lamplighter.core.link import marked
from lamplighter.ports import (
    ArtifactHead,
    ArtifactLibrary,
    Failure,
    ScheduledJob,
    ThingName,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ArtifactAllParams,
    ArtifactAllReturns,
    ArtifactJob,
    ListedArtifact,
)

# Each needs a few small reads of its own, and the page draws a screen of them.
_ONE_PIECE = 200
_MOST_WORDS = 256
_MOST_FOUND = 1_000
_TOO_LONG = f"words: at most {_MOST_WORDS} characters."
_OFFSET_NEGATIVE = "offset: must be 0 or more."


@dataclass(frozen=True, slots=True)
class _Found:
    """An artifact of the list, and the text around the words that found it."""

    head: ArtifactHead
    line: str | None = None


async def artifact_all(
    context: LinkContext, params: ArtifactAllParams
) -> ArtifactAllReturns | Refusal | Failure:
    """Give a piece of the list of all that is not deleted."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    if params.words is not None and len(params.words) > _MOST_WORDS:
        return refusal("bad_request", _TOO_LONG)
    # The list may have grown shorter since its last piece was read, so an
    # offset past its end gives an empty piece.
    offset = params.offset or 0
    if offset < 0:
        return refusal("bad_request", _OFFSET_NEGATIVE)
    library = context.own.get(ArtifactParts).library
    # Taken before the list is read, so a change in between is read again.
    rev = await library.mark()
    if isinstance(rev, Failure):
        return rev
    found = await _all(library, (params.words or "").strip())
    if isinstance(found, Failure):
        return found
    if params.type is not None:
        found = [each for each in found if each.head.type == params.type]
    end = offset + _ONE_PIECE
    shown = await _shown(context, found[offset:end])
    if isinstance(shown, Failure):
        return shown
    return ArtifactAllReturns(
        artifacts=shown,
        next_offset=end if end < len(found) else None,
        rev=rev,
        at_pos=at_pos,
    )


async def _all(library: ArtifactLibrary, words: str) -> list[_Found] | Failure:
    if not words:
        heads = await library.all(private=True)
        return heads if isinstance(heads, Failure) else [_Found(h) for h in heads]
    found = await library.find(words, _MOST_FOUND, private=True)
    if isinstance(found, Failure):
        return found
    return [
        _Found(each.head, None if each.part_id is None else each.line) for each in found
    ]


async def _shown(
    context: LinkContext, found: Sequence[_Found]
) -> tuple[ListedArtifact, ...] | Failure:
    jobs = await _jobs(context)
    if isinstance(jobs, Failure):
        return jobs
    listed: list[ListedArtifact] = []
    for each in found:
        head = each.head
        chat = await _made_in(context, head.artifact_id)
        if isinstance(chat, Failure):
            return chat
        job = await jobs.of(head.artifact_id, chat)
        if isinstance(job, Failure):
            return job
        source = "outside" if head.outside else "model"
        listed.append(
            ListedArtifact(
                artifact=artifact_shown(head),
                changed_at=head.changed_at,
                session=chat,
                job=job,
                line=None if each.line is None else marked(each.line, source),
            )
        )
    return tuple(listed)


async def _made_in(context: LinkContext, artifact_id: str) -> str | None | Failure:
    """Give the chat it was made in, or None once that chat is deleted."""
    links = context.own.get(ChatLinkParts).links
    found = await links.linked_from(ThingName("artifact", artifact_id))
    if isinstance(found, Failure):
        return found
    chat = next((link.target for link in found if link.how == "made_in"), None)
    if chat is None:
        return None
    thing = await context.own.get(Things).look(chat, "you")
    if isinstance(thing, Failure):
        return thing
    return chat.id if isinstance(thing, Thing) else None


@dataclass(frozen=True, slots=True)
class _Jobs:
    """The jobs there are, and which one keeps an artifact, by the artifact's id."""

    parts: JobsParts
    by_id: Mapping[str, ScheduledJob]
    keeps: Mapping[str, ScheduledJob]

    async def of(
        self, artifact_id: str, chat: str | None
    ) -> ArtifactJob | None | Failure:
        """Give the job that keeps it, or else the one whose run made it."""
        kept_by = self.keeps.get(artifact_id)
        if kept_by is not None:
            return ArtifactJob(id=kept_by.id, name=kept_by.name, keeps=True)
        if chat is None:
            return None
        row = await self.parts.ledger.of_session(chat)
        if row is None or isinstance(row, Failure):
            return row
        job = self.by_id.get(row.job_id)
        if job is None:
            return None
        return ArtifactJob(id=job.id, name=job.name, keeps=False)


async def _jobs(context: LinkContext) -> _Jobs | Failure:
    parts = context.own.get(JobsParts)
    library = context.own.get(ArtifactParts).library
    saved = await parts.saved.all()
    if isinstance(saved, Failure):
        return saved
    jobs = [each.job for each in saved]
    keeps: dict[str, ScheduledJob] = {}
    for job in jobs:
        if job.keeps is None:
            continue
        kept = await kept_artifact(library, job.keeps, job.private)
        if isinstance(kept, Failure):
            return kept
        if isinstance(kept, Kept):
            # The sheet with a page's rows is kept as the page is.
            keeps |= {kept.sheet.artifact_id: job, kept.artifact.artifact_id: job}
    return _Jobs(parts, {job.id: job for job in jobs}, keeps)


READS: Mapping[str, ReadHandler] = {"artifact.all": artifact_all}
