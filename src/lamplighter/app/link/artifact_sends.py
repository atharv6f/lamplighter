"""Sending an artifact out: the press that hands it over, and how far each send is."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import partial

from lamplighter.app.link.act_runner import ActHandler, ActRow, Plan, Prepared, Saved
from lamplighter.app.link.artifact_files import (
    MEDIA_TYPES,
    FileMakers,
    StoreFailed,
    Zipped,
    file_named,
)
from lamplighter.app.link.artifacts import artifact_at, unseen
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.folding import session_events
from lamplighter.app.link.handed_calls import (
    HandedCallParts,
    handed_row,
    no_account_for,
)
from lamplighter.app.link.mac_rows import unfit
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.app.link.sent_changes import can_undo
from lamplighter.app.link.sheets import not_worked_out, owner_day
from lamplighter.core.accounts import is_connector_name, server_of
from lamplighter.core.context_build import unwrapped
from lamplighter.core.link import marked, timeline_of
from lamplighter.ports import (
    ActChange,
    ArtifactAt,
    ArtifactForm,
    ArtifactSend,
    ArtifactSends,
    ArtifactType,
    Effect,
    EffectState,
    Failure,
    HandedCall,
    HandedFile,
    JsonObject,
    send_id_for,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

_NOT_THERE = "An artifact of this type can't be sent there."
_KEPT_HERE = "All work is kept on this Mac. Turn that off in Settings to send this."
_WHO_TO = "people: an email needs someone to go to, and nothing else has any."
_MOST_WHY = 500
# What each type is sent out as. Google turns each into a file of its own kind.
_FILES: Mapping[ArtifactType, records.ArtifactFile] = {
    "document": "word",
    "sheet": "excel",
    "slides": "powerpoint",
}
_PRESSED: Mapping[records.SendPlace, str] = {
    "google_drive": "Put a copy of “{title}” in Google Drive",
    "notion": "Put a copy of “{title}” in Notion",
    "gmail": "Email “{title}” from Gmail",
}
_STATE_OF: Mapping[EffectState, records.SendState] = {
    "intended": "sending",
    "done": "sent",
    "resolved": "sent",
    "failed": "not_sent",
    "unknown": "unknown",
    "undone": "taken_back",
}


@dataclass(frozen=True)
class SendParts:
    """What sending works with.

    `sends` are the copies sent before, and `forms` give the words of an artifact
    for a place that takes text.
    """

    sends: ArtifactSends
    forms: Mapping[ArtifactType, ArtifactForm]


@dataclass(frozen=True)
class _Made:
    """What is sent: the call, and the file it holds, if it holds one."""

    at: ArtifactAt
    call: HandedCall
    file: HandedFile | None


async def _prepared(
    context: LinkContext, params: records.ArtifactSendParams, client: str
) -> ActHandler | Refusal | Failure:
    """Make what is sent, before the act's lock is taken, since a file takes a while."""
    del client
    if context.settings.held.get().keep_here:
        return refusal("all_kept_here", _KEPT_HERE)
    if bool(params.people) != (params.place == "gmail"):
        return refusal("bad_request", _WHO_TO)
    at = await artifact_at(context, params.artifact, params.version)
    if isinstance(at, Refusal | Failure):
        return at
    made = await _made(context, params, at)
    if isinstance(made, Refusal | Failure):
        return made
    given = context.own.get(HandedCallParts).given()
    refused = no_account_for(made.call, given)
    return partial(_plan, made) if refused is None else refused


async def _made(
    context: LinkContext, params: records.ArtifactSendParams, at: ArtifactAt
) -> _Made | Refusal | Failure:
    title = at.head.title
    if params.place == "notion":
        # Only a document reads as a page. A sheet's words would be its cells.
        form = context.own.get(SendParts).forms.get(at.head.type)
        if at.head.type != "document" or form is None:
            return refusal("no_such", _NOT_THERE)
        page: JsonObject = {
            "properties": {"title": title},
            "content": form.written(at, form.scope(at, None)),
        }
        call = HandedCall("notion", "create_page", {"pages": [page]}, params.account)
        return _Made(at, call, None)
    file = await _file(context, at)
    if isinstance(file, Refusal | Failure):
        return file
    if params.place == "google_drive":
        copy: JsonObject = {"title": title, "file": file.argument}
        return _Made(at, HandedCall("drive", "save_copy", copy, params.account), file)
    email: JsonObject = {
        "to": list(params.people or ()),
        "subject": title,
        "body": "",
        "file": file.argument,
    }
    return _Made(at, HandedCall("gmail", "send_file", email, params.account), file)


async def _file(context: LinkContext, at: ArtifactAt) -> HandedFile | Refusal | Failure:
    kind = _FILES.get(at.head.type)
    makers = context.own.get(FileMakers).by_type
    make = None if kind is None else makers.get((at.head.type, kind))
    if kind is None or make is None:
        return refusal("no_such", _NOT_THERE)
    made = await make(at, owner_day(context))
    if isinstance(made, StoreFailed):
        return made.failure
    if isinstance(made, Failure):
        return not_worked_out(made)
    # Only a sheet as CSV comes in several files, and none is sent as that.
    assert not isinstance(made, Zipped), "a file to send is one file"
    kept = await context.own.get(RunRecordParts).blobs.put(made, MEDIA_TYPES[kind])
    if isinstance(kept, Failure):
        return kept
    return HandedFile(file_named(at.head.title, kind), kept)


