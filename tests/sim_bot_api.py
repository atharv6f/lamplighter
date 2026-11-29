"""A made-up Telegram Bot API that outlives each process of a simulated service.

Its state is plain and kept across processes: the updates you sent, and
which of them Telegram counts as confirmed. Each process
talks to it through a transport of its own, on that process's clock, so a
dead process's transport answers nothing more.

Telegram's rules that the service relies on are kept. An update is given
again by every poll until a later poll's offset passes it. A long poll
waits on the clock until an update is there or its timeout passes, and
answers as soon as one is. A message's `date` is the time it was sent, in
whole seconds. An update sent `twice` is given once more after it was
confirmed, and at least `AGAIN_S` after it was sent. Telegram's own rules
give a confirmed update no second time, so this is a fault, a delivery
twice, after which only the service's own record keeps it from being
taken twice.
"""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from math import inf
from typing import Any

import httpx

from lamplighter.ports import Clock
from tests.fake_bot_api import BOT_NAME, OWNER_ID, TOKEN

# How long after an update sent twice its copy may come, once it is confirmed.
AGAIN_S = 30.0


@dataclass(frozen=True, slots=True)
class Update:
    """One message you sent, the time from which a poll may give it, and if twice."""

    update_id: int
    body: dict[str, Any]
    available_at: datetime
    twice: bool = False


