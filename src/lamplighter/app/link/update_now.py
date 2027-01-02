"""The round arrow over a sheet or a page: what its last look-ups find now.

The look-ups are made before the act's lock, since they go over the network. Under
it the sheet is read again and what was found is written, all of it or nothing.
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import tzinfo

from lamplighter.app.link.act_runner import (
    ActHandler,
    ActRow,
    Plan,
    Prepared,
    Written,
)
from lamplighter.app.link.artifact_change import ChangeParts, not_saved
from lamplighter.app.link.artifacts import ArtifactParts, artifact_at
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.core import artifact_replies as replies
from lamplighter.core.artifact_changes import Edited, Refused, part_ids
from lamplighter.core.artifact_edits import edited_parts
from lamplighter.core.left_as_yours import left_as_yours
from lamplighter.core.look_up_again import Answered, NoAnswer, ReadsInUse, look_up_again
from lamplighter.core.page_rows import may_hold_rows, rows_in
from lamplighter.core.sheet_filling import filled
from lamplighter.core.tabbed_form import TabbedForm
from lamplighter.ports import (
    ArtifactAt,
    ArtifactChange,
    ArtifactEdit,
    ByLamplighter,
    Failure,
    SavedLookUp,
    SavedVersion,
    artifact_part_id_for,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ArtifactLookUpParams,
    ArtifactLookUpReturns,
    ArtifactUpdateNowParams,
    ArtifactUpdateNowReturns,
)

_NOTHING_TO_LOOK_UP = "No run has filled this with a look-up yet."
_NOT_IN_USE = "Lamplighter has no version in use, so it can't look anything up."
# Why, a run is told in words for a model, and it is a run that can mend it.
_NOT_AS_BEFORE = (
    "What came back doesn't fit this sheet any more. The job's next run can put it"
    " right."
)


@dataclass(frozen=True)
class UpdateParts:
    """What the act looks things up with: the tools and rules there are now."""

    reads: Callable[[bool], Awaitable[ReadsInUse | None | Failure]]
    zone: Callable[[], tzinfo]


@dataclass(frozen=True, slots=True)
class _Found:
    """The look-ups made, what each gave, and when."""

    sheet: str
    look_ups: tuple[SavedLookUp, ...]
    answers: tuple[Answered, ...]
    at: str


async def artifact_look_up(
    context: LinkContext, params: ArtifactLookUpParams
) -> ArtifactLookUpReturns | Refusal | Failure:
    """Give when the rows were last looked up, or nothing when none ever were."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    sheet = await _sheet_of(context, params.artifact)
    if isinstance(sheet, Refusal | Failure):
        return sheet
    look_ups = await _look_ups_of(context, sheet)
    if isinstance(look_ups, Failure):
        return look_ups
    return ArtifactLookUpReturns(looked_at=_when(look_ups), at_pos=at_pos)


async def _sheet_of(
    context: LinkContext, artifact: str
) -> ArtifactAt | None | Refusal | Failure:
    """Give the sheet itself, or the one with the page's rows, or None for others."""
    at = await artifact_at(context, artifact, None)
    if isinstance(at, Refusal | Failure):
        return at
    named = rows_in(at)
    if named is None or named == artifact:
        return None if named is None else at
    sheet = await artifact_at(context, named, None)
    if isinstance(sheet, Failure):
        return sheet
    if isinstance(sheet, Refusal) or not may_hold_rows(at.head, sheet):
        return None
    return sheet


async def _look_ups_of(
    context: LinkContext, sheet: ArtifactAt | None
) -> tuple[SavedLookUp, ...] | Failure:
    if sheet is None:
        return ()
    library = context.own.get(ArtifactParts).library
    return await library.look_ups(sheet.head.artifact_id)


def _when(look_ups: Sequence[SavedLookUp]) -> str | None:
    # The oldest, since rows of each are in the sheet.
    return min((each.looked_at for each in look_ups), default=None)


async def artifact_update_now(
    context: LinkContext, params: ArtifactUpdateNowParams, client: str
) -> ActHandler | Refusal | Failure:
    """Make the look-ups again, and give the step that writes what they found."""
    del client
    sheet = await _sheet_of(context, params.artifact)
    if isinstance(sheet, Refusal | Failure):
        return sheet
    look_ups = await _look_ups_of(context, sheet)
    if isinstance(look_ups, Failure):
        return look_ups
    if sheet is None or not look_ups:
        return refusal("no_such", _NOTHING_TO_LOOK_UP)
    kept_here = sheet.head.kept_here
    reads = await context.own.get(UpdateParts).reads(kept_here)
    if isinstance(reads, Failure):
        return reads
    if reads is None:
        return refusal("look_up_failed", _NOT_IN_USE)
    at = utc_text(context.clock.now())
    answers: list[Answered] = []
    for each in look_ups:
        answer = await look_up_again(reads, each, kept_here)
        if isinstance(answer, NoAnswer):
            return refusal("look_up_failed", answer.why)
        answers.append(answer)
    return _writing(_Found(sheet.head.artifact_id, look_ups, tuple(answers), at))


