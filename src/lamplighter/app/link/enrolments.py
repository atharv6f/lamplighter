"""The keys' tries now open: each a text a new key must sign before it is enrolled.

A try lives only in the running service, for five minutes, which spans a
Touch ID prompt. One try is open for a key at a time: a new offer of the
same key takes the place of the old one. A kill ends every try, so the
app offers the key again.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from lamplighter.core.signed_texts import enrolment_text
from lamplighter.ports import utc_text
from lamplighter.ports.owner_records import Enrolment

ENROLMENT_LIFE = timedelta(seconds=300)


@dataclass(frozen=True)
class Offered:
    """One open try: the key's public half, the try as sent, and when it ends."""

    public_key: str
    enrolment: Enrolment
    ends: datetime


class Enrolments:
    """The tries open now, one for each key."""

    def __init__(self) -> None:
        """Start with none open."""
        self._by_key: dict[str, Offered] = {}

    def offer(
        self, public_key: str, key_id: str, try_id: str, now: datetime
    ) -> Enrolment:
        """Open a try for the key, in the place of any open for it, and give it."""
        ends = now + ENROLMENT_LIFE
        expires_at = utc_text(ends)
        enrolment = Enrolment(
            id=try_id,
            key=key_id,
            sign=enrolment_text(try_id, key_id, expires_at),
            expires_at=expires_at,
        )
        self._by_key[key_id] = Offered(public_key, enrolment, ends)
        return enrolment

    def open(self, try_id: str, now: datetime) -> Offered | None:
        """Give the open try with this id, or None: never made, ended or replaced."""
        for offered in self._by_key.values():
            if offered.enrolment.id == try_id and now < offered.ends:
                return offered
        return None

    def close(self, offered: Offered) -> None:
        """End a try once its key is enrolled, so it signs for no second one."""
        if self._by_key.get(offered.enrolment.key) == offered:
            del self._by_key[offered.enrolment.key]
