"""Counts the replies to you that wait for a client on the Mac to show them."""

from lamplighter.core.reply_places import ReplyPlaces
from lamplighter.ports import Failure, Outbox


async def results_waiting(outbox: Outbox, places: ReplyPlaces) -> int | Failure:
    """Give how many replies the link's clients on the Mac have not shown yet.

    The sender marks a question or a notice inside a session sent itself.
    The service's own notices wait for a client too, but they are not
    results, and their own list shows them. A reply the sender began to
    push to the phone before its session moved to the Mac waits for a
    client as well, so rows being sent count too.
    """
    due = await outbox.due()
    if isinstance(due, Failure):
        return due
    count = 0
    for out in due:
        if out.kind != "reply":
            continue
        on_the_link = await places.on_the_link(out.session_id, out.place)
        if isinstance(on_the_link, Failure):
            return on_the_link
        count += on_the_link
    return count
