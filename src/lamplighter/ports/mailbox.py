"""The port for new email: which messages came into an account since a mark."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure

MOST_SENDERS = 20
# The most messages one answer names. A run reads them all, so more would be
# too much for one.
MOST_NEW_MAIL = 40
_MOST_SENDER_CHARS = 254
# The ids an account of Gmail is given: the app's name, then a number.
_MAIL_ACCOUNT = re.compile(r"gmail([1-9][0-9]{0,8})?")
# An id goes into the line a run is given in the harness's own words, so it is
# only ever letters, digits and two marks: no word of a mail fits in it.
_MESSAGE_ID = re.compile(r"[0-9A-Za-z_-]{1,64}")
# A sender goes into a search, so it holds nothing a search reads as its own.
_SENDER = re.compile(
    r"(?:[a-z0-9_][a-z0-9._%+-]*@)?(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z0-9-]{2,}"
)


@dataclass(frozen=True, slots=True)
class MailMark:
    """Up to where an account's mail was looked at.

    `at` is a saved time: all mail that came before it was looked at.
    `place` is the service's own name for the same point, or None when it
    was never asked for one.
    """

    at: str
    place: str | None = None


@dataclass(frozen=True, slots=True)
class SavedMailMark:
    """A job's own mark in one account, or None in its place to take it away."""

    job_id: str
    account: str
    mark: MailMark | None


@dataclass(frozen=True, slots=True)
class NewMail:
    """The messages that came since a mark, oldest first, and the mark after them.

    `more` counts the ones that came before these and are not named, for an
    account not looked at for long. A few of them may be from other senders.
    """

    ids: tuple[str, ...]
    more: int
    upto: MailMark


@dataclass(frozen=True, slots=True)
class ArrivedMail:
    """The new email that started a run: the account's id, and what came into it."""

    account: str
    ids: tuple[str, ...]
    more: int = 0


class Mailbox(Protocol):
    """Asks an email service what came in, and reads no message.

    Callers can rely on this:

    - Every message received after the mark is given by this call, or by the
      next one from the mark this one gives back. A message may be given twice,
      never left out, however long the time between two calls.
    - What you sent, a draft, spam and what is in the trash are not new mail.
    - With `senders`, only mail from one of them is given. A sender is an
      address, or a domain with every domain under it. Whoever sends a mail
      writes its sender's name, so this says what is wanted, never whom to trust.
      After a long time with no call, a message may be given whose sender only
      looks like one of them.
    - Only ids come back: no address, subject or text of a mail.
    - An answer names at most `MOST_NEW_MAIL` messages. When more came, the
      mark is short of the rest, or `more` counts them.
    - `needs_user` means only a new sign-in helps, `denied` that the service
      refuses this account's question for good, and any other failure may pass.
    """

    async def since(
        self, account: str, mark: MailMark, senders: Sequence[str]
    ) -> NewMail | Failure:
        """Give what came into the account after the mark."""
        ...


def is_arrived(mail: ArrivedMail) -> bool:
    """Say whether this can be the mail that started a run: an account and new ids."""
    return (
        is_mail_account(mail.account)
        and 1 <= len(mail.ids) <= MOST_NEW_MAIL
        and len(set(mail.ids)) == len(mail.ids)
        and all(map(is_message_id, mail.ids))
        and mail.more >= 0
    )


def is_mail_account(account: str) -> bool:
    """Say whether an account's id is one of an email service that can be asked."""
    return _MAIL_ACCOUNT.fullmatch(account) is not None


def is_message_id(text: str) -> bool:
    """Say whether a text can be a message's id."""
    return _MESSAGE_ID.fullmatch(text) is not None


def is_sender(text: str) -> bool:
    """Say whether a text in small letters is an email address or a domain."""
    return len(text) <= _MOST_SENDER_CHARS and _SENDER.fullmatch(text) is not None


def is_from(address: str, senders: Sequence[str]) -> bool:
    """Say whether an address is one of the senders, or at a domain that is one."""
    found = address.lower()
    domain = found.rpartition("@")[2]
    return any(
        found == sender
        or ("@" not in sender and (domain == sender or domain.endswith(f".{sender}")))
        for sender in senders
    )
