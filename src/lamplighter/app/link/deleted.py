"""The capability `deleted`: what you deleted, bringing it back, and emptying it.

A deleted chat, folder, job or comment is kept in the store, with its rows put aside. A
skill is kept in the config that held it last, a fact in the memory store and
an artifact in the artifact store. Each kind says here how one of it comes back.

Expected failures, and what each becomes:
- a thing that isn't in the list, as it was brought back or emptied since:
  `no_such`, and so is a check whose chat is deleted;
- a list that changed since you saw it, or a draft that can't take the
  skill: `changed_since_shown`.
Any other failure of a store is a fault.
"""

import hashlib
from collections.abc import Awaitable, Callable, Mapping
from typing import cast

from lamplighter.app.chat_delete import sessions_of
from lamplighter.app.comment_delete import comment_brought_back
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Written
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.deleted_skill import bring_back_skill, skills_in_use
from lamplighter.app.link.folders import FolderParts
from lamplighter.app.link.session_now import session_now
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.core import brought_back, sessions_brought_back, status_before
from lamplighter.core.harness_texts import emptied_for_good
from lamplighter.core.link import marked
from lamplighter.core.link.session_named import filed_event
from lamplighter.ports import (
    ActChange,
    ByYou,
    DeletedThing,
    Failure,
    JsonObject,
    SideLogEvents,
    ThingChange,
    ThingName,
    canonical_json,
    owner_wire,
    thing_name,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

# Each kind that can be deleted, as the link names it.
_KINDS: Mapping[str, records.DeletedKind] = {
    kind: kind for kind in records.DELETED_KIND_VALUES
}
_NOT_THERE = "That isn't in Deleted any more."
CHAT_IS_GONE = "The chat this check tells you in isn't there, so it can't come back."


async def deleted_list(
    context: LinkContext, params: records.DeletedListParams
) -> records.DeletedListReturns | Failure:
    """Give everything that can be brought back, the newest first."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    things = await listed_now(context)
    if isinstance(things, Failure):
        return things
    shown = tuple(map(_shown, things))
    return records.DeletedListReturns(things=shown, rev=_mark(shown), at_pos=at_pos)


async def deleted_bring_back(
    context: LinkContext, params: records.DeletedBringBackParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to put one deleted thing back where it was."""
    name = thing_name(params.thing_kind, params.id)
    if name is None:
        return refusal("no_such", _NOT_THERE)
    if name.kind == "fact":
        return await _bring_back_fact(context, name, ByYou(client))
    if name.kind == "artifact":
        return _bring_back_artifact(context, name, ByYou(client))
    thing = await context.own.get(KeptThings).store.get(name)
    if isinstance(thing, Failure):
        return thing
    if thing is None or thing.emptied_at is not None:
        return refusal("no_such", _NOT_THERE)
    return await _WAYS[name.kind](context, thing, ByYou(client))


async def deleted_empty(
    context: LinkContext, params: records.DeletedEmptyParams, client: str
) -> Plan | Failure:
    """Plan to empty everything in the list, as you saw it."""
    kept = context.own.get(KeptThings)
    things = await listed_now(context)
    if isinstance(things, Failure):
        return things

    async def write() -> Saved | Failure:
        at = utc_text(context.clock.now())
        change = await kept.emptying(things, ByYou(client), at)
        if isinstance(change, Failure):
            return change
        return Saved(change, records.DeletedEmptyReturns(emptied=len(things), at_pos=0))

    shown = tuple(map(_shown, things))
    return Plan(
        Written(write),
        state=_mark(shown),
        shown=params.expect,
        statement=(marked(emptied_for_good(len(things)), "harness"),),
        why="cannot_undo",
    )


async def clear_emptied(
    context: LinkContext, params: records.DeletedEmptyParams, answer: JsonObject
) -> JsonObject:
    """Clear what was emptied from the store's log file too, then answer."""
    del params
    context.own.get(KeptThings).clear_log()
    return answer


async def _bring_back_chat(
    context: LinkContext, thing: DeletedThing, by: ByYou
) -> Plan | Refusal | Failure:
    # A chat's changes are its own events, so no line of a change is saved.
    del by
    at = utc_text(context.clock.now())
    folder = thing.kept["folder"]
    folders = await context.own.get(FolderParts).store.all()
    if isinstance(folders, Failure):
        return folders
    gone = folder is not None and all(each.folder_id != folder for each in folders)
    session_id = thing.name.id
    out = SideLogEvents(session_id, (filed_event(session_id, None, at),))
    change = ActChange(
        restore=(thing.name,),
        side_logs=(out,) if gone else (),
        service=sessions_brought_back(sessions_of(thing), at),
    )
    return _saved(change)


async def _bring_back_folder(
    context: LinkContext, thing: DeletedThing, by: ByYou
) -> Plan | Refusal | Failure:
    at = utc_text(context.clock.now())
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    refiled: list[SideLogEvents] = []
    for session_id in _chats_of(thing):
        found = await session_now(context, session_id, head)
        if isinstance(found, Failure):
            return found
        # A chat deleted since, or put in another folder, stays as it is.
        if found is not None and found.session.folder is None:
            event = filed_event(session_id, thing.name.id, at)
            refiled.append(SideLogEvents(session_id, (event,)))
    after = {"name": thing.title}
    line = ThingChange(thing.name, "brought_back", at, by, None, after)
    change = ActChange(restore=(thing.name,), side_logs=tuple(refiled), changes=(line,))
    return _saved(change)


async def _bring_back_job(
    context: LinkContext, thing: DeletedThing, by: ByYou
) -> Plan | Refusal | Failure:
    if "chat" in thing.kept:
        head = await context.log.head()
        if isinstance(head, Failure):
            return head
        chat = await session_now(context, str(thing.kept["chat"]), head)
        if isinstance(chat, Failure):
            return chat
        if chat is None:
            return refusal("no_such", CHAT_IS_GONE)
    # It is on or paused as it was. The times it was due while it was deleted
    # are not made up for: the next look at the jobs starts from that moment.
    at, after = utc_text(context.clock.now()), {"name": thing.title}
    line = ThingChange(thing.name, "brought_back", at, by, None, after)
    back = _saved(ActChange(restore=(thing.name,), changes=(line,)))
    page = thing.kept.get("page")
    if not isinstance(page, str):
        return back
    store, way = context.own.get(KeptThings).artifacts.store, back.way
    assert isinstance(way, Saved)

    async def write() -> Saved | Failure:
        # The page goes first, so a kill between the two leaves the job to be brought
        # back again. One you emptied since is gone for good, and the job isn't.
        failed = await store.bring_back(page, by, "you")
        if failed is not None and failed.kind != "invalid_input":
            return failed
        return way

    return Plan(Written(write), state="")


async def _bring_back_comment(
    context: LinkContext, thing: DeletedThing, by: ByYou
) -> Plan | Refusal | Failure:
    # Its artifact is there, or deleted too: emptying an artifact empties its
    # deleted comments with it.
    return _saved(comment_brought_back(thing, utc_text(context.clock.now()), by))


async def take_up_comment(
    context: LinkContext, params: records.DeletedBringBackParams, answer: JsonObject
) -> JsonObject:
    """Have a comment that is back answered, if it still waits, then answer."""
    if params.thing_kind == "comment":
        context.own.get(KeptThings).comments.helpers.take_up(params.id)
    return answer


def _chats_of(thing: DeletedThing) -> list[str]:
    # The folder's own delete saved the list of the chats in it.
    return cast(list[str], thing.kept["chats"])


async def _bring_back_fact(
    context: LinkContext, name: ThingName, by: ByYou
) -> Plan | Refusal | Failure:
    store = context.own.get(MemoryParts).store
    item = await store.get(name.id)
    if isinstance(item, Failure):
        # The store says `invalid_input` for an id that names no fact.
        gone = item.kind == "invalid_input"
        return refusal("no_such", _NOT_THERE) if gone else item
    result = records.DeletedBringBackReturns(at_pos=0)
    if item.reason == "brought_back":
        # As a repeat after a kill finds it.
        return Plan(Saved(ActChange(), result), state="")
    if item.status != "forgotten":
        return refusal("no_such", _NOT_THERE)
    changes = await store.changes(item.id)
    if isinstance(changes, Failure):
        return changes
    back = brought_back(item, status_before(changes), utc_text(context.clock.now()))

    async def write() -> records.DeletedBringBackReturns | Refusal | Failure:
        changed = await store.change(item, back, by)
        if isinstance(changed, Failure):
            stale = changed.kind == "conflict"
            return refusal("no_such", _NOT_THERE) if stale else changed
        return result

    return Plan(Written(write), state="")


def _bring_back_artifact(context: LinkContext, name: ThingName, by: ByYou) -> Plan:
    store = context.own.get(KeptThings).artifacts.store

    async def write() -> records.DeletedBringBackReturns | Refusal | Failure:
        # One that is back already stays as it is, as a repeat after a kill
        # finds it.
        failed = await store.bring_back(name.id, by, "you")
        if failed is None:
            return records.DeletedBringBackReturns(at_pos=0)
        # The store says `invalid_input` for one emptied since or never made.
        gone = failed.kind == "invalid_input"
        return refusal("no_such", _NOT_THERE) if gone else failed

    return Plan(Written(write), state="")


def _saved(change: ActChange) -> Plan:
    result = records.DeletedBringBackReturns(at_pos=0)
    gone = refusal("no_such", _NOT_THERE)
    return Plan(Saved(change, result, clash=gone), state="")


# How each kind the store keeps comes back.
type _Way = Callable[
    [LinkContext, DeletedThing, ByYou], Awaitable[Plan | Refusal | Failure]
]
_WAYS: Mapping[str, _Way] = {
    "chat": _bring_back_chat,
    "comment": _bring_back_comment,
    "folder": _bring_back_folder,
    "job": _bring_back_job,
    "skill": bring_back_skill,
}


async def listed_now(context: LinkContext) -> tuple[DeletedThing, ...] | Failure:
    """Give everything that can be brought back now, the newest first."""
    kept = context.own.get(KeptThings)
    things = await kept.listed()
    if isinstance(things, Failure):
        return things
    if not any(each.name.kind == "skill" for each in things):
        return things
    # A skill you made again by hand, in its folder, isn't deleted.
    in_use = await skills_in_use(context)
    if isinstance(in_use, Failure):
        return in_use
    return tuple(
        each
        for each in things
        if each.name.kind != "skill" or each.name.id not in in_use
    )


def _shown(thing: DeletedThing) -> records.DeletedThing:
    return records.DeletedThing(
        thing_kind=_KINDS[thing.name.kind],
        id=thing.name.id,
        title=thing.title or "",
        deleted_at=thing.at,
    )


def _mark(things: tuple[records.DeletedThing, ...]) -> records.Rev:
    wire = [owner_wire.to_wire(each) for each in things]
    return hashlib.sha256(canonical_json(wire).encode("utf-8")).hexdigest()


async def _deleted_rev(context: LinkContext) -> records.Rev | Failure:
    # A link with no such parts, such as a test's that does not build them,
    # has nothing deleted.
    if context.own.find(KeptThings) is None:
        return _mark(())
    things = await listed_now(context)
    if isinstance(things, Failure):
        return things
    return _mark(tuple(map(_shown, things)))


READS: Mapping[str, ReadHandler] = {"deleted.list": deleted_list}

ACTS: Mapping[str, ActRow] = {
    "deleted.bring_back": ActRow(
        handler=deleted_bring_back, after_save=take_up_comment
    ),
    "deleted.empty": ActRow(handler=deleted_empty, after_save=clear_emptied),
}

MARKS: Mapping[records.CollectionName, MarkOf] = {"deleted": _deleted_rev}
