"""Whether a run can have an artifact it names, or what its model is told instead."""

from collections.abc import Sequence
from dataclasses import replace

from lamplighter.core import artifact_replies as replies
from lamplighter.core.artifact_known import ArtifactReader, may_know_artifact
from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.ports import (
    ArtifactHead,
    ByRun,
    EventLog,
    Failure,
    LeftOut,
    ToolResult,
    is_artifact_id,
)


async def head_for(
    artifacts: ArtifactParts, artifact_id: str, reader: ArtifactReader, log: EventLog
) -> ArtifactHead | ToolResult | Failure:
    """Give what the artifact is, or the answer for one the reader can't have.

    One kept on this Mac looks to a run on another model as if it had never
    been made, unless its chat has the id.
    """
    if not is_artifact_id(artifact_id):
        return refusal_of(replies.MADE_UP_ID.format(id=artifact_id))
    head = await artifacts.library.head(artifact_id)
    if isinstance(head, Failure):
        return head
    if head is None:
        return refusal_of(replies.NO_SUCH.format(id=artifact_id))
    known = await may_know_artifact(artifacts, head, reader, log)
    if isinstance(known, Failure):
        return known
    if head.deleted_at is not None:
        # The name of a deleted one is not shown, so it is not left out by name.
        gone = replies.DELETED if known else replies.NO_SUCH
        return refusal_of(gone.format(id=artifact_id))
    return head if known else await hidden(artifacts, head, reader)


async def hidden(
    artifacts: ArtifactParts, head: ArtifactHead, reader: ArtifactReader
) -> ToolResult | Failure:
    """Give the answer for one the run may not read. Its name is for you alone.

    The model is told what it would be told of one that never was, but for one
    whose id the chat has already.
    """
    has_id = await _has_id_of(artifacts, head, reader)
    if isinstance(has_id, Failure):
        return has_id
    why = replies.CLOSED_SINCE if has_id else replies.NO_SUCH
    told = refusal_of(why.format(id=head.artifact_id))
    return replace(told, left_out=named([head]))


async def _has_id_of(
    artifacts: ArtifactParts, head: ArtifactHead, reader: ArtifactReader
) -> bool | Failure:
    """Say whether the chat wrote in the artifact, or you let it read it once."""
    if ("artifact", head.artifact_id) in reader.sent_out:
        return True
    versions = await artifacts.library.versions(head.artifact_id)
    if isinstance(versions, Failure):
        return versions
    return any(
        isinstance(each.by, ByRun) and each.by.session_id == reader.session_id
        for each in versions
    )


def named(heads: Sequence[ArtifactHead]) -> tuple[LeftOut, ...]:
    """Name the artifacts that a run was not told of, for you to see."""
    return tuple(LeftOut("artifact", each.artifact_id, each.title) for each in heads)


def refusal_of(text: str) -> ToolResult:
    """Give the answer of a call that was refused with these words."""
    # Every such text is the harness's own, but for words the model itself
    # just sent and the ids it asked for.
    return ToolResult(text, is_error=True, effect="none", clean=True, refused=True)