@dataclass
class SimBotApi:
    """What Telegram holds of one made-up bot and its owner's private chat.

    `on_sent` is called with the body and the id of each message the bot
    sends, as Telegram takes it, so the world can keep it as shown and
    answer a question it shows. A file sent after a message is not a
    message, and `files` counts them. `given_again` holds the update sent
    twice once its second giving is done. `allowed` is the kinds of update
    the last poll that named them asked for, which alone polls give, as
    Telegram keeps them from one poll to the next. A press of a button is an update
    as a message is, and Telegram's answers to the service's calls that
    follow a press, which change nothing here, are each a plain yes.
    """

    updates: list[Update] = field(default_factory=list[Update])
    confirmed_below: int = 0
    on_sent: Callable[[dict[str, Any], int], None] = lambda body, message_id: None
    files: int = 0
    given_again: set[int] = field(default_factory=set[int])
    allowed: tuple[str, ...] | None = None
    _waiting: list[asyncio.Future[None]] = field(
        default_factory=list[asyncio.Future[None]]
    )
    _next_update: int = 801
    _next_message: int = 61
    _next_press: int = 1

    def message(self, text: str, at: datetime, twice: bool = False) -> Update:
        """Queue a message from you in your private chat, sent at `at`."""
        chat = {"id": OWNER_ID, "type": "private"}
        return self._queue(
            {
                "message": {
                    "message_id": self._message_id(),
                    "from": _you(),
                    "chat": chat,
                    "date": int(at.timestamp()),
                    "text": text,
                }
            },
            at,
            twice,
        )

    def press(self, data: str, on_message: int, at: datetime) -> Update:
        """Queue your press, at `at`, of a button whose data is `data` on a message."""
        press_id = f"press-{self._next_press}"
        self._next_press += 1
        on = {
            "message_id": on_message,
            "chat": {"id": OWNER_ID, "type": "private"},
            "date": int(at.timestamp()),
        }
        press = {
            "id": press_id,
            "from": _you(),
            "message": on,
            "chat_instance": "made-up-instance",
            "data": data,
        }
        return self._queue({"callback_query": press}, at, twice=False)

    def _unconfirmed(self) -> list[Update]:
        return [u for u in self.updates if u.update_id >= self.confirmed_below]

    def transport(self, clock: Clock, alive: Callable[[], bool]) -> httpx.MockTransport:
        """Give one process's way to the API: on its clock, and silent once it dies."""

        async def handle(request: httpx.Request) -> httpx.Response:
            if not alive():
                # A dead process sends nothing: its call never leaves.
                await asyncio.get_running_loop().create_future()
            method = request.url.path.rpartition("/")[2]
            if request.url.path != f"/bot{TOKEN}/{method}":
                return _refused(404, "Not Found")
            content = await request.aread()
            # A file comes as a form, whose fields are not needed here.
            is_json = request.headers.get("content-type") == "application/json"
            body: dict[str, Any] = json.loads(content) if is_json else {}
            if method == "getUpdates":
                return _result(await self._poll(body, clock))
            return _result(self._answer(method, body))

        return httpx.MockTransport(handle)

    async def _poll(self, body: dict[str, Any], clock: Clock) -> list[dict[str, Any]]:
        offset = body.get("offset")
        if isinstance(offset, int):
            self.confirmed_below = max(self.confirmed_below, offset)
        if "allowed_updates" in body:
            self.allowed = tuple(body["allowed_updates"])
        until = clock.monotonic() + float(body.get("timeout", 0))
        while True:
            ready = self._ready(clock.now())
            left = until - clock.monotonic()
            if ready or left <= 0:
                given = ready[: int(body.get("limit", 100))]
                self.given_again |= {
                    u.update_id for u in given if u.update_id < self.confirmed_below
                }
                return [{"update_id": u.update_id, **u.body} for u in given]
            await self._until_queued(clock, min(left, self._to_next(clock.now())))

    def _ready(self, now: datetime) -> list[Update]:
        again = [u for u in self._to_give_again() if _again_at(u) <= now]
        due = [u for u in self._unconfirmed() if u.available_at <= now]
        return [u for u in again + due if self._is_allowed(u)]

    def _is_allowed(self, update: Update) -> bool:
        return self.allowed is None or any(kind in update.body for kind in self.allowed)

    def _to_give_again(self) -> list[Update]:
        return [
            u
            for u in self.updates
            if u.twice
            and u.update_id < self.confirmed_below
            and u.update_id not in self.given_again
        ]

    def _to_next(self, now: datetime) -> float:
        # The seconds until the next update queued for later may be given.
        later = [u.available_at for u in self._unconfirmed() if u.available_at > now]
        later += [_again_at(u) for u in self._to_give_again() if _again_at(u) > now]
        return min((at - now).total_seconds() for at in later) if later else inf

    async def _until_queued(self, clock: Clock, seconds: float) -> None:
        # Wait on the clock for `seconds`, or less if an update is queued.
        queued = asyncio.get_running_loop().create_future()
        self._waiting.append(queued)
        timer = asyncio.ensure_future(clock.sleep(seconds))
        try:
            await asyncio.wait({queued, timer}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            timer.cancel()
            self._waiting.remove(queued)

    def _answer(self, method: str, body: dict[str, Any]) -> object:
        if method == "getMe":
            return {"id": 1, "is_bot": True, "username": BOT_NAME}
        if method in ("sendMessage", "sendDocument"):
            message_id = self._message_id()
            if method == "sendMessage":
                self.on_sent(body, message_id)
            else:
                self.files += 1
            return {"message_id": message_id, "chat": {"id": OWNER_ID}}
        return True

    def _queue(self, body: dict[str, Any], at: datetime, twice: bool) -> Update:
        # Telegram numbers updates in the order they arrive, and a poll's
        # offset confirms every update below it. So a message sent before
        # one already queued for later takes its number, and those later
        # ones, which no poll has given yet, move up by one.
        at = at.astimezone(UTC)
        later = [u.update_id for u in self.updates if u.available_at > at]
        update = Update(min(later, default=self._next_update), body, at, twice)
        self._next_update += 1
        moved = [
            replace(u, update_id=u.update_id + 1) if u.available_at > at else u
            for u in self.updates
        ]
        self.updates = sorted([*moved, update], key=lambda u: u.update_id)
        for queued in self._waiting:
            if not queued.done():
                queued.set_result(None)
        return update

    def _message_id(self) -> int:
        self._next_message += 1
        return self._next_message


def _again_at(update: Update) -> datetime:
    # A copy comes on a later poll, so the service takes it at another time.
    return update.available_at + timedelta(seconds=AGAIN_S)


def _you() -> dict[str, Any]:
    return {"id": OWNER_ID, "is_bot": False, "first_name": "Made"}


def _result(result: object) -> httpx.Response:
    return httpx.Response(200, json={"ok": True, "result": result})


def _refused(status: int, description: str) -> httpx.Response:
    answer = {"ok": False, "error_code": status, "description": description}
    return httpx.Response(status, json=answer)