def _writing(found: _Found) -> ActHandler:
    async def handler(
        context: LinkContext, params: ArtifactUpdateNowParams, client: str
    ) -> Plan:
        del client

        async def write() -> ArtifactUpdateNowReturns | Refusal | Failure:
            return await _written(context, params.request_id, found)

        return Plan(way=Written(write), state="")

    return handler


async def _written(
    context: LinkContext, request_id: str, found: _Found
) -> ArtifactUpdateNowReturns | Refusal | Failure:
    sheet = await artifact_at(context, found.sheet, None)
    if isinstance(sheet, Refusal | Failure):
        return sheet
    now = await _look_ups_of(context, sheet)
    if isinstance(now, Failure):
        return now
    if now != found.look_ups:
        # A run of the job looked it all up meanwhile, or this very request did
        # before a kill. Both are newer than what is held here, or the same.
        return _answer(sheet.version, now, changed=True)
    edits = await _edits(context, request_id, sheet, found)
    if isinstance(edits, Refusal | Failure):
        return edits
    looked_up = tuple(
        replace(
            each,
            looked_at=found.at,
            # Its rows stay in the sheet, also if the account is for all from now on.
            only_here=each.only_here or answer.only_here,
        )
        for each, answer in zip(found.look_ups, found.answers, strict=True)
    )
    saved = await _save(context, request_id, sheet, edits, looked_up)
    if isinstance(saved, Failure):
        if (saved.detail or {}).get("check") == "same_change":
            # Saved before a kill, with what the look-ups gave then.
            return _answer(sheet.version, found.look_ups, changed=True)
        return not_saved(saved)
    return _answer(saved.version, looked_up, changed=bool(saved.parts))


def _answer(
    version: int, look_ups: Sequence[SavedLookUp], *, changed: bool
) -> ArtifactUpdateNowReturns:
    when = _when(look_ups)
    if when is None:
        raise ValueError("a sheet that was looked up again has its look-ups")
    return ArtifactUpdateNowReturns(
        version=version, changed=changed, looked_at=when, at_pos=0
    )


async def _edits(
    context: LinkContext, request_id: str, sheet: ArtifactAt, found: _Found
) -> tuple[ArtifactEdit, ...] | Refusal | Failure:
    """Give all that the answers change, but for what you decided by hand."""
    forms = context.own.get(ChangeParts).artifacts.forms
    zone = context.own.get(UpdateParts).zone()
    new_id = part_ids(lambda count: artifact_part_id_for(request_id, count))
    edited = Edited(sheet, ())
    for look_up, answer in zip(found.look_ups, found.answers, strict=True):
        done = await filled(forms, edited.at, look_up, answer.text, zone, new_id)
        if isinstance(done, Refused):
            return refusal("look_up_failed", _NOT_AS_BEFORE)
        if isinstance(done, Failure):
            # The sheet's own program failed, and no store did.
            return refusal("look_up_failed", _NOT_AS_BEFORE)
        edited = Edited(done.edited.at, (*edited.edits, *done.edited.edits))
    library = context.own.get(ArtifactParts).library
    hand = await library.your_hand(sheet.head.artifact_id, sheet.version)
    if isinstance(hand, Failure):
        return hand
    return left_as_yours(edited.edits, sheet, hand).edits


async def _save(
    context: LinkContext,
    request_id: str,
    sheet: ArtifactAt,
    edits: tuple[ArtifactEdit, ...],
    look_ups: tuple[SavedLookUp, ...],
) -> SavedVersion | Failure:
    artifacts = context.own.get(ChangeParts).artifacts
    form = TabbedForm(artifacts.forms, sheet.head.type)
    return await artifacts.store.save(
        ArtifactChange(
            artifact_id=sheet.head.artifact_id,
            change_id=request_id,
            edits=edits,
            by=ByLamplighter(),
            asker="kept_run" if sheet.head.kept_here else "you",
            # What an account gave, somebody else may have written.
            outside=True,
            line=replies.version_line(sheet, form, edited_parts(edits)),
            look_ups=look_ups,
        )
    )


READS: Mapping[str, ReadHandler] = {"artifact.look_up": artifact_look_up}
ACTS: Mapping[str, ActRow] = {
    "artifact.update_now": ActRow(handler=Prepared(artifact_update_now)),
}
