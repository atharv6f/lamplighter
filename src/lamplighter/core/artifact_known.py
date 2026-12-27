"""Whether a session's model may know of an artifact that is kept on this Mac."""

from collections.abc import Mapping, Set
from dataclasses import dataclass

from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.core.session_privacy import sent_out_at, session_is_private
from lamplighter.ports import (
    ArtifactHead,
    ArtifactVersion,
    ByRun,
    ByYou,
    ChangedBy,
    EventLog,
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
    artifacts: ArtifactParts,
    head: ArtifactHead,
    reader: ArtifactReader,
    log: EventLog,
) -> bool | Failure:
    """Say whether the reader may know of the artifact, and read all of it.

    A chat that was kept on this Mac goes on with another model only after your
    yes to send that model the whole chat. What the chat made is part of it, so
    it goes on with that too. Your yes for one artifact opens it as it was
    then. Either way it is closed again once another session wrote in it. The
    helpers that answer the chat's comments are no other session, but for what
    one of them wrote on a model on this Mac that you have not sent out since.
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
    made_it = bool(versions) and _is_by(versions[-1].by, reader.session_id)
    if yes is None and not made_it:
        return False
    comments = await artifacts.comments.in_chat(reader.session_id)
    if isinstance(comments, Failure):
        return comments
    helpers = {comment_session_id(each.comment_id) for each in comments}
    for each in versions:
        if each.version <= (yes or 0):
            continue
        known = await _may_know_version(each, reader, helpers, log)
        if isinstance(known, Failure) or not known:
            return known
    return True


async def _may_know_version(
    version: ArtifactVersion, reader: ArtifactReader, helpers: Set[str], log: EventLog
) -> bool | Failure:
    by = version.by
    if isinstance(by, ByYou) or _is_by(by, reader.session_id):
        return True
    if not isinstance(by, ByRun) or by.session_id not in helpers:
        return False
    return await helper_words_known(log, reader, by.session_id, version.at)


async def helper_words_known(
    log: EventLog, reader: ArtifactReader, helper_id: str, at: str
) -> bool | Failure:
    """Say whether the chat may know what a helper of its comments wrote at `at`.

    A helper starts on your main model of that moment, which may be one on this
    Mac beside a chat that never ran there. Such a chat was never kept, so no yes
    was asked for it. Only your yes for the whole chat, given later, sends the
    helper's words out with it.
    """
    if reader.kept:
        return True
    events = await log.read(helper_id, 0)
    if isinstance(events, Failure):
        return events
    if not session_is_private(events):
        return True
    if reader.session_id is None:
        return False
    sent_at = await sent_out_at(reader.session_id, log)
    return sent_at if isinstance(sent_at, Failure) else at < (sent_at or "")


def _version_of_yes(head: ArtifactHead, reader: ArtifactReader) -> int | None:
    yes = reader.sent_out.get(("artifact", head.artifact_id))
    version = None if yes is None else yes.get("version")
    return int(version) if isinstance(version, str) and version.isdigit() else None


def _is_by(by: ChangedBy, session_id: str | None) -> bool:
    return isinstance(by, ByRun) and by.session_id == session_id
