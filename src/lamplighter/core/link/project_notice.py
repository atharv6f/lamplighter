"""A notice the service saved, as the owner link shows it.

A notice is saved as a `notice_saved` event in the service's own session.
The stream gives it as a `notice` change, and `notice.list` reads the same
events, so the two always say the same.
"""

from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.session_fold import Folded, SessionFold
from lamplighter.ports import Event, service_session_id
from lamplighter.ports import owner_records as records


def notice_of(event: Event) -> records.Notice | None:
    """Give the notice a `notice_saved` event saved, or None if it does not fit.

    Only an event of the service's own session is a notice.
    """
    payload = event.payload
    notice_id, kind = payload.get("notice"), payload.get("notice_kind")
    text, needs_you = payload.get("text"), payload.get("needs_you")
    out_id, to_phone = payload.get("out_id"), payload.get("to_phone")
    if event.session_id != service_session_id():
        return None
    if not isinstance(notice_id, str) or kind not in records.NOTICE_KIND_VALUES:
        return None
    if not isinstance(text, str) or not isinstance(out_id, str):
        return None
    if not isinstance(needs_you, bool) or not isinstance(to_phone, bool):
        return None
    return records.Notice(
        id=notice_id,
        at=event.at,
        notice_kind=kind,
        text=marked(text, "harness"),
        needs_you=needs_you,
        out_id=out_id,
        to_phone=to_phone,
    )


def notice_saved(fold: SessionFold, event: Event) -> Folded | None:
    """Give the notice as a change of its own, or None if it does not fit."""
    notice = notice_of(event)
    if notice is None:
        return None
    return Folded(fold, (records.NoticeChange(notice=notice),), True)
