"""The mailbox for tests: made-up mail in memory, in the order it came."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import (
    MOST_NEW_MAIL,
    Clock,
    Failure,
    MailMark,
    NewMail,
    is_from,
    utc_text,
)


@dataclass(frozen=True, slots=True)
class MadeUpMail:
    """A made-up message: its id, its sender's address, and when it came."""

    id: str
    sender: str
    at: str


class InMemoryMailbox:
    """Made-up accounts, each with the mail that came. Satisfies Mailbox.

    A test adds to `mail`, in order, and a mail dated later comes at its time.
    It sets `failure` to have every call fail.
    """

    def __init__(self, clock: Clock) -> None:
        """Start with no mail in any account."""
        self._clock = clock
        self.mail: dict[str, list[MadeUpMail]] = {}
        self.failure: Failure | None = None
        self.asked: list[str] = []

    async def since(
        self, account: str, mark: MailMark, senders: Sequence[str]
    ) -> NewMail | Failure:
        """Give what came into the account after the mark."""
        self.asked.append(account)
        if self.failure is not None:
            return self.failure
        now = utc_text(self._clock.now())
        mail = [m for m in self.mail.get(account, []) if m.at <= now]
        # A place is how many messages had come by then.
        came = [m for m in mail if m.at >= mark.at]
        if mark.place is not None:
            came = mail[int(mark.place) :]
        wanted = [m.id for m in came if not senders or is_from(m.sender, senders)]
        named = wanted[-MOST_NEW_MAIL:]
        upto = MailMark(now, str(len(mail)))
        return NewMail(tuple(named), len(wanted) - len(named), upto)
