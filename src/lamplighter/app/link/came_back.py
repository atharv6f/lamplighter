"""Changes made to a copy of a document in another app: seeing them, and settling them.

The copy is compared with the file as it went out, or as it was last settled. What
you take in becomes a version of your own. What you let go is not shown again.
"""

import asyncio
import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

from lamplighter.app.chat import Connectors
from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Written
from lamplighter.app.link.artifact_change import ChangeParts, save_yours
from lamplighter.app.link.artifact_files import MEDIA_TYPES
from lamplighter.app.link.artifact_sends import agreed_file, seen_send, where_sent
from lamplighter.app.link.artifacts import artifact_at, tab_in
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.core.artifact_changes import Edited, part_ids
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.artifact_tabs import into_tab, tab_holding, tabs_of
from lamplighter.core.link import marked
from lamplighter.core.returned_changes import (
    FilePart,
    Returned,
    ReturnedChange,
    returned_changes,
    taken_in,
)
from lamplighter.ports import (
    ActChange,
    ArtifactAt,
    ArtifactSend,
    BlobHandle,
    BlobStore,
    Failure,
    HandedFile,
    SettledFile,
    WordReader,
    artifact_part_id_for,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

# More changes than anyone looks through, and all of them fit one answer.
MOST_CHANGES = 500
# The characters of the old and the new words in one answer, and in one change.
_ALL_WORDS = 200_000
_MOST_WORDS = 4_000
# How much of what both say is shown before the first word that differs.
_LEAD = 60

_NOTHING_BACK = "Changes to this copy don't come back."
_TAB_GONE = "The tab this is a copy of isn't there any more."
_NOT_HERE = "The file isn't here any more. Look again."
_NOT_THERE = "The copy isn't in Google Drive."
_NO_ACCOUNT = "The Google Drive account this copy is in isn't connected."
_SIGN_IN = "Google Drive needs you to sign in again."
_TOO_MANY = "Too much was changed there to show it here."
_OTHER_CHANGES = "take: a change isn't in the file."


@dataclass(frozen=True)
class CameBackParts:
    """What reading a copy back works with. `connectors` gives those of now."""

    words: WordReader
    blobs: BlobStore
    connectors: Callable[[], Connectors]


@dataclass(frozen=True)
class _File:
    file: HandedFile
    data: bytes
    changed_at: str | None = None


@dataclass(frozen=True)
class _Compared:
    """What came back, against `text`: the artifact as it is now, or the copy's tab."""

    returned: Returned
    text: ArtifactAt


async def artifact_came_back(
    context: LinkContext, params: records.ArtifactCameBackParams
) -> records.ArtifactCameBackReturns | Refusal | Failure:
    """Give what was changed in the copy, against the artifact as it is now."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    send = await seen_send(context, params.send)
    if isinstance(send, Refusal | Failure):
        return send
    if agreed_file(send) is None:
        return refusal("bad_request", _NOTHING_BACK)
    came = await _file_of(context, send, params.file)
    if isinstance(came, Refusal | Failure):
        return came
    now = await artifact_at(context, send.artifact_id, None)
    if isinstance(now, Refusal | Failure):
        return now
    compared = await _compared(context, send, came.data, now)
    if isinstance(compared, Refusal | Failure):
        return compared
    returned = compared.returned
    if len(returned.changes) > MOST_CHANGES:
        return refusal("not_brought_back", _TOO_MANY)
    if returned.changes and params.file is None:
        # Settling names it. Kept at every look, it would pile up.
        kept = await _parts(context).blobs.put(came.data, MEDIA_TYPES["word"])
        if isinstance(kept, Failure):
            return kept
    handle = came.file.file
    return records.ArtifactCameBackReturns(
        came=records.CameBack(
            blob=records.BlobRef(id=handle.sha256, bytes=handle.size),
            version=now.version,
            changed_at=came.changed_at,
            changes=_shown(returned.changes, _writer(send)),
            shown_only=returned.shown_only,
        ),
        at_pos=at_pos,
    )


async def artifact_settle(
    context: LinkContext, params: records.ArtifactSettleParams, client: str
) -> Plan:
    """Plan to take the chosen changes in, and to let the others go.

    It is worked out on the version you were shown, so the same request run again
    after a kill asks for the very same save.
    """

    async def write() -> Saved | Refusal | Failure:
        send = await seen_send(context, params.send)
        if isinstance(send, Refusal | Failure):
            return send
        agreed = agreed_file(send)
        if agreed is None:
            return refusal("bad_request", _NOTHING_BACK)
        came = await _kept(context, agreed.name, params.file)
        if isinstance(came, Refusal | Failure):
            return came
        now = await artifact_at(context, send.artifact_id, params.version)
        if isinstance(now, Refusal | Failure):
            return now
        compared = await _compared(context, send, came.data, now)
        if isinstance(compared, Refusal | Failure):
            return compared
        returned = compared.returned
        chosen = frozenset(params.take)
        if not chosen <= {each.change_id for each in returned.changes}:
            return refusal("bad_request", _OTHER_CHANGES)
        ids = part_ids(lambda count: artifact_part_id_for(params.request_id, count))
        taken = taken_in(returned, chosen, compared.text, ids)
        edits = into_tab(taken.edits, compared.text.tab)
        version: int | Refusal | Failure = now.version
        if edits:
            version = await save_yours(
                context.own.get(ChangeParts).artifacts,
                Edited(with_edits(now, edits), edits),
                params.request_id,
                client,
                outside=_writer(send) == "outside",
            )
        if isinstance(version, Refusal | Failure):
            return version
        parts = tuple(each.part_id for each in taken.parts)
        settled = SettledFile(came.file, parts, version)
        result = records.ArtifactSettleReturns(version=version, at_pos=0)
        return Saved(ActChange(settle=(send.send_id, settled)), result)

    return Plan(way=Written(write), state="")


# --- the file that came back


def _parts(context: LinkContext) -> CameBackParts:
    return context.own.get(CameBackParts)


async def _file_of(
    context: LinkContext, send: ArtifactSend, added: str | None
) -> _File | Refusal | Failure:
    agreed = agreed_file(send)
    assert agreed is not None, "only a copy that comes back is asked for"
    if (added is None) != (send.place == "google_drive"):
        return refusal("bad_request", "file: only for a copy on this Mac.")
    if added is not None:
        return await _kept(context, agreed.name, added)
    return await _from_drive(context, send, agreed.name)


async def _kept(
    context: LinkContext, name: str, sha256: str
) -> _File | Refusal | Failure:
    """Give the file with these bytes, kept from now on for as long as a new one."""
    blobs = _parts(context).blobs
    held = await blobs.held_as(sha256)
    if isinstance(held, Failure):
        return held
    if held is None:
        return refusal("no_such", _NOT_HERE)
    handle = BlobHandle(held.sha256, held.size, MEDIA_TYPES["word"])
    renewed = await blobs.renew(handle)
    if renewed is False:
        return refusal("no_such", _NOT_HERE)
    data = renewed if isinstance(renewed, Failure) else await blobs.get(handle)
    return data if isinstance(data, Failure) else _File(HandedFile(name, handle), data)


async def _from_drive(
    context: LinkContext, send: ArtifactSend, name: str
) -> _File | Refusal | Failure:
    where = await where_sent(context, send)
    if isinstance(where, Failure):
        return where
    if where is None:
        return refusal("no_such", _NOT_THERE)
    now = _parts(context).connectors()
    account, document = where
    if now.sent_documents is None or account not in now.document_accounts:
        return refusal("no_account", _NO_ACCOUNT)
    found = await now.sent_documents.read(account, document)
    if isinstance(found, Failure):
        return _not_read(found)
    data = found.word_file
    handle = BlobHandle(
        hashlib.sha256(data).hexdigest(), len(data), MEDIA_TYPES["word"]
    )
    return _File(HandedFile(name, handle), data, found.changed_at)


def _not_read(failure: Failure) -> Refusal:
    if failure.kind == "needs_user":
        return refusal("not_brought_back", _SIGN_IN)
    return refusal("not_brought_back", failure.message)


async def _compared(
    context: LinkContext, send: ArtifactSend, data: bytes, now: ArtifactAt
) -> _Compared | Refusal | Failure:
    """Compare a file that came back with the one that was last agreed on."""
    parts = _parts(context)
    agreed = agreed_file(send)
    assert agreed is not None, "only a copy that comes back is compared"
    version = send.version if send.settled is None else send.settled.version
    then = await artifact_at(context, send.artifact_id, version)
    if isinstance(then, Refusal | Failure):
        return then
    known = _parts_known(send, then)
    then, text = _text_of(send, then, known), _text_of(send, now, known)
    if isinstance(then, Refusal) or isinstance(text, Refusal):
        return refusal("no_such", _TAB_GONE)
    before = await parts.blobs.get(agreed.file)
    if isinstance(before, Failure):
        return before
    went, came = await parts.words.read(before), await parts.words.read(data)
    if isinstance(went, Failure) or isinstance(came, Failure):
        failed = went if isinstance(went, Failure) else came
        assert isinstance(failed, Failure), "one of the two failed"
        return refusal("not_brought_back", failed.message)
    ids = went.part_ids if send.settled is None else send.settled.part_ids
    if len(ids) != len(went.parts):
        # A newer reader may split the text of a settled file in another way.
        ids = went.part_ids
    # A long text takes a while to compare, and the service goes on meanwhile.
    returned = await asyncio.to_thread(
        returned_changes,
        tuple(map(FilePart, went.parts, ids)),
        tuple(zip(came.parts, came.part_ids, strict=True)),
        then,
        text,
    )
    return _Compared(returned, text)


def _parts_known(send: ArtifactSend, then: ArtifactAt) -> tuple[str, ...]:
    """Give the parts that the copy was last known to have."""
    if send.settled is None:
        return tuple(part.part_id for part in then.parts)
    return tuple(each for each in send.settled.part_ids if each is not None)


def _text_of(
    send: ArtifactSend, at: ArtifactAt, known: tuple[str, ...]
) -> ArtifactAt | Refusal:
    """Give what the copy is of: its tab, or all of an artifact without tabs.

    One that got its tabs after the copy was made has the text in one of them.
    """
    tab = send.tab
    if tab is None and tabs_of(at):
        holding = (tab_holding(at, each) for each in known)
        tab = next((each.part_id for each in holding if each is not None), None)
    return tab_in(at, tab)


# --- what you are shown


def _writer(send: ArtifactSend) -> records.TextSource:
    # Anyone you share it with there may have written it.
    return "outside" if send.place == "google_drive" else "you"


def _shown(
    changes: tuple[ReturnedChange, ...], writer: records.TextSource
) -> tuple[records.CameBackChange, ...]:
    room = min(_MOST_WORDS, _ALL_WORDS // (2 * max(1, len(changes))))
    shown: list[records.CameBackChange] = []
    for each in changes:
        skipped = (
            _alike(each.old, each.new)
            if max(map(len, (each.old, each.new))) > room
            else 0
        )
        shown.append(
            records.CameBackChange(
                id=each.change_id,
                sort=each.sort,
                old=_words(each.old[skipped:], "you", room, cut=skipped > 0),
                new=_words(each.new[skipped:], writer, room, cut=skipped > 0),
                both=each.both,
            )
        )
    return tuple(shown)


def _alike(old: str, new: str) -> int:
    """Give how much of the start both have in common, less a few words of it.

    Of a long part you are shown the place where it was changed.
    """
    ends = (at for at, (a, b) in enumerate(zip(old, new, strict=False)) if a != b)
    alike = next(ends, min(len(old), len(new)))
    return max(0, alike - _LEAD)


def _words(
    text: str, writer: records.TextSource, room: int, *, cut: bool
) -> records.MarkedText:
    return replace(marked(text[:room], writer), cut=cut or len(text) > room)


READS: Mapping[str, ReadHandler] = {"artifact.came_back": artifact_came_back}
ACTS: Mapping[str, ActRow] = {"artifact.settle": ActRow(handler=artifact_settle)}
