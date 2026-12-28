"""A stand-in for Google's Gmail API: made-up mailboxes over a made-up network.

It answers the four calls the mailbox adapter makes, from Google's pages on
them, read on 2026-12-27: the history after a place, or 404 when it forgot that
place, a search, one message's From line, and the newest place.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx

from lamplighter.ports import is_from

URL = "https://gmail.googleapis.com/gmail/v1/users/me/"


@dataclass
class Letter:
    """A made-up message, with the place in the history it was added at."""

    id: str
    sender: str
    at: datetime
    place: int
    labels: tuple[str, ...]


@dataclass
class MadeUpGmail:
    """One account's mailbox. `answer` serves an `httpx.MockTransport`.

    `forgets` makes Gmail forget every place before it, `page` is how many
    records a page of the history or of a search holds, and `header` is how a
    message spells the name of its From line. `refuse` answers a request in
    place of the mailbox when it gives a response.
    """

    place: int = 1000
    letters: list[Letter] = field(default_factory=list[Letter])
    forgets: int = 0
    page: int = 500
    header: str = "From"
    refuse: Callable[[httpx.Request], httpx.Response | None] = lambda _: None
    asked: list[httpx.Request] = field(default_factory=list[httpx.Request])

    def comes(
        self,
        message: str,
        sender: str,
        at: datetime,
        labels: tuple[str, ...] = ("INBOX", "UNREAD"),
    ) -> None:
        """Put a message in the mailbox."""
        self.place += 7
        self.letters.append(Letter(message, sender, at, self.place, labels))

    def answer(self, request: httpx.Request) -> httpx.Response:
        """Answer as Gmail does."""
        self.asked.append(request)
        refused = self.refuse(request)
        if refused is not None:
            return refused
        path = str(request.url.copy_with(query=None)).removeprefix(URL)
        if path == "profile":
            return httpx.Response(200, json={"historyId": str(self.place)})
        if path == "history":
            return self._history(request.url.params)
        if path == "messages":
            return self._search(request.url.params)
        return self._message(path.removeprefix("messages/"))

    def _history(self, asked: httpx.QueryParams) -> httpx.Response:
        start = int(asked["startHistoryId"])
        if start < self.forgets:
            return httpx.Response(404, json={"error": {"code": 404}})
        after = [each for each in self.letters if each.place > start]
        first = int(asked.get("pageToken", "0"))
        shown = after[first : first + self.page]
        body: dict[str, object] = {"historyId": str(self.place)}
        if shown:
            body["history"] = [
                {
                    "id": str(each.place),
                    "messagesAdded": [
                        {"message": {"id": each.id, "labelIds": list(each.labels)}}
                    ],
                }
                for each in shown
            ]
        if first + self.page < len(after):
            body["nextPageToken"] = str(first + self.page)
        return httpx.Response(200, json=body)

    def _search(self, asked: httpx.QueryParams) -> httpx.Response:
        words = asked["q"]
        after = re.search(r"after:(\d+)", words)
        assert after is not None
        since = datetime.fromtimestamp(int(after[1]), UTC)
        senders = re.findall(r"from:([^ }]+)", words)
        found = [
            {"id": each.id}
            for each in reversed(self.letters)
            if each.at >= since
            and not {"SENT", "DRAFT", "CHAT", "SPAM", "TRASH"} & set(each.labels)
            # A search by sender finds a name that only looks like one too.
            and (
                not senders
                or is_from(each.sender, senders)
                or any(sender in each.sender for sender in senders)
            )
        ]
        first = int(asked.get("pageToken", "0"))
        shown = found[first : first + self.page]
        body: dict[str, object] = {"messages": shown} if shown else {}
        if first + self.page < len(found):
            body["nextPageToken"] = str(first + self.page)
        return httpx.Response(200, json=body)

    def _message(self, message: str) -> httpx.Response:
        for each in self.letters:
            if each.id == message:
                line = {"name": self.header, "value": each.sender}
                return httpx.Response(200, json={"payload": {"headers": [line]}})
        return httpx.Response(404, json={"error": {"code": 404}})
