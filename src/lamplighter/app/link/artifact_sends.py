"""Sending an artifact out: the press that hands it over, and how far each send is."""

import base64
from collections.abc import Mapping
from dataclasses import dataclass
from functools import partial

from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link.act_runner import ActHandler, ActRow, Plan, Prepared, Saved
from lamplighter.app.link.artifact_files import (
    MEDIA_TYPES,
    MOST_PIECE_BYTES,
    FileMakers,
    StoreFailed,
    Zipped,
    file_named,
    title_with_tab,
)
from lamplighter.app.link.artifacts import artifact_at, tab_in, unseen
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
from lamplighter.core.page_proposal import ProposalRefused, proposed_call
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
_NO_FILE = "No copy with a file has that id."
_OFFSET_OUTSIDE = "offset: must be from 0 to the end of the file."
_KEPT_HERE = "All work is kept on this Mac. Turn that off in Settings to send this."
_WHO_TO = "people: an email needs someone to go to, and nothing else has any."
_ONLY_A_PAGE = "what: a page's button needs it, and nothing else has one."
_ALL_IN_WHAT = "what: it says all there is, so no account and no people go with it."
_ONE_AT_A_TIME = "The last thing this page asked for still waits for an answer."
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
_PROPOSED = "Do what a button on “{title}” proposes"
# Apps on this Mac, where a copy is only opened. Nothing is sent, so you aren't asked.
_OPENED_HERE = frozenset[records.SendPlace]({"word", "pages"})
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
    """What is sent: the call, the file it holds, if it holds one, and what was pressed.

    `from_page` says that a page's script wrote what is in the call.
    """

    at: ArtifactAt
    call: HandedCall
    file: HandedFile | None
    pressed: str
    from_page: bool = False


async def _prepared(
    context: LinkContext, params: records.ArtifactSendParams, client: str
) -> ActHandler | Refusal | Failure:
    """Make what is sent, before the act's lock is taken, since a file takes a while."""
    del client
    if params.what is None and bool(params.people) != (params.place == "gmail"):
        return refusal("bad_request", _WHO_TO)
    if params.what is not None and (params.people or params.account):
        return refusal("bad_request", _ALL_IN_WHAT)
    here = params.place in _OPENED_HERE
    if context.settings.held.get().keep_here and not here:
        return refusal("all_kept_here", _KEPT_HERE)
    at = await artifact_at(context, params.artifact, params.version)
    if isinstance(at, Refusal | Failure):
        return at
    title, at = title_with_tab(at, params.tab), tab_in(at, params.tab)
    if isinstance(at, Refusal):
        return at
    if (at.head.type == "page") != (params.what is not None):
        return refusal("bad_request", _ONLY_A_PAGE)
    if here:
        if at.head.type != "document":
            return refusal("no_such", _NOT_THERE)
        file = await _file(context, at, title)
        return file if isinstance(file, Refusal | Failure) else partial(_opens, file)
    made = await _made(context, params, at, title)
    if isinstance(made, Refusal | Failure):
        return made
    given = context.own.get(HandedCallParts).given()
    refused = no_account_for(made.call, given)
    return partial(_plan, made) if refused is None else refused


async def _made(
    context: LinkContext, params: records.ArtifactSendParams, at: ArtifactAt, title: str
) -> _Made | Refusal | Failure:
    if params.what is not None:
        proposed = proposed_call(params.place, params.what)
        if isinstance(proposed, ProposalRefused):
            return refusal("bad_change", proposed.why)
        return _Made(at, proposed, None, _PROPOSED.format(title=title), from_page=True)
    if params.place not in _PRESSED:
        return refusal("no_such", _NOT_THERE)
    pressed = _PRESSED[params.place].format(title=title)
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
        return _Made(at, call, None, pressed)
    file = await _file(context, at, title)
    if isinstance(file, Refusal | Failure):
        return file
    if params.place == "google_drive":
        copy: JsonObject = {"title": title, "file": file.argument}
        call = HandedCall("drive", "save_copy", copy, params.account)
        return _Made(at, call, file, pressed)
    email: JsonObject = {
        "to": list(params.people or ()),
        "subject": title,
        "body": "",
        "file": file.argument,
    }
    call = HandedCall("gmail", "send_file", email, params.account)
    return _Made(at, call, file, pressed)


async def _file(
    context: LinkContext, at: ArtifactAt, title: str
) -> HandedFile | Refusal | Failure:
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
    return HandedFile(file_named(title, kind), kept)


