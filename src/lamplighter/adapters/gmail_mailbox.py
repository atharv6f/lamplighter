"""Asks Gmail which messages came in, over Google's own Gmail API.

Gmail keeps a numbered history of each mailbox, so a look asks only for what
was added since the last one. That history lasts about a week: a place older
than it is answered 404, and then the messages are found by their time.
"""

import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import httpx

from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    list_or_empty,
    object_or_empty,
    text_in,
)
from lamplighter.ports import (
    MOST_NEW_MAIL,
    Clock,
    Failure,
    FailureKind,
    MailMark,
    NewMail,
    Secret,
    is_from,
    is_message_id,
    utc_text,
)

_SOURCE = "GmailMailbox"
_URL = "https://gmail.googleapis.com/gmail/v1/users/me/"
_SECONDS = 10.0
_OK, _BAD, _SIGNED_OUT, _DENIED, _GONE, _SLOWER = 200, 400, 401, 403, 404, 429
_A_PAGE = 500
_MOST_PAGES = 5
# Each message whose sender is looked at is a request of its own, so one look
# reads this many at most and the next look goes on from there.
_MOST_SENDERS_READ = 150
# A From line is another's text of any shape, so it is only searched, never
# parsed: the parser of Python's own library fails on one with many brackets.
# Neither pattern can go back over a long line again and again.
_IN_BRACKETS = re.compile(r"<([^<>@\s]+@[^<>@\s]+)>")
_BETWEEN_WORDS = re.compile(r"[\s<>(),;:\"]+")
# A message can show in Gmail a little after the time it is stamped with.
_LATE = timedelta(minutes=10)
# What you sent or wrote yourself, and what Gmail put aside.
_NOT_NEW = frozenset({"SENT", "DRAFT", "SPAM", "TRASH", "CHAT"})
_TOO_OFTEN = frozenset(
    {"rateLimitExceeded", "userRateLimitExceeded", "dailyLimitExceeded"}
)
_API_OFF = frozenset({"accessNotConfigured", "SERVICE_DISABLED"})
_NOT_GRANTED = frozenset({"insufficientPermissions"})

type Tokens = Callable[[str], Awaitable[Secret | Failure]]
type Renewals = Callable[[str, Secret], Awaitable[Secret | Failure]]


