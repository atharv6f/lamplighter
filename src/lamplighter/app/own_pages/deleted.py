"""Deleted, for a chat: what can still come back, and bringing one of it back."""

from datetime import datetime
from typing import cast

from lamplighter.app.link.deleted import listed_now
from lamplighter.app.own_pages.page import NO_REQUEST_YET, Asking, Change, Look
from lamplighter.app.owner import told_zone
from lamplighter.ports import (
    DELETED_KEPT,
    DeletedThing,
    Failure,
    LeftOut,
    LeftOutKind,
    PageChange,
    PageLink,
    PageStep,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import DeletedBringBackParams, DeletedKind

PAGE = "deleted"
NOTHING_DELETED = "Nothing is in Deleted."
NOT_THERE = "Deleted holds no {what}. Look at deleted for the ids."
IN_DELETED = "in Deleted"
BACK = "back"
UNNAMED = "Untitled"
_MOST_SHOWN = 50
# The kinds with a page of their own to open once they are back.
_OPENS = ("chat", "folder", "job", "skill", "fact", "artifact")
# Their names are typed by you. The words of the others may come from outside.
_YOURS = ("chat", "folder", "job")
_LEFT_OUT: dict[str, LeftOutKind] = {
    "chat": "chat",
    "job": "job",
    "fact": "fact",
    "artifact": "artifact",
}


async def look(asking: Asking) -> Look | Failure:
    """Give what you deleted in the last 30 days, the newest first, each with its id."""
    found = await listed_now(asking.acts.context)
    if isinstance(found, Failure):
        return found
    told = [each for each in found if asking.knows_kept or not each.kept_here]
    left_out = tuple(
        LeftOut(_LEFT_OUT[each.name.kind], each.name.id, each.title or UNNAMED)
        for each in found
        if each not in told and each.name.kind in _LEFT_OUT
    )
    shown = told[:_MOST_SHOWN]
    lines = [_line(asking, each) for each in shown]
    if len(told) > len(shown):
        lines.append(f"And {len(told) - len(shown)} older ones, on the page deleted.")
    outside = any(each.name.kind not in _YOURS for each in shown)
    text = "\n".join(lines) if lines else NOTHING_DELETED
    return Look(text, (PageLink(PAGE, "Deleted"),), left_out, outside)


async def bring_back(
    asking: Asking, what: str, to: str | None
) -> Change | str | Refusal | Failure:
    """Put the deleted thing `what`, as chat/its-id, back where it was."""
    del to
    found = await listed_now(asking.acts.context)
    if isinstance(found, Failure):
        return found
    thing = next((each for each in found if _id_of(each) == what), None)
    if thing is None or (thing.kept_here and not asking.knows_kept):
        return NOT_THERE.format(what=what)
    # An account is disconnected and never deleted, so it has no place here.
    kind = cast(DeletedKind, thing.name.kind)
    opens = kind if kind in _OPENS else PAGE
    return Change(
        call="deleted.bring_back",
        params=DeletedBringBackParams(
            thing_kind=kind, id=thing.name.id, request_id=NO_REQUEST_YET
        ),
        shown=PageChange(
            line=f"{thing.title or UNNAMED} is back.",
            page=opens,
            id=thing.name.id if kind in _OPENS else None,
        ),
        step=PageStep("bring_back", what),
        now=IN_DELETED,
        made=BACK,
        # Deleting it again is one press on its own page.
        back=None,
        asks_after_outside=False,
    )


async def is_back(asking: Asking, what: str) -> bool | Failure:
    """Say whether the thing is out of Deleted."""
    found = await listed_now(asking.acts.context)
    if isinstance(found, Failure):
        return found
    return all(_id_of(each) != what for each in found)


def _id_of(thing: DeletedThing) -> str:
    return f"{thing.name.kind}/{thing.name.id}"


def _line(asking: Asking, thing: DeletedThing) -> str:
    zone = told_zone(asking.acts.context.settings.held.get())
    at = datetime.fromisoformat(thing.at).astimezone(zone)
    goes = at + DELETED_KEPT
    return (
        f"{_id_of(thing)}: {thing.title or UNNAMED!r}, deleted {at:%Y-%m-%d},"
        f" goes for good {goes:%Y-%m-%d}."
    )
