"""The capability `manage_sessions`: you name, file and export a session.

A name and a folder are a `session_named` in the session's side log, so a
run never meets them in its own stream and the fold shows them at once.
A session whose first message still waits may be named and filed too: the
fold keeps both for its first event.

An export writes a session's saved rows and the files they point at into
a folder you chose on this Mac, in a folder of its own named from the
request. A repeat finds that export whole and gives it again.

A delete always exports first, the same way, then removes the session
from every table in one transaction that also saves `session_deleted`
and its notice. The transaction writes nothing unless the rows still
match the export, so nothing added after the export is lost unseen.

A reply no client on the Mac has shown yet goes with its session: you
need not open a chat to delete it. A message on its way to the phone
still holds it.
"""

import logging
import os
from collections.abc import Awaitable, Callable, Mapping, Set
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Written
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folders import folder_row
from lamplighter.app.link.quiet_lanes import GOING_ON, THIS_CHAT
from lamplighter.app.link.session_now import session_now
from lamplighter.core.deleted_session import (
    deleted_event,
    deleted_notice,
    service_session_started,
)
from lamplighter.core.link.names import name_given, name_refused_because
from lamplighter.core.link.session_named import filed_event, renamed_event
from lamplighter.ports import (
    ActChange,
    Failure,
    FolderRow,
    NewEvent,
    ServiceEvents,
    SessionDelete,
    SideLogEvents,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    SessionDeleteParams,
    SessionDeleteReturns,
    SessionExportParams,
    SessionExportReturns,
    SessionFileParams,
    SessionFileReturns,
    SessionRenameParams,
    SessionRenameReturns,
)

_log = logging.getLogger(__name__)

# The words for each check that keeps a session from being deleted, by the
# name the store gives it, with the refusal's reason. An open run's words are
# worked out from what the run waits for.
_KEPT_BY = {
    "effects": ("not_settled", "An action of this chat has an outcome not yet known."),
    "unsent": ("not_settled", "A message of this chat to you is not yet sent."),
    "occurrences": ("not_settled", "This chat is a job's run not yet settled."),
    "waiting_message": ("not_settled", "A message of this chat still waits."),
}
SIGN_IN_FIRST = (
    "This chat waits for you to sign in again. Stop it, and you can delete it."
)
ANSWER_FIRST = "This chat waits for your answer. Answer it or stop it first."
_CHANGED = "The chat changed since you saw it. Nothing was deleted."


@dataclass(frozen=True)
class Exported:
    """What an export wrote: its folder, how many events it holds, its files.

    `files_sha256` is the export's own list: each file of rows by its name
    in the folder, with the SHA-256 of its text.
    """

    folder: Path
    events: int
    files_sha256: Mapping[str, str]


@dataclass(frozen=True)
class ManageSessionsParts:
    """What the acts on whole sessions do beside the log.

    `export` writes one session into the folder given, unless a whole
    export of it is there already, which it gives as it is. It refuses a
    session it cannot export whole, and writes nothing then. `folder_for`
    names that folder from the session and the request, so a repeat names
    the same one.

    `delete_refused` gives the store's refusal of a session's delete now,
    or None. It takes the out ids of the session's replies that only wait
    for the Mac, which do not hold it. `clear_after_delete` clears what
    still holds a deleted session's words outside its rows, and says
    whether all of it went.
    `files_left` is told the export's folder of a deleted session, whose
    files are now removed from the store where nothing else uses them.
    """

    export: Callable[[str, Path], Awaitable[Exported | Refusal | Failure]]
    folder_for: Callable[[str, str], str]
    delete_refused: Callable[[str, Set[str]], Failure | None]
    clear_after_delete: Callable[[str], bool]
    files_left: Callable[[Path], None]


