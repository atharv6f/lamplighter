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

Telegram keeps an update for 24 hours: one no poll has confirmed by then
is dropped, and no poll gives it after. The other faults are of the
world, set by the one who runs it. A refusal answers one call with
Telegram's error. While the Mac is offline, a call fails as a network
that is down does when it opens a new connection: refused at once, or
silent, with no answer until the request's connect timeout. A poll
already open when the network goes down, or when the Mac sleeps, hears
nothing more, and fails at its read timeout from when it was sent. httpx
counts its timeouts on a clock that stops while the Mac sleeps, so they
count only the time the Mac was awake. `MockTransport` runs no timeout of
its own, so the waits are run here, on the process's clock.

Every time here is the clock's `now()`, taken as Telegram's own time, as
its servers do not follow the Mac's clock. So the caller gives a
process's transport a clock whose `now()` is the true time, as long as
the Mac's wall clock can be stepped apart from it.
"""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from math import inf
from typing import Any, Literal

import httpx

from lamplighter.ports import Clock
from tests.fake_bot_api import BOT_NAME, OWNER_ID, TOKEN

# How long after an update sent twice its copy may come, once it is confirmed.
AGAIN_S = 30.0
# How long Telegram keeps an update that no poll has confirmed.
KEPT_S = 24 * 3600.0
# Telegram's words for each error a refusal answers with.
_ERRORS = {
    409: (
        "Conflict: terminated by other getUpdates request; make sure that only"
        " one bot instance is running"
    ),
    429: "Too Many Requests: retry after {retry_after}",
    500: "Internal Server Error",
}


@dataclass(frozen=True, slots=True)
class Update:
    """One message you sent, the time from which a poll may give it, and if twice."""

    update_id: int
    body: dict[str, Any]
    available_at: datetime
    twice: bool = False


@dataclass(frozen=True, slots=True)
class Refusal:
    """Telegram's error for the first call at or after `at`: 409, 429 or 500.

    A 409 says another program polls the bot, so it answers a poll. A 429
    carries the seconds to wait, `retry_after`.
    """

    at: datetime
    code: Literal[409, 429, 500]
    retry_after: int | None = None

    def __post_init__(self) -> None:
        # Telegram sends the wait with every 429, and with nothing else.
        assert (self.code == 429) == (self.retry_after is not None), self


@dataclass(frozen=True, slots=True)
class Offline:
    """The Mac's network down from `at` for `seconds`: refused or silent."""

    at: datetime
    seconds: float
    how: Literal["refused", "silent"]

    def covers(self, now: datetime) -> bool:
        """Say whether the network is down at `now`."""
        return self.at <= now < self.at + timedelta(seconds=self.seconds)


