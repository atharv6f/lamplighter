"""The acts that save what you changed in the app: an artifact's parts or its look."""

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
from lamplighter.core.artifact_edits import edited_parts, with_edits
from lamplighter.core.artifact_looks import LETTER, PLAIN, REPORT
from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.core.artifact_tools import MOST_CHANGES
from lamplighter.core.tabbed_form import TabbedForm
from lamplighter.ports import (
    ArtifactChange,
    ByYou,
    Failure,
    JsonObject,
    Look,
    SetLook,
    artifact_part_id_for,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ArtifactChangeAsked,
    ArtifactChangeParams,
    ArtifactChangeReturns,
    ArtifactLookParams,
    ArtifactLookReturns,
    OfferedLook,
)

_TOO_MANY = f"changes: from 1 to {MOST_CHANGES}."
_NO_FORM = "Nothing can be changed in an artifact of this type yet."
_CHANGED = "It changed since you opened it. Look again."
_NAMES = (
    "part",
    "old",
    "new",
    "text",
    "after",
    "before",
    "settings",
    "type",
    "name",
)
_OFFERED: Mapping[OfferedLook, Look] = {
    "plain": PLAIN,
    "letter": LETTER,
    "report": REPORT,
}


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
        if at.head.type not in artifacts.forms:
            return refusal("bad_request", _NO_FORM)
        edited = await edits_for(
            artifacts.forms,
            at,
            since(at, at),
            [_asked(change) for change in params.changes],
            part_ids(lambda count: artifact_part_id_for(params.request_id, count)),
        )
        if isinstance(edited, Refused):
            return refusal("bad_change", edited.why)
        if isinstance(edited, Failure):
            # No store is asked to work a change out, so none has failed. A
            # sheet's program did, or took too long.
            return refusal("bad_change", edited.message)
        if not edited.edits:
            return ArtifactChangeReturns(version=at.version, at_pos=0)
        version = await save_yours(artifacts, edited, params.request_id, client)
        if isinstance(version, Refusal | Failure):
            return version
        return ArtifactChangeReturns(version=version, at_pos=0)

    return Plan(way=Written(write), state="")


async def artifact_look(
    context: LinkContext, params: ArtifactLookParams, client: str
) -> Plan:
    """Plan to give the artifact the look, on the version you were shown."""
    artifacts = context.own.get(ChangeParts).artifacts

    async def write() -> ArtifactLookReturns | Refusal | Failure:
        at = await artifact_at(context, params.artifact, params.version)
        if isinstance(at, Refusal | Failure):
            return at
        if at.head.type not in artifacts.forms:
            return refusal("bad_request", _NO_FORM)
        # The store makes no version of a look it has already.
        edits = (SetLook(at.version, _OFFERED[params.look]),)
        edited = Edited(at=with_edits(at, edits), edits=edits)
        version = await save_yours(artifacts, edited, params.request_id, client)
        if isinstance(version, Refusal | Failure):
            return version
        return ArtifactLookReturns(version=version, at_pos=0)

    return Plan(way=Written(write), state="")


async def save_yours(
    artifacts: ArtifactParts,
    edited: Edited,
    request_id: str,
    client: str,
    *,
    outside: bool = False,
) -> int | Refusal | Failure:
    """Save what you changed as the next version, and give its number.

    The same request again gets the store's first answer. `outside` says that words
    of others may be in it.
    """
    at = edited.at
    changed = edited_parts(edited.edits)
    form = TabbedForm(artifacts.forms, at.head.type)
    saved = await artifacts.store.save(
        ArtifactChange(
            artifact_id=at.head.artifact_id,
            change_id=request_id,
            edits=edited.edits,
            by=ByYou(client),
            asker="you",
            outside=outside,
            line=replies.version_line(at, form, changed),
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


ACTS: Mapping[str, ActRow] = {
    "artifact.change": ActRow(handler=artifact_change),
    "artifact.look": ActRow(handler=artifact_look),
}