async def session_rename(
    context: LinkContext, params: SessionRenameParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a session's new name, or its name taken away.

    The same name saves nothing.
    """
    del client
    name = None if params.name is None else name_given(params.name)
    if params.name is not None and name is None:
        return refusal("bad_request", name_refused_because())
    session = await _session(context, params.session)
    if not isinstance(session, records.Session):
        return session
    at = utc_text(context.clock.now())
    change = (
        ActChange()
        if session.name == name
        else _named(params.session, renamed_event(params.session, name, at))
    )
    return Plan(Saved(change, SessionRenameReturns(at_pos=0)), state="")


async def session_file(
    context: LinkContext, params: SessionFileParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a session filed in a folder, or taken out of its folder.

    A folder that is not there is refused before anything is saved, and
    the act lock keeps it there until the save. The same folder saves
    nothing.
    """
    del client
    session = await _session(context, params.session)
    if not isinstance(session, records.Session):
        return session
    if params.folder is not None:
        found = await folder_row(context, params.folder)
        if not isinstance(found, FolderRow):
            return found
    at = utc_text(context.clock.now())
    change = (
        ActChange()
        if session.folder == params.folder
        else _named(params.session, filed_event(params.session, params.folder, at))
    )
    return Plan(Saved(change, SessionFileReturns(at_pos=0)), state="")


async def session_export(
    context: LinkContext, params: SessionExportParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the export of a session into the folder you chose.

    The folder must be one on this Mac that the service may write in, or
    one not there yet in such a folder, which the export makes. A session
    whose first message still waits has nothing saved to export.
    """
    del client
    to = _writable(params.to)
    if isinstance(to, Refusal):
        return to
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, params.session, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return refusal("no_such", "No session has that id.")
    if not found.begun:
        return refusal("bad_request", "The session has not begun: nothing is saved.")
    parts = context.own.get(ManageSessionsParts)
    folder = to / parts.folder_for(params.session, params.request_id)
    return Plan(Written(lambda: _export(parts, params.session, folder)), state="")


async def _export(
    parts: ManageSessionsParts, session_id: str, folder: Path
) -> SessionExportReturns | Refusal | Failure:
    exported = await parts.export(session_id, folder)
    if not isinstance(exported, Exported):
        return exported
    return SessionExportReturns(
        path=str(exported.folder),
        events=exported.events,
        bytes=_bytes_in(exported.folder),
        at_pos=0,
    )


async def session_delete(
    context: LinkContext, params: SessionDeleteParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a session's delete, after its export into the folder you chose.

    It refuses, with nothing written, a session that is not there, one
    the store would not delete now, and one whose newest place is not the
    one you saw. The export is written before the plan is given, and a
    repeat finds it whole.
    """
    del client
    to = _writable(params.export_to)
    if isinstance(to, Refusal):
        return to
    session = await _session(context, params.session)
    if not isinstance(session, records.Session):
        return session
    parts = context.own.get(ManageSessionsParts)
    unshown = await _unshown_on_mac(context, params.session)
    if isinstance(unshown, Failure):
        return unshown
    kept = _kept_by(parts.delete_refused(params.session, unshown), session)
    if kept is not None:
        return kept
    if session.newest_pos != params.expect:
        return refusal("changed_since_shown", _CHANGED)
    folder = to / parts.folder_for(params.session, params.request_id)
    exported = await parts.export(params.session, folder)
    if not isinstance(exported, Exported):
        return exported
    at = utc_text(context.clock.now())
    result = SessionDeleteReturns(
        path=str(exported.folder),
        events=exported.events,
        bytes=_bytes_of_rows(exported),
        at_pos=0,
    )
    change = _deleted(params.session, exported, unshown, at)
    clash = refusal("changed_since_shown", _CHANGED)
    return Plan(Saved(change, result, clash=clash), state="")


async def clear_deleted(
    context: LinkContext, params: SessionDeleteParams, answer: JsonObject
) -> JsonObject:
    """Clear what a deleted session left outside its rows, then answer.

    A delete saves no refusal, so this runs only after a delete was saved.
    """
    parts = context.own.get(ManageSessionsParts)
    if not parts.clear_after_delete(params.session):
        # The rows are gone, so this is told in the log, not undone.
        _log.warning("A deleted session's audit packets could not be removed.")
    parts.files_left(Path(str(answer["path"])))
    return answer


async def delete_again(
    context: LinkContext, params: SessionDeleteParams, saved: JsonObject
) -> JsonObject | Failure:
    """Answer a repeat of a saved delete, and clear what the first left.

    A kill between the save and its clearing leaves the clearing undone,
    so the repeat does it.
    """
    pos = await context.log.head()
    if isinstance(pos, Failure):
        return pos
    return await clear_deleted(context, params, {**saved, "at_pos": pos})


def _kept_by(
    refused: Failure | None, session: records.Session
) -> Refusal | Failure | None:
    # The store names the check that keeps the session. Its own session,
    # which holds the notices, is no chat you can delete.
    if refused is None:
        return None
    check = refused.detail.get("check")
    if refused.kind == "conflict" and check == "open_run":
        return refusal("run_open", _open_run_words(session))
    if refused.kind == "conflict" and isinstance(check, str) and check in _KEPT_BY:
        reason, words = _KEPT_BY[check]
        return refusal(reason, words)
    if refused.kind == "invalid_input":
        return refusal("bad_request", refused.message)
    return refused


def _open_run_words(session: records.Session) -> str:
    # A run that waits for you is open with nothing to see going on, so the
    # words say what it waits for.
    if session.sign_in_wait is not None:
        return SIGN_IN_FIRST
    if session.question is not None:
        return ANSWER_FIRST
    return GOING_ON.format(chats=THIS_CHAT)


async def _unshown_on_mac(
    context: LinkContext, session_id: str
) -> frozenset[str] | Failure:
    # The session's replies that only wait for a client on the Mac to show
    # them. The sender marks any other message for the Mac sent within
    # moments, and ends the service if its row is gone by then, so such a
    # message holds the session. The store itself holds a reply whose send
    # to the phone is going on from before the session moved to the Mac.
    due = await context.outbox.due()
    if isinstance(due, Failure):
        return due
    unshown: set[str] = set()
    for out in due:
        if out.session_id != session_id or out.kind != "reply":
            continue
        on_the_link = await context.places.on_the_link(session_id, out.place)
        if isinstance(on_the_link, Failure):
            return on_the_link
        if on_the_link:
            unshown.add(out.out_id)
    return frozenset(unshown)


def _deleted(
    session_id: str, exported: Exported, unshown: frozenset[str], at: str
) -> ActChange:
    # The delete, and the record that it happened, which is its own notice.
    folder = str(exported.folder)
    event = deleted_event(session_id, exported.events, folder, at)
    return ActChange(
        delete=SessionDelete(session_id, exported.files_sha256, unshown),
        service=ServiceEvents(started=service_session_started(at), events=(event,)),
        enqueue=(deleted_notice(session_id, folder),),
    )


def _bytes_of_rows(exported: Exported) -> int:
    # The space the rows took, as their export's files measure it. The
    # files the rows point at are not counted: another session may use one,
    # and a sweep after the delete, with no command at work, says which.
    return sum(
        (exported.folder / name).stat().st_size for name in exported.files_sha256
    )


def _writable(to_text: str) -> Path | Refusal:
    # A folder on this Mac that the service may write in. A folder not
    # there yet is taken when the folder it would sit in is one: the export
    # makes it, so the app can offer a folder of its own, such as one in
    # the owner's home, before the owner has ever exported. A deeper path
    # not there is refused, as a mistyped one likely is.
    to = Path(to_text)
    there = to if to.exists() else to.parent
    if not (to.is_absolute() and there.is_dir() and os.access(there, os.W_OK)):
        return refusal("bad_request", "The service cannot write in that folder.")
    return to


def _bytes_in(folder: Path) -> int:
    # The size of every file the export wrote, its blobs' folder included.
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


async def _session(
    context: LinkContext, session_id: str
) -> records.Session | Refusal | Failure:
    # The session as it is now, begun or waiting, or `no_such`.
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, session_id, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return refusal("no_such", "No session has that id.")
    return found.session


def _named(session_id: str, event: NewEvent) -> ActChange:
    return ActChange(side_logs=(SideLogEvents(session_id, (event,)),))


ACTS: Mapping[str, ActRow] = {
    "session.rename": ActRow(handler=session_rename),
    "session.file": ActRow(handler=session_file),
    "session.export": ActRow(handler=session_export),
    # A turn writes the session's rows as it goes, so a delete waits for
    # both lanes to be quiet and holds them until its rows are gone.
    "session.delete": ActRow(
        handler=session_delete,
        after_save=clear_deleted,
        on_repeat=delete_again,
        quiet_lanes=True,
    ),
}
