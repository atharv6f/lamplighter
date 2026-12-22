"""One call to the Telegram Bot API, and the Failure for each way it can go wrong.

The token is revealed only to build a call's URL, and the URL is never
logged or kept. No text of an `httpx` exception is used anywhere: each
failure's message is this adapter's own.
"""

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Any, cast

import httpx

from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    parse_object,
    text_in,
    whole_in,
)
from lamplighter.ports import Failure, FailureEffect, FailureKind, JsonValue, Secret

SOURCE = "Channel/telegram"
_HOST = "api.telegram.org"
_BASE = f"https://{_HOST}/bot"
# The form of a bot's token. One of any other form would change the URL it
# is put in.
_TOKEN_FORM = re.compile(r"[0-9]+:[A-Za-z0-9_-]{30,}")
# A file's path as Telegram gives it, such as `photos/file_7.jpg`. It is put
# in a URL after the token, so nothing that leads elsewhere is taken.
_FILE_PATH = re.compile(r"[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*(\.[A-Za-z0-9]+)?")
# The largest file Telegram gives a bot.
MOST_FILE_BYTES = 20_000_000
# The longest one download takes. Nothing else you send is read meanwhile.
DOWNLOAD_S = 20.0
_NOT_AS_IT_SHOULD = "Telegram did not answer as it should."
# The longest part of Telegram's own words about a refusal that is kept.
_MOST_DESCRIPTION = 200
_MESSAGES: dict[int, tuple[FailureKind, str]] = {
    400: ("invalid_input", "Telegram refused the request as wrong."),
    401: ("fatal", "The Telegram token was refused."),
    # A token that is not of the right form is not found.
    404: ("fatal", "The Telegram token was refused."),
    403: ("denied", "Telegram refused to deliver: the bot may be blocked."),
    409: ("conflict", "Another program is reading this bot's messages."),
    429: ("throttled", "Telegram asked for a slower pace."),
}


class _NoBotUrls(logging.Filter):
    # httpx logs each request's URL at INFO, and a Bot API URL holds the
    # token. A filter on httpx's own logger sees every record it makes.
    def filter(self, record: logging.LogRecord) -> bool:
        return _HOST not in record.getMessage()


_HIDE_BOT_URLS = _NoBotUrls()


@dataclass(frozen=True, slots=True)
class BotInfo:
    """Who the bot is, as Telegram names it."""

    user_name: str


@dataclass(frozen=True, slots=True)
class Upload:
    """A file sent with a call, as `multipart/form-data`."""

    field: str
    name: str
    data: bytes


def has_token_form(token: Secret) -> bool:
    """Say whether the token is in a bot token's form, without showing it."""
    return _TOKEN_FORM.fullmatch(token.reveal()) is not None


class BotApi:
    """Makes calls to one bot through one HTTP client that ignores the proxy settings.

    Each call takes the effect its failure has when the request may have
    reached Telegram, so a send that was cut off says it may have gone.
    """

    def __init__(self, token: Secret, http: httpx.AsyncClient) -> None:
        self._token = token
        self._http = http
        logging.getLogger("httpx").addFilter(_HIDE_BOT_URLS)

    async def call(
        self,
        method: str,
        body: dict[str, JsonValue],
        timeout_s: float,
        if_cut_off: FailureEffect,
        upload: Upload | None = None,
    ) -> Any | Failure:
        """Make one call and give its `result`, or the Failure it ends in."""
        token = self._token.reveal()
        if _TOKEN_FORM.fullmatch(token) is None:
            return _failure("fatal", "none", "The Telegram token was refused.")
        url = f"{_BASE}{token}/{method}"
        timeout = httpx.Timeout(timeout_s, connect=min(10.0, timeout_s))
        try:
            if upload is None:
                response = await self._http.post(url, json=body, timeout=timeout)
            else:
                files = {upload.field: (upload.name, upload.data, "text/plain")}
                form = {key: str(value) for key, value in body.items()}
                response = await self._http.post(
                    url, data=form, files=files, timeout=timeout
                )
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            return _failure("unavailable", "none", "Telegram could not be reached.")
        except httpx.TransportError:
            return _failure(
                "unavailable", if_cut_off, "The connection to Telegram was lost."
            )
        except httpx.DecodingError:
            # An answer came, so the call reached Telegram, but its body was
            # not in the encoding it named.
            return _failure("unavailable", if_cut_off, _NOT_AS_IT_SHOULD)
        return _answer(response, if_cut_off)

    async def download(self, file_id: str) -> bytes | Failure:
        """Give the bytes of a file sent to the bot, of up to 20 MB."""
        found = await self.call("getFile", {"file_id": file_id}, 10, "none")
        if isinstance(found, Failure):
            return found
        try:
            path = text_in(as_object(found), "file_path")
        except Unreadable:
            path = ""
        if _FILE_PATH.fullmatch(path) is None:
            return _failure("unavailable", "none", _NOT_AS_IT_SHOULD)
        url = f"https://{_HOST}/file/bot{self._token.reveal()}/{path}"
        timeout = httpx.Timeout(DOWNLOAD_S, connect=10.0)
        try:
            async with (
                asyncio.timeout(DOWNLOAD_S),
                self._http.stream("GET", url, timeout=timeout) as response,
            ):
                return await _file_of(response)
        except (httpx.HTTPError, TimeoutError):
            return _failure("unavailable", "none", "The file did not download.")


