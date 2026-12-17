"""The capability `manage_sessions`: you name a session and file it in a folder.

A name and a folder are a `session_named` in the session's side log, so a
run never meets them in its own stream and the fold shows them at once.
A session whose first message still waits may be named and filed too: the
fold keeps both for its first event.
"""

from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folders import folder_row
from lamplighter.app.link.session_now import session_now
from lamplighter.core.link.names import name_given, name_refused_because
from lamplighter.core.link.session_named import filed_event, renamed_event
from lamplighter.ports import (
    ActChange,
    Failure,
    FolderRow,
    NewEvent,
    SideLogEvents,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    SessionFileParams,
    SessionFileReturns,
    SessionRenameParams,
    SessionRenameReturns,
)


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
}
