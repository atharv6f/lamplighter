"""The capability `folders`: folders of chats, which only group them.

A folder changes nothing about what a session may do. The folders are rows
of their own table, written only by an act, and a session's folder is a
`session_named` in its side log. Removing a folder takes each of its
sessions out of it, in the same transaction, so no session is left filed
in a folder that is gone.

The failures each act expects: none from its store. A folder id that
names no folder is refused with `no_such` before anything is saved, and
the act lock keeps it there until the save.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.core.event_types import READ_VERSION, SESSION_NAMED
from lamplighter.core.link.folder_list import folders_mark, folders_shown
from lamplighter.core.link.names import name_given, name_refused_because
from lamplighter.ports import (
    ActChange,
    Failure,
    FolderRow,
    FolderStore,
    IdSource,
    NewEvent,
    SideLogEvents,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    Folder,
    FolderCreateParams,
    FolderCreateReturns,
    FolderListParams,
    FolderListReturns,
    FolderRemoveParams,
    FolderRemoveReturns,
    FolderRenameParams,
    FolderRenameReturns,
    Rev,
)


@dataclass(frozen=True)
class FolderParts:
    """What the folders' handlers read: the folders, and the source of new ids."""

    store: FolderStore
    ids: IdSource


async def folder_list(
    context: LinkContext, params: FolderListParams
) -> FolderListReturns | Failure:
    """Give every folder, oldest first, each with how many sessions are filed in it."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    shown = await _shown(context.own.get(FolderParts))
    if isinstance(shown, Failure):
        return shown
    return FolderListReturns(folders=shown, rev=folders_mark(shown), at_pos=at_pos)


async def folder_create(
    context: LinkContext, params: FolderCreateParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a new folder, empty, with a new id."""
    del client
    name = name_given(params.name)
    if name is None:
        return refusal("bad_request", name_refused_because())
    parts = context.own.get(FolderParts)
    row = FolderRow(
        folder_id=parts.ids.new_id(),
        name=name,
        created_at=utc_text(context.clock.now()),
    )
    made = Folder(id=row.folder_id, name=name, sessions=0)
    return Plan(
        Saved(ActChange(folders=(row,)), FolderCreateReturns(folder=made, at_pos=0)),
        state="",
    )


async def folder_rename(
    context: LinkContext, params: FolderRenameParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a folder's new name. Its sessions stay in it."""
    del client
    name = name_given(params.name)
    if name is None:
        return refusal("bad_request", name_refused_because())
    found = await folder_row(context, params.folder)
    if not isinstance(found, FolderRow):
        return found
    # Saved under the id it has, a folder is renamed and keeps its time.
    row = replace(found, name=name)
    return Plan(
        Saved(ActChange(folders=(row,)), FolderRenameReturns(at_pos=0)), state=""
    )


async def folder_remove(
    context: LinkContext, params: FolderRemoveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a folder's removal, and each of its sessions taken out of it."""
    del client
    found = await folder_row(context, params.folder)
    if not isinstance(found, FolderRow):
        return found
    parts = context.own.get(FolderParts)
    filed = await parts.store.filed()
    if isinstance(filed, Failure):
        return filed
    at = utc_text(context.clock.now())
    unfiled = tuple(
        SideLogEvents(session_id, (_unfiled(session_id, at),))
        for session_id, folder in sorted(filed.items())
        if folder == params.folder
    )
    change = ActChange(side_logs=unfiled, remove_folders=(params.folder,))
    return Plan(Saved(change, FolderRemoveReturns(at_pos=0)), state="")


async def folder_row(
    context: LinkContext, folder_id: str
) -> FolderRow | Refusal | Failure:
    """Give the folder with this id, or refuse with `no_such` when there is none.

    An act that files a session calls it in its handler, so the act lock
    keeps the folder there until its save.
    """
    rows = await context.own.get(FolderParts).store.all()
    if isinstance(rows, Failure):
        return rows
    for row in rows:
        if row.folder_id == folder_id:
            return row
    return refusal("no_such", "No folder has that id.")


async def _shown(parts: FolderParts) -> tuple[Folder, ...] | Failure:
    rows = await parts.store.all()
    if isinstance(rows, Failure):
        return rows
    filed = await parts.store.filed()
    if isinstance(filed, Failure):
        return filed
    return folders_shown(rows, filed)


def _unfiled(session_id: str, at: str) -> NewEvent:
    # The name is left out, so only the folder is touched.
    payload = {"session": session_id, "folder": None}
    return NewEvent(SESSION_NAMED, READ_VERSION[SESSION_NAMED], payload, at)


async def _folders_rev(context: LinkContext) -> Rev | Failure:
    # A link with no folder parts, such as a test's that does not build
    # them, has no folders.
    parts = context.own.find(FolderParts)
    shown = () if parts is None else await _shown(parts)
    if isinstance(shown, Failure):
        return shown
    return folders_mark(shown)


READS: Mapping[str, ReadHandler] = {"folder.list": folder_list}

ACTS: Mapping[str, ActRow] = {
    "folder.create": ActRow(handler=folder_create),
    "folder.rename": ActRow(handler=folder_rename),
    "folder.remove": ActRow(handler=folder_remove),
}

MARKS: Mapping[CollectionName, MarkOf] = {"folders": _folders_rev}