async def _file_of(response: httpx.Response) -> bytes | Failure:
    if response.status_code != 200:
        # As when the link of an older answer has run out.
        return _failure("unavailable", "none", "Telegram did not give the file.")
    data = bytearray()
    async for piece in response.aiter_bytes():
        data.extend(piece)
        if len(data) > MOST_FILE_BYTES:
            return _failure("too_large", "none", "The file is over 20 MB.")
    return bytes(data)


async def check_bot(api: BotApi) -> BotInfo | Failure:
    """Check the token, and make sure no webhook takes the bot's messages."""
    found = await api.call("getMe", {}, 10, "none")
    if isinstance(found, Failure):
        return found
    try:
        info = BotInfo(user_name=text_in(as_object(found), "username"))
    except Unreadable:
        return _failure("unavailable", "none", _NOT_AS_IT_SHOULD)
    hook = await api.call("deleteWebhook", {"drop_pending_updates": False}, 10, "none")
    return hook if isinstance(hook, Failure) else info


def update_list(found: Any) -> list[Any] | Failure:
    """Give the result of `getUpdates` as its list, when every update has an id.

    An update with no id could never be moved past, so an answer with one
    is read as one Telegram should not have given.
    """
    if not isinstance(found, list):
        return _failure("unavailable", "none", _NOT_AS_IT_SHOULD)
    updates = cast(list[Any], found)
    if not all(_has_id(update) for update in updates):
        return _failure("unavailable", "none", _NOT_AS_IT_SHOULD)
    return updates


def _has_id(update: object) -> bool:
    try:
        whole_in(as_object(update), "update_id")
    except Unreadable:
        return False
    return True


def _answer(response: httpx.Response, if_cut_off: FailureEffect) -> Any | Failure:
    try:
        answer = parse_object(response.text)
    except Unreadable:
        answer = None
    if response.status_code >= 500 or answer is None:
        return _failure("unavailable", if_cut_off, _NOT_AS_IT_SHOULD)
    if response.status_code == 200 and answer.get("ok") is True:
        return answer.get("result")
    return _refusal(response, answer)


def _refusal(response: httpx.Response, answer: dict[str, Any]) -> Failure:
    code = answer.get("error_code")
    status = code if type(code) is int else response.status_code
    kind, message = _MESSAGES.get(
        status, ("invalid_input", "Telegram refused the request as wrong.")
    )
    detail: dict[str, JsonValue] = {"status": status}
    description = answer.get("description")
    if isinstance(description, str):
        detail["description"] = description[:_MOST_DESCRIPTION]
    wait_ms = _retry_after_ms(response, answer) if kind == "throttled" else None
    return Failure(
        kind=kind,
        effect="none",
        message=message,
        source=SOURCE,
        retry_after_ms=wait_ms,
        detail=detail,
    )


def _retry_after_ms(response: httpx.Response, answer: dict[str, Any]) -> int:
    # Telegram puts the wait in the answer. The header is the fallback, and
    # a second is the wait when neither says.
    parameters: object = answer.get("parameters")
    if isinstance(parameters, dict):
        seconds = cast(dict[str, object], parameters).get("retry_after")
        if type(seconds) is int:
            return max(1, seconds) * 1000
    header = response.headers.get("retry-after", "")
    if header.isascii() and header.isdigit():
        return max(1, int(header)) * 1000
    return 1000


def _failure(kind: FailureKind, effect: FailureEffect, message: str) -> Failure:
    return Failure(kind=kind, effect=effect, message=message, source=SOURCE)
