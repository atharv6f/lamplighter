"""Your chats, for a chat: a chat's name and folder, and a button that deletes it."""

from lamplighter.app.link.session_now import session_now
from lamplighter.app.own_pages.page import NO_REQUEST_YET, Asking, Change, Look, known
from lamplighter.core import Thing
from lamplighter.core.link.names import name_given, name_refused_because
from lamplighter.ports import Failure, PageChange, PageLink, PageStep
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    Folder,
    FolderListParams,
    FolderListReturns,
    Session,
    SessionFileParams,
    SessionRenameParams,
)

THIS = "this"
UNNAMED = "This chat"
NO_CHAT = "There is no chat with the id {id}. Search the chats for its id."
NO_FOLDER = (
    "There is no folder {to}. The person makes one in the list of chats. These are"
    " there: {names}."
)
_NO_FOLDERS = "none"


async def look(asking: Asking) -> Look | Refusal | Failure:
    """Give this chat's name and folder, and every folder there is."""
    folders = await _folders(asking)
    if not isinstance(folders, tuple):
        return folders
    session = await _session(asking, asking.chat)
    if not isinstance(session, Session):
        return Look(session) if isinstance(session, str) else session
    names = ", ".join(each.name for each in folders) or _NO_FOLDERS
    filed = _name_of(session.folder, folders) or "none"
    return Look(
        f"This chat ({asking.chat}): name {_called(session)!r}, folder {filed}.\n"
        f"Folders: {names}.\nSearch the chats for the id of another one."
    )


async def rename(
    asking: Asking, what: str, to: str | None
) -> Change | str | Refusal | Failure:
    """Give a chat a name, or take its name away."""
    session = await _session(asking, what)
    if not isinstance(session, Session):
        return session
    name = None if to is None else name_given(to)
    if to is not None and name is None:
        return name_refused_because()
    line = (
        "This chat has no name of its own." if name is None else f"Renamed to {name}."
    )
    was = _called(session)
    return Change(
        call="session.rename",
        params=SessionRenameParams(
            session=session.id, name=name, request_id=NO_REQUEST_YET
        ),
        shown=PageChange(line=line, page="chat", was=f"Named {was}.", id=session.id),
        step=PageStep("rename_chat", session.id, name),
        now=session.name or "",
        made=name or "",
        back=PageStep("rename_chat", session.id, session.name),
        asks_after_outside=False,
    )


async def move(
    asking: Asking, what: str, to: str | None
) -> Change | str | Refusal | Failure:
    """Put a chat in the folder with this name or id, or in none."""
    session = await _session(asking, what)
    if not isinstance(session, Session):
        return session
    folders = await _folders(asking)
    if not isinstance(folders, tuple):
        return folders
    folder = None if to is None else _folder(to, folders)
    if to is not None and folder is None:
        names = ", ".join(each.name for each in folders) or _NO_FOLDERS
        return NO_FOLDER.format(to=to, names=names)
    name = _called(session)
    put = None if folder is None else folder.id
    was = _name_of(session.folder, folders)
    return Change(
        call="session.file",
        params=SessionFileParams(
            session=session.id, folder=put, request_id=NO_REQUEST_YET
        ),
        shown=PageChange(
            line=_filed(name, None if folder is None else folder.name),
            page="chat",
            was=_filed(name, was),
            id=session.id,
        ),
        step=PageStep("move_chat", session.id, put),
        now=session.folder or "",
        made=put or "",
        back=PageStep("move_chat", session.id, session.folder),
        asks_after_outside=False,
    )


async def delete_button(asking: Asking, what: str) -> PageLink | str | Failure:
    """Give the button that asks you to delete a chat, as its own page does.

    The chat's own run can't delete it, and what a run says is no yes to a delete.
    """
    session = await _session(asking, what)
    if not isinstance(session, Session):
        return session
    return PageLink("chat", _called(session), session.id, act="delete")


async def _session(asking: Asking, what: str) -> Session | str | Failure:
    chat = asking.chat if what == THIS else what
    if chat != asking.chat:
        found = await known(asking, "chat", chat)
        if isinstance(found, Failure):
            return found
        if not isinstance(found, Thing):
            return NO_CHAT.format(id=what)
    context = asking.acts.context
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    now = await session_now(context, chat, head)
    if isinstance(now, Failure):
        return now
    return NO_CHAT.format(id=what) if now is None else now.session


async def _folders(asking: Asking) -> tuple[Folder, ...] | Refusal | Failure:
    found = await asking.acts.read("folder.list", FolderListParams(), FolderListReturns)
    return found.folders if isinstance(found, FolderListReturns) else found


def _folder(to: str, folders: tuple[Folder, ...]) -> Folder | None:
    # Its id comes first: an undo gives it, and a folder's name may be anything.
    said = to.strip().casefold()
    return next(
        (each for each in folders if each.id == to),
        next((each for each in folders if each.name.casefold() == said), None),
    )


def _name_of(folder_id: str | None, folders: tuple[Folder, ...]) -> str | None:
    return next((each.name for each in folders if each.id == folder_id), None)


def _called(session: Session) -> str:
    first = session.first_words
    return session.name or (first.text if first is not None else "") or UNNAMED


def _filed(name: str, folder: str | None) -> str:
    return f"{name} is in no folder." if folder is None else f"{name} is in {folder}."
