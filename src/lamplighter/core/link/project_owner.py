"""The fold's cases for your own acts on a session: its name, folder, place and delete.

A name, a folder, a move and a message taken back are saved in the
session's side log, so a run never meets them in its own stream. A
delete is saved in the service's own session, since the deleted session
has no stream left to hold it.
"""

from dataclasses import replace

from lamplighter.core import harness_texts
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.project_session import place_of_channel
from lamplighter.core.link.session_fold import Folded, SessionFold
from lamplighter.ports import Event, deleted_notice_id, service_session_id
from lamplighter.ports import owner_records as records

# The places a move may name.
_PLACES = ("mac", "phone")


def session_named(fold: SessionFold, event: Event) -> Folded | None:
    """Set the session's name, its folder, or both.

    A key the event leaves out was not touched, and a null one takes the
    name or the folder away. A session that has not begun keeps them
    for its first event.
    """
    payload = event.payload
    name = payload.get("name", fold.named)
    folder = payload.get("folder", fold.filed)
    if name is not None and not isinstance(name, str):
        return None
    if folder is not None and not isinstance(folder, str):
        return None
    named = replace(fold, named=name, filed=folder)
    session = named.session
    if session is None or (session.name, session.folder) == (name, folder):
        return Folded(named, (), True)
    session = replace(session, name=name, folder=folder)
    return Folded(
        replace(named, session=session), (records.SessionChange(session=session),), True
    )


def session_moved(fold: SessionFold, event: Event) -> Folded | None:
    """Set where the session's replies and questions go, and mark the move.

    A move before the session began is kept for its first event, and
    there is no timeline yet to mark it in.
    """
    to, by = event.payload.get("to"), event.payload.get("by")
    if to not in _PLACES or by not in ("you", "unpaired"):
        return None
    place: records.Place = "phone" if to == "phone" else "mac"
    moved = replace(fold, moved_to=place)
    if moved.session is None:
        return Folded(moved, (), True)
    session = replace(moved.session, reply_place=place)
    line = (
        harness_texts.MOVED_WHEN_UNPAIRED
        if by == "unpaired"
        else harness_texts.moved_to(place)
    )
    marker = records.MarkerItem(
        id=event.event_id, at=event.at, marker="moved", line=marked(line, "harness")
    )
    changes = (
        records.SessionChange(session=session),
        records.ItemChange(session=session.id, item=marker),
    )
    return Folded(replace(moved, session=session), changes, True)


def message_taken_back(fold: SessionFold, event: Event) -> Folded | None:
    """Show the message as taken back, under the id it would have run under.

    Its text is not saved: you took it back. A message taken back while it
    waited to begin its session is shown too, since you saw it waiting.
    """
    payload = event.payload
    message, channel = payload.get("message"), payload.get("channel")
    sent_at = payload.get("sent_at")
    if not isinstance(message, str) or not isinstance(channel, str):
        return None
    if not isinstance(sent_at, str):
        return None
    item = records.MessageItem(
        id=message,
        at=sent_at,
        text=marked("", "you"),
        sent_from=place_of_channel(channel),
        kept=False,
        taken_back=True,
    )
    return Folded(fold, (records.ItemChange(session=fold.session_id, item=item),), True)


def session_deleted(fold: SessionFold, event: Event) -> Folded | None:
    """Say that a session went, and give the notice that says where its export is.

    Only the service's own session holds a delete. The event is its own
    notice: no `notice_saved` goes with it.
    """
    notice = deleted_notice_of(event)
    gone = event.payload.get("session")
    if notice is None or not isinstance(gone, str):
        return None
    changes = (
        records.SessionDeleted(session=gone),
        records.NoticeChange(notice=notice),
    )
    return Folded(fold, changes, True)


def deleted_notice_of(event: Event) -> records.Notice | None:
    """Give the notice a `session_deleted` event is, or None if it does not fit.

    It names only where the export went: never a name or a word of the
    session, which is gone.
    """
    payload = event.payload
    gone, exported_to = payload.get("session"), payload.get("exported_to")
    out_id = payload.get("out_id")
    if event.session_id != service_session_id():
        return None
    if not isinstance(gone, str) or not isinstance(exported_to, str):
        return None
    if not isinstance(out_id, str):
        return None
    return records.Notice(
        id=deleted_notice_id(gone, exported_to),
        at=event.at,
        notice_kind="session_deleted",
        text=marked(harness_texts.session_deleted(exported_to), "harness"),
        needs_you=False,
        out_id=out_id,
        to_phone=False,
    )
