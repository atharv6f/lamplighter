"""Whether a run can have an artifact it names, or what its model is told instead."""

from collections.abc import Sequence
from dataclasses import replace

from lamplighter.core import artifact_replies as replies
from lamplighter.core.artifact_known import ArtifactReader, may_know_artifact
from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.ports import (
    ArtifactHead,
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
    been made.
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
    return head if known else hidden(head)


def hidden(head: ArtifactHead) -> ToolResult:
    """Give the answer for one that is kept on this Mac from the run's model."""
    # The model is told what it would be told of one that never was. The name
    # is for you.
    told = refusal_of(replies.NO_SUCH.format(id=head.artifact_id))
    return replace(told, left_out=named([head]))


def named(heads: Sequence[ArtifactHead]) -> tuple[LeftOut, ...]:
    """Name the artifacts that a run was not told of, for you to see."""
    return tuple(LeftOut("artifact", each.artifact_id, each.title) for each in heads)


def refusal_of(text: str) -> ToolResult:
    """Give the answer of a call that was refused with these words."""
    # Every such text is the harness's own, but for words the model itself
    # just sent and the ids it asked for.
    return ToolResult(text, is_error=True, effect="none", clean=True, refused=True)