class GmailMailbox:
    """The mailboxes of your Gmail accounts. Satisfies Mailbox.

    `token(account)` gives an account's sign-in, asked for at each look, and
    `renew(account, refused)` a newer one after Google refused it. No proxy
    from the environment and no redirect ever sees either.
    """

    def __init__(
        self,
        token: Tokens,
        renew: Renewals,
        clock: Clock,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Sign in with what `token` gives; a test gives its own `transport`."""
        self._token = token
        self._renew = renew
        self._clock = clock
        self._transport = transport

    async def since(
        self, account: str, mark: MailMark, senders: Sequence[str]
    ) -> NewMail | Failure:
        """Give what came into the account after the mark."""
        token = await self._token(account)
        if isinstance(token, Failure):
            return token
        # Read before Gmail is asked, so mail that comes during the look is
        # after the mark it gives.
        now = utc_text(self._clock.now())
        async with httpx.AsyncClient(
            base_url=_URL,
            trust_env=False,
            follow_redirects=False,
            timeout=_SECONDS,
            transport=self._transport,
        ) as http:
            asking = _Asking(http, account, token, self._renew)
            try:
                if mark.place is not None:
                    found = await _by_history(asking, mark, mark.place, senders, now)
                    if found is not None:
                        return found
                return await _by_time(asking, mark, senders, now)
            except (Unreadable, ValueError):
                return _failed("unavailable", "Gmail's answer did not read.")


@dataclass
class _Asking:
    # One look's requests, signed in to one account.
    http: httpx.AsyncClient
    account: str
    token: Secret
    renew: Renewals
    renewed: bool = False

    async def get(self, path: str, asked: dict[str, Any]) -> httpx.Response | Failure:
        answer = await self._sent(path, asked)
        if isinstance(answer, Failure) or answer.status_code != _SIGNED_OUT:
            return answer
        if self.renewed:
            return answer
        newer = await self.renew(self.account, self.token)
        if isinstance(newer, Failure):
            return newer
        self.token, self.renewed = newer, True
        return await self._sent(path, asked)

    async def _sent(self, path: str, asked: dict[str, Any]) -> httpx.Response | Failure:
        signed = {"Authorization": f"Bearer {self.token.reveal()}"}
        try:
            return await self.http.get(path, params=asked, headers=signed)
        except httpx.HTTPError:
            # Its own words may name the request, so they are not passed on.
            return _failed("unavailable", "Gmail could not be reached.")

    async def read(self, path: str, asked: dict[str, Any]) -> dict[str, Any] | Failure:
        answer = await self.get(path, asked)
        if isinstance(answer, Failure):
            return answer
        if answer.status_code != _OK:
            return _refused(answer)
        return as_object(answer.json())


@dataclass
class _Look:
    # What a look has found so far. `place` is the last record of the history
    # it has gone through, and `cut` says that it stopped there.
    asking: _Asking
    senders: Sequence[str]
    place: str
    ids: list[str] = field(default_factory=list[str])
    senders_read: int = 0
    cut: bool = False

    async def take(self, record: dict[str, Any]) -> Failure | None:
        """Go through one record of the history, or stop short of it."""
        came = [each for each in _added_in(record) if each not in self.ids]
        reads = len(came) if self.senders else 0
        full = len(self.ids) + len(came) > MOST_NEW_MAIL
        tired = self.senders_read + reads > _MOST_SENDERS_READ
        # One record alone is never too much, or a look would not move on.
        if (full and self.ids) or (tired and self.senders_read):
            self.cut = True
            return None
        self.senders_read += reads
        wanted = await _wanted(self.asking, came, self.senders)
        if isinstance(wanted, Failure):
            return wanted
        self.ids.extend(wanted)
        self.place = _place_in(record, "id")
        return None


async def _by_history(
    asking: _Asking, mark: MailMark, place: str, senders: Sequence[str], now: str
) -> NewMail | Failure | None:
    """Give the messages added since `place`, or None when Gmail forgot it."""
    look = _Look(asking, senders, place)
    page: str | None = None
    for _ in range(_MOST_PAGES):
        answer = await asking.get("history", _history_asked(place, page))
        if isinstance(answer, Failure):
            return _progress(look, mark, place) or answer
        if answer.status_code in (_GONE, _BAD) and page is None:
            return None
        if answer.status_code != _OK:
            return _progress(look, mark, place) or _refused(answer)
        said = as_object(answer.json())
        for record in list_or_empty(said.get("history")):
            failed = await look.take(as_object(record))
            if failed is not None:
                return _progress(look, mark, place) or failed
            if look.cut:
                return _so_far(look, mark)
        page = said.get("nextPageToken")
        if page is None:
            upto = MailMark(now, _place_in(said, "historyId"))
            return _new_mail(look.ids, 0, upto)
    return _so_far(look, mark)


def _history_asked(place: str, page: str | None) -> dict[str, Any]:
    # Only the ids and labels are asked for, so no word of a mail is sent.
    asked = {
        "startHistoryId": place,
        "historyTypes": "messageAdded",
        "maxResults": _A_PAGE,
        "fields": "history(id,messagesAdded(message(id,labelIds))),nextPageToken,"
        "historyId",
    }
    return asked if page is None else {**asked, "pageToken": page}


def _progress(look: _Look, mark: MailMark, place: str) -> NewMail | None:
    # What was found before a failure is kept, and the next look goes on.
    return None if look.place == place else _so_far(look, mark)


def _so_far(look: _Look, mark: MailMark) -> NewMail:
    # The mark keeps its time: mail that came after it was not looked at yet.
    return _new_mail(look.ids, 0, MailMark(mark.at, look.place))


async def _by_time(
    asking: _Asking, mark: MailMark, senders: Sequence[str], now: str
) -> NewMail | Failure:
    """Give the messages that came after the mark's time, the newest by name."""
    # The place comes first, so mail that comes meanwhile is in the history
    # after it.
    profile = await asking.read("profile", {"fields": "historyId"})
    if isinstance(profile, Failure):
        return profile
    upto = MailMark(now, _place_in(profile, "historyId"))
    after = datetime.fromisoformat(mark.at)
    if mark.place is not None:
        after -= _LATE
    newest_first = await _listed(asking, _search(after, senders))
    if isinstance(newest_first, Failure):
        return newest_first
    wanted = await _wanted(asking, newest_first[:_MOST_SENDERS_READ], senders)
    if isinstance(wanted, Failure):
        return wanted
    # The search found the rest by their sender too, and no later look comes
    # back to them. One too many is better than a mail that nobody is told of.
    wanted += newest_first[_MOST_SENDERS_READ:]
    named = wanted[:MOST_NEW_MAIL]
    return _new_mail(named[::-1], len(wanted) - len(named), upto)


async def _listed(asking: _Asking, search: str) -> list[str] | Failure:
    """Give the ids a search finds, the newest first."""
    asked = {
        "q": search,
        "maxResults": _A_PAGE,
        "fields": "messages(id),nextPageToken",
    }
    found: list[str] = []
    for _ in range(_MOST_PAGES):
        listed = await asking.read("messages", asked)
        if isinstance(listed, Failure):
            return listed
        messages = list_or_empty(listed.get("messages"))
        found.extend(_id_in(as_object(each)) for each in messages)
        page = listed.get("nextPageToken")
        if page is None:
            break
        asked = {**asked, "pageToken": page}
    return found


def _search(after: datetime, senders: Sequence[str]) -> str:
    words = [f"after:{int(after.timestamp())}", "-in:sent", "-in:drafts", "-in:chats"]
    if senders:
        words.append("{" + " ".join(f"from:{each}" for each in senders) + "}")
    return " ".join(words)


async def _wanted(
    asking: _Asking, ids: Sequence[str], senders: Sequence[str]
) -> list[str] | Failure:
    # A search by sender also finds a name that only looks like one, so each
    # message's own From line decides.
    if not senders:
        return list(ids)
    wanted: list[str] = []
    for each in ids:
        found = await _sender(asking, each)
        if isinstance(found, Failure):
            return found
        if found is not None and is_from(found, senders):
            wanted.append(each)
    return wanted


async def _sender(asking: _Asking, message: str) -> str | None | Failure:
    answer = await asking.get(
        f"messages/{message}",
        {
            "format": "metadata",
            "metadataHeaders": "From",
            "fields": "payload(headers)",
        },
    )
    if isinstance(answer, Failure):
        return answer
    if answer.status_code == _GONE:
        # It was deleted since, so there is nothing to start a run for.
        return None
    if answer.status_code != _OK:
        return _refused(answer)
    payload = object_or_empty(as_object(answer.json()).get("payload"))
    headers = map(as_object, list_or_empty(payload.get("headers")))
    # Gmail gives a header's name as the message spelled it.
    lines = [h for h in headers if text_in(h, "name").lower() == "from"]
    return _address_in(text_in(lines[0], "value")) if lines else None


def _address_in(line: str) -> str | None:
    # The address stands last, in brackets, after a name that can hold anything,
    # another address too. With no brackets the line is the address.
    bracketed = _IN_BRACKETS.findall(line)
    if bracketed:
        return bracketed[-1]
    words = _BETWEEN_WORDS.split(line)
    return next((word for word in words if "@" in word), None)


def _added_in(record: dict[str, Any]) -> list[str]:
    # The new messages of one record, each once.
    found: list[str] = []
    for added in list_or_empty(record.get("messagesAdded")):
        message = as_object(as_object(added).get("message"))
        # One with no labels was archived by a filter of yours: it still came.
        labels = {str(each) for each in list_or_empty(message.get("labelIds"))}
        if not labels & _NOT_NEW:
            found.append(_id_in(message))
    return list(dict.fromkeys(found))


def _id_in(message: dict[str, Any]) -> str:
    # It goes into an address and into the line a run is given.
    found = text_in(message, "id")
    if not is_message_id(found):
        raise Unreadable("a message's id is not one")
    return found


def _place_in(holder: dict[str, Any], key: str) -> str:
    found = text_in(holder, key)
    if not (found.isascii() and found.isdigit() and len(found) <= 20):
        raise Unreadable("a place in the history is not a number")
    return found


def _new_mail(ids: Sequence[str], more: int, upto: MailMark) -> NewMail:
    # One record of the history can hold more than an answer names.
    named = tuple(ids[-MOST_NEW_MAIL:])
    return NewMail(named, more + len(ids) - len(named), upto)


def _refused(answer: httpx.Response) -> Failure:
    reasons = _reasons(answer)
    if answer.status_code == _SLOWER or reasons & _TOO_OFTEN:
        return _failed("throttled", "Gmail asked for a slower pace.")
    if answer.status_code == _DENIED and reasons & _API_OFF:
        return _failed(
            "denied",
            "The Gmail API is off in your Google project. Turn it on at"
            " console.cloud.google.com/apis/library/gmail.googleapis.com.",
        )
    if answer.status_code == _SIGNED_OUT or reasons & _NOT_GRANTED:
        return _failed("needs_user", "Google turned down the sign-in.")
    if answer.status_code == _DENIED:
        return _failed("denied", "Google doesn't let this account's mail be asked for.")
    return _failed("unavailable", f"Gmail answered {answer.status_code}.")


def _reasons(answer: httpx.Response) -> set[str]:
    # Why Google refused, in its own short words, which are only compared.
    try:
        error = as_object(as_object(answer.json()).get("error"))
        errors = (*list_or_empty(error.get("errors")),)
        details = (*list_or_empty(error.get("details")),)
        return {str(as_object(each).get("reason")) for each in (*errors, *details)}
    except (Unreadable, ValueError):
        return set()


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)
