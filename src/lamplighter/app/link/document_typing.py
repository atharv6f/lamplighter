"""The act `document.type`: saves what you typed into a document in the app."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.artifact_change import ChangeParts, save_yours
from lamplighter.app.link.artifacts import artifact_at, tab_in
from lamplighter.app.link.context import LinkContext
from lamplighter.core.artifact_changes import Edited, part_ids
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.artifact_tabs import into_tab
from lamplighter.ports import (
    AddPart,
    ArtifactAt,
    Failure,
    JsonObject,
    Typed,
    TypedAway,
    TypedPart,
    TypedText,
    TypedTick,
    TypedWords,
    Unreadable,
    artifact_part_id_for,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    DocumentRun,
    DocumentTyped,
    DocumentTypeParams,
    DocumentTypeReturns,
)

# More pieces than anyone types between two saves, a long paste included.
MOST_TYPED = 2_000
_TOO_MANY = f"typed: from 1 to {MOST_TYPED}."
_NO_TEXT = "This artifact is no document."
_LEFT_OUT = "typed: a piece lacks what its kind needs."


@dataclass(frozen=True)
class TypingParts:
    """What the act uses: what turns typing in a document into edits."""

    typing: TypedText


async def document_type(
    context: LinkContext, params: DocumentTypeParams, client: str
) -> Plan:
    """Plan to save the typing as one version.

    It is worked out on the version you typed in, so the same request run
    again asks for the very same save.
    """
    artifacts = context.own.get(ChangeParts).artifacts
    typing = context.own.get(TypingParts).typing

    async def write() -> DocumentTypeReturns | Refusal | Failure:
        typed = _typed(params.typed)
        if isinstance(typed, Refusal):
            return typed
        at = await artifact_at(context, params.artifact, params.version)
        if isinstance(at, Refusal | Failure):
            return at
        text = tab_in(at, params.tab)
        if isinstance(text, Refusal):
            return text
        if text.head.type != "document" or "document" not in artifacts.forms:
            return refusal("bad_request", _NO_TEXT)
        edited = _edited(typing, at, text, typed, params.request_id)
        if isinstance(edited, Refusal):
            return edited
        if not edited.edits:
            return DocumentTypeReturns(version=at.version, added=(), at_pos=0)
        version = await save_yours(artifacts, edited, params.request_id, client)
        if isinstance(version, Refusal | Failure):
            return version
        added = tuple(
            edit.part_id for edit in edited.edits if isinstance(edit, AddPart)
        )
        return DocumentTypeReturns(version=version, added=added, at_pos=0)

    return Plan(way=Written(write), state="")


def _edited(
    typing: TypedText,
    at: ArtifactAt,
    text: ArtifactAt,
    typed: Sequence[Typed],
    request_id: str,
) -> Edited | Refusal:
    ids = part_ids(lambda count: artifact_part_id_for(request_id, count))
    edits = typing.edits(text, typed, ids)
    if isinstance(edits, Unreadable):
        return refusal("bad_change", "\n".join(edits.problems))
    edits = into_tab(edits, text.tab)
    return Edited(with_edits(at, edits), edits)


def _typed(asked: Sequence[DocumentTyped]) -> list[Typed] | Refusal:
    if not 1 <= len(asked) <= MOST_TYPED:
        return refusal("bad_request", _TOO_MANY)
    found = [_one(each) for each in asked]
    whole = [each for each in found if each is not None]
    return whole if len(whole) == len(found) else refusal("bad_request", _LEFT_OUT)


def _one(asked: DocumentTyped) -> Typed | None:
    runs = tuple(_run(run) for run in asked.runs or ())
    if asked.kind == "add":
        return TypedPart(asked.part, runs, asked.like)
    if asked.part is None:
        return None
    match asked.kind:
        case "write" if asked.runs is not None:
            if asked.row is None or asked.column is None:
                return TypedWords(asked.part, runs)
            return TypedWords(asked.part, runs, (asked.row, asked.column))
        case "tick" if asked.done is not None:
            return TypedTick(asked.part, asked.done)
        case "remove":
            return TypedAway(asked.part)
        case _:
            return None


def _run(run: DocumentRun) -> JsonObject:
    return {
        "text": run.text,
        "bold": run.bold,
        "italic": run.italic,
        "strike": run.strike,
        "code": run.code,
        "link": run.link,
        "number": run.number,
    }


ACTS: Mapping[str, ActRow] = {"document.type": ActRow(handler=document_type)}
