"""The messages that went to your phone, from the outbox, as entries of what left."""

from collections.abc import Iterable, Iterator

from lamplighter.app.link.outward_left import Left
from lamplighter.core.reply_places import PHONE_CHANNEL
from lamplighter.ports import SentRow
from lamplighter.ports.owner_records import OutwardEntry


def phone_left(sent: Iterable[SentRow]) -> Iterator[Left]:
    """Give an entry for each row sent by the phone's channel.

    A row is one message to you, even when the channel showed it as two,
    such as a reply with its file. A row the Mac app showed never left.
    """
    for found in sent:
        row = found.row
        if found.channel != PHONE_CHANNEL or row.sent_at is None:
            continue
        entry = OutwardEntry(
            at=row.sent_at,
            outward_kind="phone_message",
            to=PHONE_CHANNEL,
            changes=False,
            session=row.session_id,
            count=1,
        )
        yield Left((row.sent_at, f"out:{row.out_id}"), entry)
