"""An artifact's earlier versions: the list of them, and putting one back."""

from collections.abc import Mapping, Sequence

from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.artifact_change import ChangeParts, not_saved
from lamplighter.app.link.artifacts import (
    NONE_THERE,
    ArtifactParts,
    artifact_at,
    unseen,
)
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core.artifact_history import history
from lamplighter.core.going_back import go_back, layouts_only, rows_stay
from lamplighter.core.link import marked_up_to_limit
from lamplighter.ports import (
    ArtifactChange,
    ArtifactVersion,
    ByYou,
    Failure,
    GoBack,
    GoBackLayout,
    SavedVersion,
    ScheduledJob,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal


async def artifact_versions(
    context: LinkContext, params: records.ArtifactVersionsParams
) -> records.ArtifactVersionsReturns | Refusal | Failure:
    """Give the versions worth telling of, newest first."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    refused = await unseen(context, params.artifact)
    if refused is not None:
        return refused
    library = context.own.get(ArtifactParts).library
    versions = await library.versions(params.artifact)
    if isinstance(versions, Failure):
        return versions
    # Read after the versions: a save between the two that brings in text from
    # outside then marks lines it needn't, and none goes without the mark.
    head = await library.head(params.artifact)
    if isinstance(head, Failure):
        return head
    if head is None:
        # It was emptied between the two reads.
        return refusal("no_such", NONE_THERE)
    jobs = await _jobs(context)
    stays = jobs if isinstance(jobs, Failure) else await rows_stay(library, jobs, head)
    if isinstance(stays, Failure):
        return stays
    told = history(layouts_only(versions) if stays else versions)
    return records.ArtifactVersionsReturns(
        versions=_shown_all(versions, told, head.outside),
        rows_stay=stays,
        at_pos=at_pos,
    )


async def _jobs(context: LinkContext) -> tuple[ScheduledJob, ...] | Failure:
    every = await context.own.get(JobsParts).saved.all()
    if isinstance(every, Failure):
        return every
    return tuple(each.job for each in every)


def _shown_all(
    versions: Sequence[ArtifactVersion],
    told: Sequence[ArtifactVersion],
    outside: bool,
) -> tuple[records.ArtifactVersion, ...]:
    saved_at = {each.version: each.at for each in versions}
    return tuple(
        records.ArtifactVersion(
            version=each.version,
            at=each.at,
            by="you" if isinstance(each.by, ByYou) else "lamplighter",
            work=_work(each),
            line=_line(each, outside),
            went_back_to=None if each.back_to is None else saved_at[each.back_to],
        )
        for each in told
    )


def _line(version: ArtifactVersion, outside: bool) -> records.MarkedText | None:
    if not version.line:
        return None
    writer: records.TextSource = "you" if isinstance(version.by, ByYou) else "model"
    # Which version brought the outside text in isn't kept, so all are marked.
    return marked_up_to_limit(version.line, "outside" if outside else writer, None)


def _work(version: ArtifactVersion) -> records.VersionWork:
    if version.version == 1:
        return "made"
    if version.back_to is not None:
        return "went_back"
    if version.undid:
        return "undid"
    # A new title or look beside it is the smaller news.
    if version.parts:
        return "changed"
    return "title" if version.titled else "look"


async def artifact_go_back(
    context: LinkContext, params: records.ArtifactGoBackParams, client: str
) -> Plan:
    """Plan to save an earlier version again, as the store has it.

    The same request after a kill gets the store's first answer.
    """

    async def write() -> records.ArtifactGoBackReturns | Refusal | Failure:
        there = await artifact_at(context, params.artifact, params.to)
        if isinstance(there, Refusal | Failure):
            return there
        jobs = await _jobs(context)
        if isinstance(jobs, Failure):
            return jobs
        went = await go_back(
            context.own.get(ArtifactParts).library,
            jobs,
            there.head,
            params.to,
            params.version,
            put_back,
        )
        if isinstance(went, Failure):
            return not_saved(went)
        return records.ArtifactGoBackReturns(version=went.saved.version, at_pos=0)

    async def put_back(
        artifact_id: str, edit: GoBack | GoBackLayout
    ) -> SavedVersion | Failure:
        return await context.own.get(ChangeParts).artifacts.store.save(
            ArtifactChange(
                artifact_id=artifact_id,
                change_id=params.request_id,
                edits=(edit,),
                by=ByYou(client),
                asker="you",
                outside=False,
            )
        )

    return Plan(way=Written(write), state="")


READS: Mapping[str, ReadHandler] = {"artifact.versions": artifact_versions}
ACTS: Mapping[str, ActRow] = {"artifact.go_back": ActRow(handler=artifact_go_back)}
