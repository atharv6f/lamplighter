"""Whether a session's model may know of an artifact that is kept on this Mac."""

from collections.abc import Mapping, Set
from dataclasses import dataclass

from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.ports import (
    ArtifactHead,
    ByRun,
    ByYou,
    ChangedBy,
    Failure,
    JsonObject,
    comment_session_id,
    may_know,
    run_asker,
)


@dataclass(frozen=True, slots=True)
class ArtifactReader:
    """The session that asks, and whether what it does is kept on this Mac.

    `sent_out` has the things you let the session read, as `sent_out_things`
    gives them.
    """

    session_id: str | None
    kept: bool
    sent_out: Mapping[tuple[str, str], JsonObject]


async def may_know_artifact(
    artifacts: ArtifactParts, head: ArtifactHead, reader: ArtifactReader
) -> bool | Failure:
    """Say whether the reader may know of the artifact, and read all of it.

    A chat that was kept on this Mac goes on with another model only after your
    yes to send that model the whole chat. What the chat made is part of it, so
    it goes on with that too. Your yes for one artifact opens it as it was
    then. Either way it is closed again once another session wrote in it. The
    helpers that answer the chat's comments are no other session.
    """
    if may_know(run_asker(reader.kept), head.private):
        return True
    if reader.session_id is None:
        return False
    versions = await artifacts.library.versions(head.artifact_id)
    if isinstance(versions, Failure):
        return versions
    yes = _version_of_yes(head, reader)
    # The newest is first, so the last one made it.
    made_it = bool(versions) and _is_by(versions[-1].by, {reader.session_id})
    if yes is None and not made_it:
        return False
    comments = await artifacts.comments.in_chat(reader.session_id)
    if isinstance(comments, Failure):
        return comments
    helpers = {comment_session_id(each.comment_id) for each in comments}
    own = {reader.session_id, *helpers}
    return all(
        isinstance(each.by, ByYou) or _is_by(each.by, own)
        for each in versions
        if each.version > (yes or 0)
    )


def _version_of_yes(head: ArtifactHead, reader: ArtifactReader) -> int | None:
    yes = reader.sent_out.get(("artifact", head.artifact_id))
    version = None if yes is None else yes.get("version")
    return int(version) if isinstance(version, str) and version.isdigit() else None


def _is_by(by: ChangedBy, sessions: Set[str]) -> bool:
    return isinstance(by, ByRun) and by.session_id in sessions