@dataclass(frozen=True, slots=True)
class Asleep:
    """The Mac asleep from `at` for `seconds`, when it runs nothing."""

    at: datetime
    seconds: float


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

    `refusals` are each used up by the call they answer. `offline` holds
    the windows the network is down in, and `asleep` those the Mac sleeps
    through. `dropped` holds the update ids
    Telegram dropped, kept 24 hours with no poll confirming them, as of the
    last poll.
    """

    updates: list[Update] = field(default_factory=list[Update])
    confirmed_below: int = 0
    on_sent: Callable[[dict[str, Any], int], None] = lambda body, message_id: None
    files: int = 0
    given_again: set[int] = field(default_factory=set[int])
    allowed: tuple[str, ...] | None = None
    refusals: list[Refusal] = field(default_factory=list[Refusal])
    offline: list[Offline] = field(default_factory=list[Offline])
    asleep: list[Asleep] = field(default_factory=list[Asleep])
    dropped: set[int] = field(default_factory=set[int])
    _waiting: list[asyncio.Future[None]] = field(
        default_factory=list[asyncio.Future[None]]
    )
    _next_update: int = 801
    _next_message: int = 61
    _next_press: int = 1

    def message(
        self, text: str, at: datetime, twice: bool = False, sender: int = OWNER_ID
    ) -> Update:
        """Queue a message in the sender's private chat at `at`, yours by default."""
        chat = {"id": sender, "type": "private"}
        return self._queue(
            {
                "message": {
                    "message_id": self._message_id(),
                    "from": {"id": sender, "is_bot": False, "first_name": "Made"},
                    "chat": chat,
                    "date": int(at.timestamp()),
                    "text": text,
                }
            },
            at,
            twice,
        )

    def answer_to(self, sent: Update, message_id: int, now: datetime) -> None:
        """Make a message of yours an answer to the bot's message `message_id`.

        You choose what to answer when you send it, so a message queued for
        later may become an answer to a message the bot shows before then.
        """
        assert sent.available_at > now, "a message already sent is as it was"
        message = sent.body["message"]
        message["reply_to_message"] = {
            "message_id": message_id,
            "from": {"id": 1, "is_bot": True, "first_name": BOT_NAME},
            "chat": message["chat"],
            "date": message["date"],
        }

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
        return [
            u
            for u in self.updates
            if u.update_id >= self.confirmed_below and u.update_id not in self.dropped
        ]

    def transport(self, clock: Clock, alive: Callable[[], bool]) -> httpx.MockTransport:
        """Give one process's way to the API: on its clock, and silent once it dies."""

        async def handle(request: httpx.Request) -> httpx.Response:
            if not alive():
                # A dead process sends nothing: its call never leaves.
                await asyncio.get_running_loop().create_future()
            method = request.url.path.rpartition("/")[2]
            if request.url.path != f"/bot{TOKEN}/{method}":
                return _refused(404, "Not Found")
            sent_at, sent = clock.monotonic(), clock.now()
            down = self._offline_at(sent)
            if down is not None:
                await _fail_to_connect(down, request, clock)
            refusal = self._refusal_for(method, clock.now())
            if refusal is not None:
                return _refused_with(refusal)
            content = await request.aread()
            # A file comes as a form, whose fields are not needed here.
            is_json = request.headers.get("content-type") == "application/json"
            body: dict[str, Any] = json.loads(content) if is_json else {}
            if method == "getUpdates":
                polled = await self._poll(body, clock, request, sent_at, sent)
                return _result(polled)
            return _result(self._answer(method, body))

        return httpx.MockTransport(handle)

    def _offline_at(self, now: datetime) -> Offline | None:
        return next((window for window in self.offline if window.covers(now)), None)

    def _refusal_for(self, method: str, now: datetime) -> Refusal | None:
        # The first refusal due that fits this call, used up by it.
        for refusal in sorted(self.refusals, key=lambda r: r.at):
            if refusal.at <= now and (refusal.code != 409 or method == "getUpdates"):
                self.refusals.remove(refusal)
                return refusal
        return None

    async def _poll(
        self,
        body: dict[str, Any],
        clock: Clock,
        request: httpx.Request,
        sent_at: float,
        sent: datetime,
    ) -> list[dict[str, Any]]:
        # The poll was sent at `sent_at` on the clock's monotonic time, which
        # is `sent` as a time.
        offset = body.get("offset")
        if isinstance(offset, int):
            self.confirmed_below = max(self.confirmed_below, offset)
        if "allowed_updates" in body:
            self.allowed = tuple(body["allowed_updates"])
        until = sent_at + float(body.get("timeout", 0))
        while True:
            # The network may go down under a poll that is waiting, or the
            # Mac sleep under it. Telegram answers a poll at its timeout
            # while the Mac sleeps, which the sleeping Mac never hears.
            down = self._offline_at(clock.now())
            if down is not None or self._asleep_for(sent, clock.now()):
                await self._fail_unanswered(request, clock, sent)
            self._drop_old(clock.now())
            ready = self._ready(clock.now())
            left = until - clock.monotonic()
            if ready or left <= 0:
                given = ready[: int(body.get("limit", 100))]
                self.given_again |= {
                    u.update_id for u in given if u.update_id < self.confirmed_below
                }
                return [{"update_id": u.update_id, **u.body} for u in given]
            await self._until_queued(clock, min(left, self._to_next(clock.now())))

    def _drop_old(self, now: datetime) -> None:
        # Done at each poll, which the service cannot tell from a drop at
        # the moment each is due, since only a poll gives it updates. So
        # `dropped` holds the drops up to the last poll.
        kept = timedelta(seconds=KEPT_S)
        old = {u.update_id for u in self._unconfirmed() if u.available_at + kept <= now}
        self.dropped |= old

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
            and u.update_id not in self.dropped
        ]

    def _to_next(self, now: datetime) -> float:
        # The seconds until the next update queued for later may be given,
        # or the network goes down under the poll.
        later = [u.available_at for u in self._unconfirmed() if u.available_at > now]
        later += [_again_at(u) for u in self._to_give_again() if _again_at(u) > now]
        later += [window.at for window in self.offline if window.at > now]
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

    async def _fail_unanswered(
        self, request: httpx.Request, clock: Clock, sent: datetime
    ) -> None:
        # A poll whose connection was open when the network went down, or
        # when the Mac slept, hears nothing more, so it waits out its read
        # timeout, which runs from when it was sent.
        timeouts: dict[str, float] = request.extensions["timeout"]
        await self._awake_for(timeouts["read"], sent, clock)
        raise httpx.ReadTimeout(
            "Made-up connection gone under a poll.", request=request
        )

    async def _awake_for(self, seconds: float, since: datetime, clock: Clock) -> None:
        # Wait until the Mac has been awake for `seconds` since `since`:
        # httpx times out on a clock that does not count the Mac's sleep. A
        # wait from `since` on the loop would count only that, but this one
        # starts later, once the poll is found broken.
        while True:
            now = clock.now()
            awake = (now - since).total_seconds() - self._asleep_for(since, now)
            if awake >= seconds:
                return
            await clock.sleep(seconds - awake)

    def _asleep_for(self, since: datetime, now: datetime) -> float:
        # The seconds the Mac slept from `since` to `now`. Nothing runs while
        # it sleeps, so a sleep begun in that while has ended by `now`.
        return sum(a.seconds for a in self.asleep if since <= a.at < now)

    def _message_id(self) -> int:
        self._next_message += 1
        return self._next_message


async def _fail_to_connect(down: Offline, request: httpx.Request, clock: Clock) -> None:
    # Raises as httpx does when a new connection meets a network that is
    # down: refused at once, or silent until the connect timeout. Each call
    # takes a new connection, since the poll holds the one kept open. The
    # wait is on the loop, which a sleep of the Mac does not move, so it
    # counts only the time awake, as httpx's does.
    if down.how == "refused":
        raise httpx.ConnectError("Made-up network down.", request=request)
    timeouts: dict[str, float] = request.extensions["timeout"]
    await clock.sleep(timeouts["connect"])
    raise httpx.ConnectTimeout("Made-up network silent.", request=request)


def _refused_with(refusal: Refusal) -> httpx.Response:
    description = _ERRORS[refusal.code].format(retry_after=refusal.retry_after)
    answer: dict[str, Any] = {
        "ok": False,
        "error_code": refusal.code,
        "description": description,
    }
    if refusal.retry_after is not None:
        answer["parameters"] = {"retry_after": refusal.retry_after}
    return httpx.Response(refusal.code, json=answer)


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
