"""Reads the documents this app put in your Google Drive, over Google's Drive API.

The sign-in may only see files that this app made there, and what a document is
now is asked for each time.
"""

import re
from typing import Any

import httpx

from lamplighter.adapters.google_asking import (
    GoogleAsking,
    Renewals,
    Tokens,
    why_refused,
)
from lamplighter.adapters.wire_json import Unreadable, as_object, text_in
from lamplighter.ports import Failure, FailureKind, SentDocument

_SOURCE = "GoogleDrive"
_URL = "https://www.googleapis.com/drive/v3/files/"
# Google makes the Word file while the answer waits.
_SECONDS = 30.0
_OK, _GONE = 200, 404
_WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_FIELDS = "modifiedTime,trashed"
_ID = re.compile(r"[A-Za-z0-9_-]{1,200}")

_NOT_THERE = "The document isn't in your Google Drive any more."
_UNREAD = "Google's answer could not be read. Try again later."


class GoogleDrive:
    """The documents in your Google Drive. Satisfies SentDocuments.

    `token(account)` gives an account's sign-in, asked for at each look, and
    `renew(account, refused)` a newer one after Google refused it. No proxy
    from the environment and no redirect ever sees either.
    """

    def __init__(
        self,
        token: Tokens,
        renew: Renewals,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Sign in with what `token` gives; a test gives its own `transport`."""
        self._token = token
        self._renew = renew
        self._transport = transport

    async def read(self, account: str, document: str) -> SentDocument | Failure:
        """Give the document with this id, in this account."""
        if not _ID.fullmatch(document):
            return _failed("invalid_input", _NOT_THERE)
        token = await self._token(account)
        if isinstance(token, Failure):
            return token
        async with httpx.AsyncClient(
            base_url=_URL,
            trust_env=False,
            follow_redirects=False,
            timeout=_SECONDS,
            transport=self._transport,
        ) as http:
            asking = GoogleAsking(http, account, token, self._renew, "Google Drive")
            try:
                return await _read(asking, document)
            except (Unreadable, ValueError):
                return _failed("unavailable", _UNREAD)


async def _read(asking: GoogleAsking, document: str) -> SentDocument | Failure:
    about = await _asked(asking, document, {"fields": _FIELDS})
    if isinstance(about, Failure):
        return about
    said = as_object(about.json())
    if said.get("trashed") is True:
        return _failed("invalid_input", _NOT_THERE)
    file = await _asked(asking, f"{document}/export", {"mimeType": _WORD})
    if isinstance(file, Failure):
        return file
    return SentDocument(file.content, text_in(said, "modifiedTime"))


async def _asked(
    asking: GoogleAsking, path: str, asked: dict[str, Any]
) -> httpx.Response | Failure:
    answer = await asking.get(path, asked)
    if isinstance(answer, Failure) or answer.status_code == _OK:
        return answer
    if answer.status_code == _GONE:
        return _failed("invalid_input", _NOT_THERE)
    match why_refused(answer):
        case "too_often":
            return _failed("throttled", "Google asked for a slower pace. Wait a bit.")
        case "api_off":
            return _failed(
                "denied",
                "The Google Drive API is off in your Google project. Turn it on at"
                " console.cloud.google.com/apis/library/drive.googleapis.com.",
            )
        case "signed_out":
            return _failed("needs_user", "Google Drive needs you to sign in again.")
        case "denied":
            return _failed("denied", "Google doesn't let this document be read.")
        case "other":
            return _failed("unavailable", "Google Drive could not give the document.")


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)
