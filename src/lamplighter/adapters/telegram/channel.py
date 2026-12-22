"""Telegram as a channel: long polling in, one message or a message and a file out."""

import asyncio
import dataclasses
import logging
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from lamplighter.adapters.telegram.api import (
    SOURCE,
    BotApi,
    BotInfo,
    Upload,
    check_bot,
    update_list,
)
from lamplighter.adapters.telegram.images import (
    OneMessage,
    album_of,
    as_one,
    by_message,
    fetched,
    why_not_read,
)
from lamplighter.adapters.telegram.text import (
    FILE_NAME,
    parts_of,
    question_of,
    stamp_line,
    with_repeat_line,
)
from lamplighter.adapters.telegram.updates import (
    Arrived,
    Skipped,
    native_message_id,
    read_update,
)
from lamplighter.adapters.wire_json import Unreadable, as_object, whole_in
from lamplighter.ports import (
    Capabilities,
    Clock,
    DeliveryReceipt,
    Failure,
    FailureEffect,
    FailureKind,
    Inbound,
    JsonValue,
    KeepImage,
    Outbound,
    Secret,
    utc_text,
)

CHANNEL = "telegram"
TAKEN_NOTICE = (
    "Another program is reading this bot's messages. If it is not yours, revoke"
    " the token with @BotFather's /revoke and save the new one."
)
SAVED = "Saved."
# Long polling: Telegram holds the call this long when nothing arrives.
POLL_S = 50
# A poll still open this long after it was made, on a clock that counts
# sleep, is given up and made again. The HTTP library's own timeout runs on
# a clock that stops while the Mac sleeps, so after a wake it would wait on
# a connection the sleep has already broken.
WATCHDOG_S = 70.0
# How often an open poll's age is read: a sleep of the Mac is noticed at
# most this long after the wake.
WATCH_STEP_S = 1.0
# The longest step of any wait, so a sleep of the Mac delays it by at most
# one step after the wake.
STEP_S = 15.0
FIRST_BACKOFF_S = 1.0
MOST_BACKOFF_S = 300.0
TAKEN_WAIT_S = 10.0
# After this long of nothing but "another program is reading", the bot is
# taken, and you are told once.
TAKEN_AFTER_S = 600.0
# An album comes as one update for each image, and a poll that waits gives the
# first as soon as it arrives. So the poll is made again after this long,
# until no more of the album comes.
ALBUM_WAIT_S = 1.0
# How often an image is asked for before you are told to send it again.
MOST_IMAGE_TRIES = 4
# Telegram allows about one message a second in one chat.
SEND_GAP_S = 1.0
PROGRESS_LIMIT_S = 10.0
_UPDATES = ["message", "callback_query"]
_NO_PREVIEW: JsonValue = {"is_disabled": True}
_log = logging.getLogger(__name__)


@dataclass(slots=True)
class _Waiting:
    # The update yielded last, until the intake says it is saved.
    update_id: int
    native_id: str
    press_id: str | None
    pressed: tuple[int, int] | None
    acked: bool = False