async def _plan(
    made: _Made, context: LinkContext, params: records.ArtifactSendParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the send: the row that asks you, and the copy's own row."""
    del client
    # Looked at again under the lock: it may have been deleted meanwhile.
    gone = await unseen(context, params.artifact)
    if gone is not None:
        return gone
    if made.from_page:
        waits = await _last_one_waits(context, params.artifact, params.tab)
        if waits is not None:
            return waits
    now = utc_text(context.clock.now())
    row = handed_row(
        made.call,
        request_id=params.request_id,
        text=made.pressed,
        now=now,
        # An artifact is yours, whoever's words are in it, and you pressed for this
        # very call. What a page proposes is its script's pick, which you didn't see.
        outside=made.from_page,
        kept_here=made.at.head.kept_here,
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
        tab=params.tab,
    )
    result = records.ArtifactSendReturns(
        send=send.send_id, session=send.session_id, at_pos=0
    )
    change = ActChange(accept=(row,), send=send)
    return Plan(Saved(change, result), state="", session_id=send.session_id)


async def _last_one_waits(
    context: LinkContext, artifact: str, tab: str | None
) -> Refusal | Failure | None:
    """Refuse a second question of a page, which could hide behind the first.

    A copy of another tab may be newer. One without a tab was made before there
    were any, maybe by this very page.
    """
    kept = context.own.get(KeptThings)
    sends = await kept.artifacts.sends.of(artifact)
    if isinstance(sends, Failure):
        return sends
    for send in [each for each in sends if each.tab in (tab, None)][:1]:
        is_open = await kept.sends.is_open(send)
        if isinstance(is_open, Failure):
            return is_open
        if is_open:
            return refusal("run_open", _ONE_AT_A_TIME)
    return None


async def _opens(
    file: HandedFile,
    context: LinkContext,
    params: records.ArtifactSendParams,
    client: str,
) -> Plan | Refusal | Failure:
    """Plan a copy for an app on this Mac: its own row, and nobody is asked."""
    del client
    gone = await unseen(context, params.artifact)
    if gone is not None:
        return gone
    send = ArtifactSend(
        send_id=send_id_for(params.request_id),
        artifact_id=params.artifact,
        version=params.version,
        place=params.place,
        made_at=utc_text(context.clock.now()),
        session_id=None,
        file=file,
        tab=params.tab,
    )
    result = records.ArtifactSendReturns(send=send.send_id, session=None, at_pos=0)
    return Plan(Saved(ActChange(send=send), result), state="")


async def artifact_sent_file(
    context: LinkContext, params: records.ArtifactSentFileParams
) -> records.ArtifactSentFileReturns | Refusal | Failure:
    """Give a piece of the file that was made for a copy."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    send = await seen_send(context, params.send)
    if isinstance(send, Refusal | Failure):
        return send
    if send.file is None:
        return refusal("no_such", _NO_FILE)
    data = await context.own.get(RunRecordParts).blobs.get(send.file.file)
    if isinstance(data, Failure):
        return data
    offset = params.offset or 0
    if not 0 <= offset <= len(data):
        return refusal("bad_request", _OFFSET_OUTSIDE)
    end = offset + MOST_PIECE_BYTES
    return records.ArtifactSentFileReturns(
        base64=base64.b64encode(data[offset:end]).decode("ascii"),
        next_offset=end if end < len(data) else None,
        at_pos=at_pos,
    )


async def seen_send(
    context: LinkContext, send_id: str
) -> ArtifactSend | Refusal | Failure:
    """Give a copy of an artifact you may see, or the refusal to answer with."""
    send = await context.own.get(SendParts).sends.get(send_id)
    if isinstance(send, Failure):
        return send
    if send is None:
        return refusal("no_such", _NO_FILE)
    return await unseen(context, send.artifact_id) or send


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
    if send.session_id is None:
        return _opened_here(send)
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
        version=_agreed_version(send),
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
        file=_sent_file(send),
        tab=send.tab,
    )


def _opened_here(send: ArtifactSend) -> records.ArtifactSend:
    return records.ArtifactSend(
        id=send.send_id,
        version=_agreed_version(send),
        place=send.place,
        at=send.made_at,
        session=None,
        state="sent",
        account=None,
        to=None,
        link=None,
        effect=None,
        can_undo=False,
        why_not=None,
        file=_sent_file(send),
        tab=send.tab,
    )


def _agreed_version(send: ArtifactSend) -> int:
    return send.version if send.settled is None else send.settled.version


def agreed_file(send: ArtifactSend) -> HandedFile | None:
    """Give the file that you and the copy last agreed on, if its changes come back.

    Only a document's do. A file on its way in an email is out of reach.
    """
    file = send.file if send.settled is None else send.settled.file
    is_word = file is not None and file.file.media_type == MEDIA_TYPES["word"]
    return file if is_word and send.place != "gmail" else None


def _sent_file(send: ArtifactSend) -> records.SentFile | None:
    file = agreed_file(send)
    if file is None:
        return None
    blob = records.BlobRef(id=file.file.sha256, bytes=file.file.size)
    return records.SentFile(name=file.name, blob=blob, settled=send.settled is not None)


async def where_sent(
    context: LinkContext, send: ArtifactSend
) -> tuple[str, str] | None | Failure:
    """Give the account a copy is in and its id there, or None while it isn't there."""
    if send.session_id is None:
        return None
    effects = await context.own.get(RunRecordParts).effects.effects_of(send.session_id)
    if isinstance(effects, Failure):
        return effects
    effect = next(iter(effects), None)
    if effect is None or _state(effect, None, ended=True) != "sent":
        return None
    found = _undo_arguments(effect.undo).get("fileId")
    return (server_of(effect.action.tool), found) if isinstance(found, str) else None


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
    arguments = _undo_arguments(undo)
    if place == "google_drive" and isinstance(found := arguments.get("fileId"), str):
        return f"https://drive.google.com/open?id={found}" if _plain(found) else None
    pages = arguments.get("page_ids")
    if place == "notion" and isinstance(pages, list) and len(pages) == 1:
        page = str(pages[0]).replace("-", "")
        return f"https://www.notion.so/{page}" if _plain(page) else None
    return None


def _undo_arguments(undo: JsonObject | None) -> JsonObject:
    arguments = None if undo is None else undo.get("arguments")
    return arguments if isinstance(arguments, dict) else {}


def _plain(found: str) -> bool:
    return found.isascii() and found.replace("-", "").replace("_", "").isalnum()


ACTS: Mapping[str, ActRow] = {"artifact.send": ActRow(handler=Prepared(_prepared))}
READS: Mapping[str, ReadHandler] = {
    "artifact.sends": artifact_sends,
    "artifact.sent_file": artifact_sent_file,
}
