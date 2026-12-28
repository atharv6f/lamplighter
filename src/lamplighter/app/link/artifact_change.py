"""The act `artifact.change`: saves what you changed in an artifact in the app."""

from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.artifacts import artifact_at
from lamplighter.app.link.context import LinkContext
from lamplighter.core import artifact_replies as replies
from lamplighter.core.artifact_changes import (
    Edited,
    Refused,
    edits_for,
    part_ids,
    since,
)
from lamplighter.core.artifact_edits import edited_parts
from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.core.artifact_tools import MOST_CHANGES
from lamplighter.ports import (
    ArtifactChange,
    ByYou,
    Failure,
    JsonObject,
    artifact_part_id_for,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ArtifactChangeAsked,
    ArtifactChangeParams,
    ArtifactChangeReturns,
)

_TOO_MANY = f"changes: from 1 to {MOST_CHANGES}."
_NO_FORM = "Nothing can be changed in an artifact of this type yet."
_CHANGED = "It changed since you opened it. Look again."
_NAMES = ("part", "old", "new", "text", "after", "before", "settings")


@dataclass(frozen=True)
class ChangeParts:
    """What the act uses: the artifacts as a run changes them, with their forms."""

    artifacts: ArtifactParts


async def artifact_change(
    context: LinkContext, params: ArtifactChangeParams, client: str
) -> Plan:
    """Plan to save the changes.

    They are worked out on the version you were shown, and the store compares
    each part with what it has become since. So the same request run again,
    after a kill came between the save and the act's note, asks for the very
    same save, and the store gives its first answer.
    """
    artifacts = context.own.get(ChangeParts).artifacts

    async def write() -> ArtifactChangeReturns | Refusal | Failure:
        if not 1 <= len(params.changes) <= MOST_CHANGES:
            return refusal("bad_request", _TOO_MANY)
        at = await artifact_at(context, params.artifact, params.version)
        if isinstance(at, Refusal | Failure):
            return at
        form = artifacts.forms.get(at.head.type)
        if form is None:
            return refusal("bad_request", _NO_FORM)
        edited = await edits_for(
            form,
            at,
            since(at, at),
            [_asked(change) for change in params.changes],
            part_ids(lambda count: artifact_part_id_for(params.request_id, count)),
        )
        if isinstance(edited, Refused):
            return refusal("bad_change", edited.why)
        if isinstance(edited, Failure):
            return edited
        if not edited.edits:
            return ArtifactChangeReturns(version=at.version, at_pos=0)
        version = await save_yours(artifacts, edited, params.request_id, client)
        if isinstance(version, Refusal | Failure):
            return version
        return ArtifactChangeReturns(version=version, at_pos=0)

    return Plan(way=Written(write), state="")


async def save_yours(
    artifacts: ArtifactParts, edited: Edited, request_id: str, client: str
) -> int | Refusal | Failure:
    """Save what you changed as the next version, and give its number.

    The same request again gets the store's first answer.
    """
    at = edited.at
    changed = edited_parts(edited.edits)
    saved = await artifacts.store.save(
        ArtifactChange(
            artifact_id=at.head.artifact_id,
            change_id=request_id,
            edits=edited.edits,
            by=ByYou(client),
            asker="you",
            outside=False,
            line=replies.version_line(at, artifacts.forms[at.head.type], changed),
        )
    )
    return not_saved(saved) if isinstance(saved, Failure) else saved.version


def _asked(change: ArtifactChangeAsked) -> JsonObject:
    """Give a change as the ones a chat asks for are written."""
    said = {name: getattr(change, name) for name in _NAMES}
    given = {name: text for name, text in said.items() if text is not None}
    return {"do": change.kind, **given}


def not_saved(failure: Failure) -> Refusal | Failure:
    """Give the answer for a save the store refused."""
    if failure.kind == "conflict":
        return refusal("changed_since_shown", _CHANGED)
    if failure.kind in ("invalid_input", "too_large"):
        return refusal("bad_change", failure.message)
    return failure


ACTS: Mapping[str, ActRow] = {"artifact.change": ActRow(handler=artifact_change)}
