"""The capability `folders`: folders of chats, which only group them.

A folder changes nothing about what a session may do. The folders are rows
of their own table, written only by an act, and a session's folder is a
`session_named` in its side log. Removing a folder takes each of its
sessions out of it, in the same transaction, so no session is left filed
in a folder that is gone. The folder is kept for 30 days, with the list of
those sessions, and `deleted.bring_back` files them in it again. Renaming
one files each of its sessions in it once more, since a session's trace is
filed under the folder's name.

The failures each act expects: none from its store. A folder id that
names no folder is refused with `no_such` before anything is saved, and
the act lock keeps it there until the save.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.core.link.folder_list import folders_mark, folders_shown
from lamplighter.core.link.names import name_given, name_refused_because
from lamplighter.core.link.session_named import filed_event
from lamplighter.ports import (
    ActChange,
    ByYou,
    ChangeWord,
    DeletedThing,
    Failure,
    FolderRow,
    FolderStore,
    IdSource,
    LinkStore,
    SideLogEvents,
    ThingChange,
    ThingName,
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
    """What the folders' handlers read: the folders, what is in them, and new ids."""

    store: FolderStore
    links: LinkStore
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
    change = ActChange(
        folders=(row,), changes=(_change("made", None, row, row.created_at, client),)
    )
    return Plan(Saved(change, FolderCreateReturns(folder=made, at_pos=0)), state="")


async def folder_rename(
    context: LinkContext, params: FolderRenameParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a folder's new name. Its sessions stay in it.

    Each is filed in it once more: the trace store can't rename what it
    holds, and that event is what has the session's trace sent again.
    """
    name = name_given(params.name)
    if name is None:
        return refusal("bad_request", name_refused_because())
    found = await folder_row(context, params.folder)
    if not isinstance(found, FolderRow):
        return found
    if found.name == name:
        return Plan(Saved(ActChange(), FolderRenameReturns(at_pos=0)), state="")
    # Saved under the id it has, a folder is renamed and keeps its time.
    row = replace(found, name=name)
    chats = await _chats_in(context, params.folder)
    if isinstance(chats, Failure):
        return chats
    at = utc_text(context.clock.now())
    change = ActChange(
        side_logs=_filed(chats, params.folder, at),
        folders=(row,),
        changes=(_change("changed", found, row, at, client),),
    )
    return Plan(Saved(change, FolderRenameReturns(at_pos=0)), state="")


async def folder_remove(
    context: LinkContext, params: FolderRemoveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a folder's removal, and each of its sessions taken out of it."""
    found = await folder_row(context, params.folder)
    if not isinstance(found, FolderRow):
        return found
    chats = await _chats_in(context, params.folder)
    if isinstance(chats, Failure):
        return chats
    at = utc_text(context.clock.now())
    # A folder is never kept here: you alone file chats in one.
    folder = ThingName("folder", found.folder_id)
    thing = DeletedThing(folder, found.name, False, at, kept={"chats": [*chats]})
    change = ActChange(
        side_logs=_filed(chats, None, at),
        set_aside=(thing,),
        changes=(_change("deleted", found, None, at, client),),
    )
    return Plan(Saved(change, FolderRemoveReturns(at_pos=0)), state="")


async def _chats_in(context: LinkContext, folder_id: str) -> list[str] | Failure:
    links = await context.own.get(FolderParts).links.linked_to(
        ThingName("folder", folder_id)
    )
    if isinstance(links, Failure):
        return links
    return [link.source.id for link in links if link.how == "in"]


def _filed(
    chats: Sequence[str], folder_id: str | None, at: str
) -> tuple[SideLogEvents, ...]:
    """Give the events that file each chat in the folder, or in none."""
    return tuple(
        SideLogEvents(each, (filed_event(each, folder_id, at),)) for each in chats
    )


def _change(
    what: ChangeWord,
    before: FolderRow | None,
    after: FolderRow | None,
    at: str,
    client: str,
) -> ThingChange:
    row = after or before
    if row is None:
        raise ValueError("a change has a folder before it or after it")
    return ThingChange(
        thing=ThingName("folder", row.folder_id),
        what=what,
        at=at,
        by=ByYou(client),
        before=None if before is None else {"name": before.name},
        after=None if after is None else {"name": after.name},
    )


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