class TelegramChannel:
    """Your private chat with the bot. Satisfies Channel.

    Only you, by your numeric id, in your private chat, are verified. The
    place in Telegram's queue is held in memory and moved past an update
    only once it is saved or dropped, so a kill before that makes Telegram
    give it again. `from_others` counts the messages from anyone else, and
    `taken_since` is set, in the saved time form, while another program
    reads the bot's messages. `pairing_code` is the code of the pairing
    open now, or None: a private message that is that code keeps its text,
    from anyone, so the intake can pair the account that sent it.
    """

    def __init__(
        self,
        token: Secret,
        owner_id: int,
        zone: Callable[[], ZoneInfo],
        clock: Clock,
        keep_image: KeepImage,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Talk to the bot of `token` through a client that ignores proxy settings.

        `keep_image` prepares an image you sent and keeps its file.
        """
        self._http = httpx.AsyncClient(trust_env=False, transport=transport)
        self._api = BotApi(token, self._http)
        self._owner = owner_id
        self._zone = zone
        self._clock = clock
        self._keep_image = keep_image
        # The tries at the images of the message that is next, one after another.
        self._image_tries = 0
        self._offset: int | None = None
        self._waiting: _Waiting | None = None
        self._backoff_s = FIRST_BACKOFF_S
        self._failed_polls = 0
        self._taken_from: float | None = None
        self._last_send: float | None = None
        # Each run's progress message, and the text it shows now.
        self._progress: dict[str, tuple[int, str]] = {}
        self.from_others = 0
        self.taken_since: str | None = None
        self.pairing_code: str | None = None

    @property
    def capabilities(self) -> Capabilities:
        """Say that Telegram has buttons and edits, and leaves this Mac."""
        return Capabilities(buttons=True, edits=True, leaves_mac=True)

    async def check(self) -> BotInfo | Failure:
        """Check the token, and make sure no webhook takes the bot's messages."""
        return await check_bot(self._api)

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._http.aclose()

    def carry_on_from(self, other: "TelegramChannel") -> None:
        """Read on from where `other` stopped, so no update it moved past comes again.

        A channel that replaces another, for a newly paired account, takes
        its place in Telegram's queue: else the message with the pairing's
        code, not yet confirmed to Telegram, would come again as yours.
        """
        self._offset = other._offset

    async def receive(self) -> AsyncGenerator[Inbound]:
        """Yield each update for the intake, in order, for as long as it runs.

        It never ends on a failure: it waits and polls again.
        """
        while True:
            sent = self._clock.monotonic()
            found = await self._poll()
            if isinstance(found, Failure):
                await self._wait_after(found)
                continue
            self._polled_well(self._clock.monotonic() - sent)
            for updates in by_message(await self._with_whole_album(found)):
                inbound = await self._read(updates)
                if isinstance(inbound, Failure):
                    # Its images may come at the next try, and Telegram gives
                    # the message again.
                    await self._wait_for_image(inbound)
                    break
                if inbound is None:
                    continue
                yield inbound
                if self._waiting is not None and not self._waiting.acked:
                    # Not saved: Telegram gives it again from the old place.
                    break

    async def ack(self, native_id: str) -> None:
        """Move past the update with this id.

        For a press, it also answers the press and removes the buttons it
        was on, best effort.
        """
        waiting = self._waiting
        if waiting is None or waiting.native_id != native_id:
            return
        waiting.acked = True
        self._offset = waiting.update_id + 1
        if waiting.press_id is not None:
            await self._best_effort(
                "answerCallbackQuery",
                {"callback_query_id": waiting.press_id, "text": SAVED},
            )
        if waiting.pressed is not None:
            chat_id, message_id = waiting.pressed
            await self._best_effort(
                "editMessageReplyMarkup",
                {
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "reply_markup": {"inline_keyboard": []},
                },
            )

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        """Show one message to you, with a file after it when it is too long."""
        # One zone for the whole message: you may change yours meanwhile.
        zone = self._zone()
        today = self._clock.now().astimezone(zone).date()
        if out.approval is not None:
            question = question_of(out.approval, out.maybe_duplicate, zone, today)
            body: dict[str, JsonValue] = {
                "text": question.text,
                "entities": list(question.entities),
                "reply_markup": question.buttons,
            }
            return await self._send_parts(body, None)
        stamp = None if out.stamp is None else stamp_line(out.stamp, zone, today)
        parts = parts_of(with_repeat_line(out.text, out.maybe_duplicate), stamp)
        return await self._send_parts({"text": parts.message}, parts.file_text)

    async def show_progress(self, run_id: str, text: str) -> None:
        """Show how a run is going in one message per run, edited as it works.

        A failure is logged and forgotten: a progress line is a convenience.
        """
        try:
            async with asyncio.timeout(PROGRESS_LIMIT_S):
                await self._progress_once(run_id, text)
        except TimeoutError:
            _log.warning("A progress line for Telegram took too long and was dropped.")

    async def tell(self, text: str) -> None:
        """Send a text straight to your chat, not through the outbox, best effort.

        A text too long for one message is sent as `send` sends one: its
        first part, then the whole text in a file. A failure is logged.
        """
        parts = parts_of(text, None)
        sent = await self._send_parts({"text": parts.message}, parts.file_text)
        if isinstance(sent, Failure):
            _log.warning("Telling your chat failed: %s", sent.message)

    async def _progress_once(self, run_id: str, text: str) -> None:
        shown = self._progress.get(run_id)
        if shown is not None:
            message_id, showing = shown
            # The worker gives the same line again until the run moves on,
            # and Telegram refuses an edit that changes nothing.
            if text == showing:
                return
            body: dict[str, JsonValue] = {
                "chat_id": self._owner,
                "message_id": message_id,
                "text": text,
                "link_preview_options": _NO_PREVIEW,
            }
            if await self._best_effort("editMessageText", body):
                self._progress[run_id] = (message_id, text)
            return
        await self._paced()
        sent = await self._api.call(
            "sendMessage", self._message_body(text), 10, "unknown"
        )
        if isinstance(sent, Failure):
            _log.warning("A progress line was not shown: %s", sent.message)
            return
        try:
            message_id = whole_in(as_object(sent), "message_id")
            self._progress[run_id] = (message_id, text)
        except Unreadable:
            _log.warning("A progress line's message had no id.")

    async def _send_parts(
        self, body: dict[str, JsonValue], file_text: str | None
    ) -> DeliveryReceipt | Failure:
        await self._paced()
        sent = await self._api.call(
            "sendMessage", {**self._message_body(""), **body}, 20, "unknown"
        )
        if isinstance(sent, Failure):
            return sent
        native_ids = [self._native_id(sent)]
        if file_text is not None:
            await self._paced()
            upload = Upload("document", FILE_NAME, file_text.encode("utf-8"))
            filed = await self._api.call(
                "sendDocument", {"chat_id": self._owner}, 60, "unknown", upload
            )
            if isinstance(filed, Failure):
                # The first part was shown, so the row may have gone out.
                return dataclasses.replace(filed, effect="unknown")
            native_ids.append(self._native_id(filed))
        known = tuple(found for found in native_ids if found is not None)
        return DeliveryReceipt(
            at=utc_text(self._clock.now()), channel=CHANNEL, native_ids=known
        )

    def _native_id(self, sent: Any) -> str | None:
        try:
            return native_message_id(
                self._owner, whole_in(as_object(sent), "message_id")
            )
        except Unreadable:
            return None

    def _message_body(self, text: str) -> dict[str, JsonValue]:
        return {
            "chat_id": self._owner,
            "text": text,
            "link_preview_options": _NO_PREVIEW,
        }

    async def _poll(self, hold_s: int = POLL_S) -> list[Any] | Failure:
        body: dict[str, JsonValue] = {
            "timeout": hold_s,
            "allowed_updates": list(_UPDATES),
        }
        if self._offset is not None:
            body["offset"] = self._offset
        task = asyncio.create_task(
            self._api.call("getUpdates", body, hold_s + 10, "none")
        )
        started = self._clock.monotonic()
        try:
            while not task.done():
                left = WATCHDOG_S - (self._clock.monotonic() - started)
                if left <= 0:
                    return _failure("unavailable", "The poll of Telegram hung.")
                await asyncio.wait({task}, timeout=min(WATCH_STEP_S, left))
            found = task.result()
        finally:
            task.cancel()
        if isinstance(found, Failure):
            return found
        return update_list(found)

    async def _with_whole_album(self, found: list[Any]) -> list[Any]:
        # The place in the queue has not moved, so each poll gives the same
        # updates again, with those that came since.
        while found and album_of(found[-1]) is not None:
            await self._wait(ALBUM_WAIT_S)
            again = await self._poll(hold_s=0)
            if isinstance(again, Failure) or len(again) <= len(found):
                break
            found = again
        return found

    async def _read(self, updates: list[Any]) -> Inbound | Failure | None:
        # None when it was moved past, and a Failure when it is to be read again.
        at = utc_text(self._clock.now())
        found = [
            read_update(update, self._owner, at, self.pairing_code)
            for update in updates
        ]
        arrived = [one for one in found if isinstance(one, Arrived)]
        skipped = [one for one in found if isinstance(one, Skipped)]
        if not arrived:
            await self._skip(skipped)
            return None
        message = as_one(arrived, found[-1].update_id)
        images = await fetched(self._api, self._keep_image, message.file_ids)
        if isinstance(images, Failure):
            return await self._without_images(message, images)
        self._image_tries = 0
        # An album may hold a video, which is not read.
        await self._tell_skipped(skipped)
        inbound = dataclasses.replace(message.inbound, images=images)
        return self._hold(message.last_update_id, inbound)

    async def _without_images(
        self, message: OneMessage, failure: Failure
    ) -> Failure | None:
        # The words are not sent on alone: they are about an image that is not
        # there. The message is moved past only once you were told.
        self._image_tries += 1
        for_good = failure.kind in ("invalid_input", "too_large")
        if not for_good and self._image_tries < MOST_IMAGE_TRIES:
            return failure
        if not await self._best_effort(
            "sendMessage", self._message_body(why_not_read(failure))
        ):
            return failure
        self._image_tries = 0
        self._offset = message.last_update_id + 1
        return None

    async def _wait_for_image(self, failure: Failure) -> None:
        _log.warning("An image from Telegram was not read: %s", failure.message)
        if failure.kind == "throttled":
            await self._wait((failure.retry_after_ms or 1000) / 1000)
            return
        longest = FIRST_BACKOFF_S * 2**MOST_IMAGE_TRIES
        await self._wait(min(longest, FIRST_BACKOFF_S * 2 ** (self._image_tries - 1)))

    def _hold(self, update_id: int, inbound: Inbound) -> Inbound:
        if not inbound.sender.verified:
            self.from_others += 1
        press_id = inbound.native_id[2:] if inbound.kind == "approval_answer" else None
        self._waiting = _Waiting(
            update_id=update_id,
            native_id=inbound.native_id,
            press_id=press_id,
            pressed=_pressed(inbound),
        )
        return inbound

    async def _skip(self, skipped: list[Skipped]) -> None:
        self._offset = skipped[-1].update_id + 1
        await self._tell_skipped(skipped)
        for one in skipped:
            if one.answer is not None:
                await self._best_effort(
                    "answerCallbackQuery", {"callback_query_id": one.answer}
                )

    async def _tell_skipped(self, skipped: list[Skipped]) -> None:
        # Each text once, however many of an album it is about.
        for text in dict.fromkeys(one.tell for one in skipped):
            if text is not None:
                await self._best_effort("sendMessage", self._message_body(text))

    async def _best_effort(self, method: str, body: dict[str, JsonValue]) -> bool:
        # True when Telegram took the call. A failure is logged, not raised.
        if method == "sendMessage":
            await self._paced()
        found = await self._api.call(method, body, 10, "unknown")
        if isinstance(found, Failure):
            _log.warning("Telegram's %s failed: %s", method, found.message)
            return False
        return True

    async def _wait_after(self, failure: Failure) -> None:
        if failure.kind == "throttled":
            await self._wait((failure.retry_after_ms or 1000) / 1000)
            return
        if failure.kind == "conflict":
            await self._another_reader()
            return
        _log.warning("Polling Telegram failed: %s", failure.message)
        self._failed_polls += 1
        await self._wait(self._backoff_s)
        self._backoff_s = min(MOST_BACKOFF_S, self._backoff_s * 2)

    async def _another_reader(self) -> None:
        now = self._clock.monotonic()
        if self._taken_from is None:
            self._taken_from = now
        if self.taken_since is None and now - self._taken_from >= TAKEN_AFTER_S:
            self.taken_since = utc_text(self._clock.now())
            _log.warning("Another program is reading this bot's messages.")
            await self.tell(TAKEN_NOTICE)
        await self._wait(TAKEN_WAIT_S)

    def _polled_well(self, held_s: float) -> None:
        # The log says when polling came back, as well as when it failed, so
        # the time a network drop cost can be read from it. Telegram holds a
        # poll until a message comes or its timeout ends, so the line says
        # how long: the poll that worked was sent that long before the line.
        if self._failed_polls:
            _log.info(
                "Polling Telegram works again. Failed polls before it: %d."
                " Telegram held the poll that worked for %.1f s.",
                self._failed_polls,
                held_s,
            )
            self._failed_polls = 0
        self._backoff_s = FIRST_BACKOFF_S
        self._taken_from = None
        self.taken_since = None

    async def _paced(self) -> None:
        # The slot is taken before the wait, so sends made at once from
        # several tasks each wait for the one before.
        now = self._clock.monotonic()
        slot = (
            now if self._last_send is None else max(now, self._last_send + SEND_GAP_S)
        )
        self._last_send = slot
        await self._wait(slot - now)

    async def _wait(self, seconds: float) -> None:
        # In steps on the clock that counts sleep, so a sleep of the Mac
        # delays the end by at most one step.
        until = self._clock.monotonic() + seconds
        while (left := until - self._clock.monotonic()) > 0:
            await self._clock.sleep(min(STEP_S, left))


def _pressed(inbound: Inbound) -> tuple[int, int] | None:
    # The message a press was on, whose buttons are removed once it is saved.
    if inbound.kind != "approval_answer" or inbound.reply_to is None:
        return None
    _, chat_id, message_id = inbound.reply_to.split(":")
    return int(chat_id), int(message_id)


def _failure(
    kind: FailureKind, message: str, effect: FailureEffect = "none"
) -> Failure:
    return Failure(kind=kind, effect=effect, message=message, source=SOURCE)
