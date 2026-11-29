"""Finds your Telegram account by a code you send the bot, for `telegram pair`.

Only a message in a private chat whose text is the code names an account.
Every other update is confirmed and ignored, and the one with the code is
confirmed only by `finish`, after the pairing is saved. Five private
messages that are not the code end the search, so the code cannot be
guessed in its window.
"""

from dataclasses import dataclass
from typing import Any

import httpx

from lamplighter.adapters.telegram.api import BotApi, BotInfo, check_bot, update_list
from lamplighter.adapters.wire_json import Unreadable, as_object, text_in, whole_in
from lamplighter.ports import Clock, Failure, JsonValue, Secret

PAIRED_LINE = "Paired. This bot now answers only you."
# How long the code is waited for.
PAIR_WAIT_S = 600.0
MOST_WRONG = 5
# The longest one poll waits, as the channel's does.
_POLL_S = 50
_RETRY_S = 2.0


@dataclass(frozen=True, slots=True)
class Account:
    """The account that sent the code, and the update that carried it."""

    user_id: int
    first_name: str
    user_name: str | None
    chat_id: int
    update_id: int


@dataclass(frozen=True, slots=True)
class NoCode:
    """The search ended with no code: in time, or after too many wrong ones."""

    too_many_wrong: bool


class PairingBot:
    """The bot's side of a pairing, through a client that ignores proxy settings."""

    def __init__(
        self,
        token: Secret,
        clock: Clock,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Talk to the bot of `token`."""
        self._http = httpx.AsyncClient(trust_env=False, transport=transport)
        self._api = BotApi(token, self._http)
        self._clock = clock
        self._offset: int | None = None

    async def check(self) -> BotInfo | Failure:
        """Check the token, and make sure no webhook takes the bot's messages."""
        return await check_bot(self._api)

    async def skip_waiting(self) -> None | Failure:
        """Confirm every update already waiting, so none counts as a wrong code."""
        found = await self._updates(0)
        if isinstance(found, Failure):
            return found
        if found:
            self._offset = _update_id(found[-1]) + 1
        return None

    async def wait_for_code(self, code: str) -> Account | NoCode | Failure:
        """Give the account whose private message is the code, or why none came."""
        until = self._clock.monotonic() + PAIR_WAIT_S
        wrong = 0
        while (left := until - self._clock.monotonic()) > 0:
            found = await self._updates(min(_POLL_S, max(1, int(left))))
            if isinstance(found, Failure):
                if found.kind not in ("unavailable", "throttled"):
                    return found
                await self._clock.sleep(_wait_s(found))
                continue
            for update in found:
                account = _account(update, code)
                if account is not None:
                    return account
                if _is_private_message(update):
                    wrong += 1
                self._offset = _update_id(update) + 1
                if wrong >= MOST_WRONG:
                    return NoCode(too_many_wrong=True)
        return NoCode(too_many_wrong=False)

    async def finish(self, account: Account) -> None | Failure:
        """Confirm the update with the code, then say so in that chat."""
        self._offset = account.update_id + 1
        confirmed = await self._updates(0)
        if isinstance(confirmed, Failure):
            return confirmed
        body: dict[str, JsonValue] = {"chat_id": account.chat_id, "text": PAIRED_LINE}
        sent = await self._api.call("sendMessage", body, 20, "unknown")
        return sent if isinstance(sent, Failure) else None

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._http.aclose()

    async def _updates(self, wait_s: int) -> list[Any] | Failure:
        body: dict[str, JsonValue] = {
            "timeout": wait_s,
            # As the channel asks, since Telegram keeps the last list given.
            "allowed_updates": ["message", "callback_query"],
        }
        if self._offset is not None:
            body["offset"] = self._offset
        found = await self._api.call("getUpdates", body, wait_s + 10, "none")
        return found if isinstance(found, Failure) else update_list(found)


def _account(update: Any, code: str) -> Account | None:
    # A private message whose text, with spaces taken off, is the code.
    try:
        message = as_object(as_object(update).get("message"))
        chat = as_object(message.get("chat"))
        sender = as_object(message.get("from"))
        text = message.get("text")
        if chat.get("type") != "private" or not isinstance(text, str):
            return None
        if text.strip() != code:
            return None
        user_name = sender.get("username")
        return Account(
            user_id=whole_in(sender, "id"),
            first_name=text_in(sender, "first_name"),
            user_name=user_name if isinstance(user_name, str) else None,
            chat_id=whole_in(chat, "id"),
            update_id=_update_id(update),
        )
    except Unreadable:
        return None


def _is_private_message(update: Any) -> bool:
    try:
        message = as_object(as_object(update).get("message"))
        return as_object(message.get("chat")).get("type") == "private"
    except Unreadable:
        return False


def _update_id(update: Any) -> int:
    return whole_in(as_object(update), "update_id")


def _wait_s(failure: Failure) -> float:
    # As long as Telegram asked, or a short wait when the call did not get
    # through.
    if failure.retry_after_ms is None:
        return _RETRY_S
    return failure.retry_after_ms / 1000