async def _plan(
    made: _Made, context: LinkContext, params: records.ArtifactSendParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the send: the row that asks you, and the copy's own row."""
    del client
    # Looked at again under the lock: it may have been deleted meanwhile.
    gone = await unseen(context, params.artifact)
    if gone is not None:
        return gone
    now = utc_text(context.clock.now())
    row = handed_row(
        made.call,
        request_id=params.request_id,
        text=_PRESSED[params.place].format(title=made.at.head.title),
        now=now,
        # The artifact is yours, whoever's words are in it, and you see on the card
        # what goes where. You pressed for this very call.
        outside=False,
        private=made.at.head.private,
    )
    refused = unfit(row, context.own.get(HandedCallParts).max_record_bytes)
    if refused is not None:
        return refused
    send = ArtifactSend(
        send_id=send_id_for(params.request_id),
        artifact_id=params.artifact,
        version=made.at.version,
        place=params.place,
        made_at=now,
        session_id=row.conversation,
        file=made.file,
    )
    result = records.ArtifactSendReturns(
        send=send.send_id, session=send.session_id, at_pos=0
    )
    change = ActChange(accept=(row,), send=send)
    return Plan(Saved(change, result), state="", session_id=send.session_id)


async def artifact_sends(
    context: LinkContext, params: records.ArtifactSendsParams
) -> records.ArtifactSendsReturns | Refusal | Failure:
    """Give the artifact's sends, each as far as its session says it is."""
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    refused = await unseen(context, params.artifact)
    if refused is not None:
        return refused
    sends = await context.own.get(SendParts).sends.of(params.artifact)
    if isinstance(sends, Failure):
        return sends
    shown: list[records.ArtifactSend] = []
    for send in sends:
        now = await _shown(context, send, head)
        if isinstance(now, Failure):
            return now
        shown.append(now)
    return records.ArtifactSendsReturns(sends=tuple(shown), at_pos=head)


async def _shown(
    context: LinkContext, send: ArtifactSend, head: int
) -> records.ArtifactSend | Failure:
    parts = context.feed.parts
    read = await session_events(parts.log, parts.outside, send.session_id, head + 1)
    if isinstance(read, Failure):
        return read
    told = timeline_of(*read)
    effects = await context.own.get(RunRecordParts).effects.effects_of(send.session_id)
    if isinstance(effects, Failure):
        return effects
    # The run makes one call. A row after the call's own is an undo of it.
    effect = next(iter(effects), None)
    step = next((i for i in told.items if isinstance(i, records.StepItem)), None)
    ended = any(run.ended_at is not None for run in told.runs.values())
    tool = effect.action.tool if effect is not None else step.tool if step else None
    people = None if effect is None else effect.action.args.get("to")
    to = ", ".join(map(str, people)) if isinstance(people, list) else None
    return records.ArtifactSend(
        id=send.send_id,
        version=send.version,
        place=send.place,
        at=send.made_at,
        session=send.session_id,
        state=_state(effect, step, ended=ended),
        account=server_of(tool) if tool and is_connector_name(tool) else None,
        to=None if to is None else marked(to, "you"),
        link=None if effect is None else link_of(send.place, effect.undo),
        effect=None if effect is None else effect.effect_id,
        can_undo=effect is not None and can_undo(effect),
        why_not=None if effect is None else _why_not(effect),
    )


def _why_not(effect: Effect) -> records.MarkedText | None:
    # What the app itself said. Words of the code's own are written for a model.
    said = None if effect.result is None else effect.result.output.get("text")
    if effect.state != "failed" or not isinstance(said, str):
        return None
    words, wrapper, _ = unwrapped(said)
    return None if wrapper is None else marked(words[:_MOST_WHY], "outside")


def _state(
    effect: Effect | None, step: records.StepItem | None, *, ended: bool
) -> records.SendState:
    if effect is not None:
        settled = effect.resolution
        if settled is not None and not settled.happened:
            return "not_sent"
        return _STATE_OF[effect.state]
    if step is not None and step.state == "asking":
        return "asking"
    return "not_sent" if ended else "starting"


def link_of(place: records.SendPlace, undo: JsonObject | None) -> str | None:
    """Give the address of a copy, from the id its undo would take it away by.

    The app's own answer holds an address too. It isn't used, since you would be
    led wherever that says.
    """
    arguments = None if undo is None else undo.get("arguments")
    if not isinstance(arguments, dict):
        return None
    if place == "google_drive" and isinstance(found := arguments.get("fileId"), str):
        return f"https://drive.google.com/open?id={found}" if _plain(found) else None
    pages = arguments.get("page_ids")
    if place == "notion" and isinstance(pages, list) and len(pages) == 1:
        page = str(pages[0]).replace("-", "")
        return f"https://www.notion.so/{page}" if _plain(page) else None
    return None


def _plain(found: str) -> bool:
    return found.isascii() and found.replace("-", "").replace("_", "").isalnum()


ACTS: Mapping[str, ActRow] = {"artifact.send": ActRow(handler=Prepared(_prepared))}
READS: Mapping[str, ReadHandler] = {"artifact.sends": artifact_sends}
