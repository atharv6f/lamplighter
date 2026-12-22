"""A made-up Telegram Bot API on `httpx.MockTransport`. It makes no network call.

It holds a queue of updates and gives them as Telegram does: a poll with an
offset confirms every update below it, and those are gone for good. A test
can plan the next answers to a method, such as a 409 or a cut connection,
and read back every call with its body. A poll that finds nothing left
and would wait for more raises `Drained`, which ends a test's reading as a
stop of the service would.
"""

import asyncio
import json
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

import httpx

from lamplighter.adapters.fake_images import FakeImagePreparer
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.core.kept_image import keep_image
from lamplighter.ports import MOST_PREPARED_BYTES, Secret
from tests.fake_clock import FakeClock
from tests.made_up_images import png

# Made-up ids and a made-up token, in the form Telegram gives them.
OWNER_ID = 5_550_123
STRANGER_ID = 5_550_999
GROUP_ID = -1_005_550_777
TOKEN = "4242424242:made-up-token-AAAAAAAAAAAAAAAAAAAAAAA"
BOT_NAME = "made_up_lamp_bot"
PICTURE = png(560, 280)
# Prepares and keeps an image, for a channel whose test reads none back.
KEEP = partial(keep_image, FakeImagePreparer(), InMemoryBlobStore(MOST_PREPARED_BYTES))


class MadeUpToken(Secret):
    """The bot's token as a secret that counts how often it was revealed."""

    def __init__(self, value: str = TOKEN) -> None:
        super().__init__("telegram", value)
        self.reveals = 0

    def reveal(self) -> str:
        self.reveals += 1
        return super().reveal()


class Drained(Exception):
    """A poll found no update left to give."""


@dataclass(frozen=True)
class Call:
    """One call as the fake received it, at a time on the monotonic clock.

    `body` is empty for a form.
    """

    method: str
    body: dict[str, Any]
    content: bytes
    content_type: str
    at: float


@dataclass(frozen=True)
class Planned:
    """One planned answer: a status and the raw text of its body, or an error."""

    status: int = 200
    text: str = ""
    headers: dict[str, str | bytes] = field(default_factory=lambda: {})
    error: Exception | None = None
    hang_s: float | None = None


class FakeBotApi:
    """The Bot API of one made-up bot. Give `transport` to the channel."""

    def __init__(self, clock: FakeClock, token: str = TOKEN) -> None:
        self.clock = clock
        self.calls: list[Call] = []
        self.queue: list[dict[str, Any]] = []
        self.per_chat: Counter[int] = Counter()
        self.transport = httpx.MockTransport(self._handle)
        self._token = token
        # What you sent, by its file id.
        self.files: dict[str, bytes] = {}
        self._planned: dict[str, deque[Planned]] = {}
        self._next_update = 801
        self._next_message = 61
        # Called after a poll has confirmed the updates below its offset.
        self.after_poll: Callable[[], None] = lambda: None
        # False makes a poll that finds nothing wait out its timeout on the
        # clock and give nothing, as Telegram's does.
        self.ends_when_empty = True
        # True makes a poll that finds nothing wait until an update is
        # queued, as a service under test would, with no time passing.
        self.waits_when_empty = False
        self._queued: asyncio.Event | None = None

    def message(
        self,
        text: str | None,
        sender: int = OWNER_ID,
        chat: int | None = None,
        chat_type: str = "private",
        **more: Any,
    ) -> dict[str, Any]:
        """Queue a message, from you in your private chat unless told otherwise."""
        chat_id = sender if chat is None else chat
        message: dict[str, Any] = {
            "message_id": self._message_id(),
            "from": {"id": sender, "is_bot": False, "first_name": "Made"},
            "chat": {"id": chat_id, "type": chat_type},
            "date": 1_790_000_000,
            **more,
        }
        if text is not None:
            message["text"] = text
        return self._queue({"message": message})

    def photo(
        self, caption: str | None = None, data: bytes = PICTURE, **more: Any
    ) -> dict[str, Any]:
        """Queue a photo from you, in the sizes Telegram makes of it."""
        sizes = [
            {"file_id": "small", "file_size": 900, "width": 90, "height": 45},
            {"file_id": self.holds(data), "width": 560, "height": 280},
        ]
        words = {} if caption is None else {"caption": caption}
        return self.message(None, photo=sizes, **words, **more)

    def holds(self, data: bytes) -> str:
        """Keep a file as if you had sent it, and give its id."""
        file_id = f"file-{len(self.files) + 1}"
        self.files[file_id] = data
        return file_id

    def press(
        self,
        data: str,
        sender: int = OWNER_ID,
        chat: int = OWNER_ID,
        on_message: int = 7,
    ) -> dict[str, Any]:
        """Queue a press of a button on a message in a chat."""
        press = {
            "id": f"press-{self._next_update}",
            "from": {"id": sender, "is_bot": False, "first_name": "Made"},
            "message": {
                "message_id": on_message,
                "chat": {"id": chat, "type": "private"},
                "date": 1_790_000_000,
            },
            "chat_instance": "made-up-instance",
            "data": data,
        }
        return self._queue({"callback_query": press})

    def queue_raw(self, update: dict[str, Any]) -> None:
        """Queue an update exactly as given."""
        self.queue.append(update)

    def refuse(
        self,
        method: str,
        status: int,
        description: str = "Made-up refusal",
        parameters: dict[str, Any] | None = None,
        headers: dict[str, str | bytes] | None = None,
        times: int = 1,
    ) -> None:
        """Plan refusals of the next calls of a method, as Telegram words them."""
        answer: dict[str, Any] = {
            "ok": False,
            "error_code": status,
            "description": description,
        }
        if parameters is not None:
            answer["parameters"] = parameters
        planned = Planned(status, json.dumps(answer), headers or {})
        self._plan(method, [planned] * times)

    def answer_raw(
        self,
        method: str,
        status: int,
        text: str,
        headers: dict[str, str | bytes] | None = None,
    ) -> None:
        """Plan an answer to the next call of a method, with this body text."""
        self._plan(method, [Planned(status, text, headers or {})])

    def break_with(self, method: str, error: Exception) -> None:
        """Plan an HTTP library error for the next call of a method."""
        self._plan(method, [Planned(error=error)])

    def hang(self, method: str, seconds: float) -> None:
        """Plan a call that never answers, while the clock moves on by `seconds`."""
        self._plan(method, [Planned(hang_s=seconds)])

    def calls_of(self, method: str) -> list[Call]:
        """Give the calls of one method, in order."""
        return [call for call in self.calls if call.method == method]

    def sent_texts(self) -> list[str]:
        """Give the text of every message sent, in order."""
        return [call.body["text"] for call in self.calls_of("sendMessage")]

    def _queue(self, update: dict[str, Any]) -> dict[str, Any]:
        if self._queued is not None:
            self._queued.set()
        update = {"update_id": self._next_update, **update}
        self._next_update += 1
        self.queue.append(update)
        return update

    def _message_id(self) -> int:
        self._next_message += 1
        return self._next_message

    def _plan(self, method: str, answers: list[Planned]) -> None:
        self._planned.setdefault(method, deque()).extend(answers)

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        prefix, _, method = request.url.path.rpartition("/")
        content_type = request.headers.get("content-type", "")
        content = await request.aread()
        body: dict[str, Any] = {}
        if content_type.startswith("application/json"):
            body = json.loads(content)
        self.calls.append(Call(method, body, content, content_type, self.clock.seconds))
        if prefix == f"/file/bot{self._token}/photos":
            planned = self._planned.get("download")
            if planned:
                return await self._planned_answer(planned.popleft())
            return httpx.Response(200, content=self.files[method])
        if prefix != f"/bot{self._token}":
            return _refusal(404, "Not Found")
        planned = self._planned.get(method)
        if planned:
            return await self._planned_answer(planned.popleft())
        if method == "getUpdates" and self.waits_when_empty:
            await self._until_queued(body.get("offset"))
        return self._answer(method, body)

    async def _until_queued(self, offset: int | None) -> None:
        while not [u for u in self.queue if offset is None or u["update_id"] >= offset]:
            self._queued = self._queued or asyncio.Event()
            await self._queued.wait()
            self._queued.clear()

    async def _planned_answer(self, planned: Planned) -> httpx.Response:
        if planned.error is not None:
            raise planned.error
        if planned.hang_s is not None:
            self.clock.seconds += planned.hang_s
            await asyncio.Event().wait()
        return httpx.Response(
            planned.status, text=planned.text, headers=_as_bytes(planned.headers)
        )

    def _answer(self, method: str, body: dict[str, Any]) -> httpx.Response:
        if method == "getMe":
            return _result({"id": 1, "is_bot": True, "username": BOT_NAME})
        if method == "getUpdates":
            return _result(self._updates(body))
        if method in ("sendMessage", "sendDocument"):
            return _result(self._sent(body))
        if method == "getFile":
            return _result({"file_path": f"photos/{body['file_id']}"})
        return _result(True)

    def _updates(self, body: dict[str, Any]) -> list[dict[str, Any]]:
        offset = body.get("offset")
        if offset is not None:
            self.queue = [u for u in self.queue if u["update_id"] >= offset]
        self.after_poll()
        # Only a poll that would wait for more ends a test's reading.
        if not self.queue and body.get("timeout", 0) > 0:
            if self.ends_when_empty:
                raise Drained
            self.clock.seconds += body["timeout"]
            return []
        return list(self.queue[:100])

    def _sent(self, body: dict[str, Any]) -> dict[str, Any]:
        chat_id = int(body.get("chat_id", OWNER_ID))
        self.per_chat[chat_id] += 1
        return {"message_id": self._message_id(), "chat": {"id": chat_id}}


def _result(result: Any) -> httpx.Response:
    return httpx.Response(200, json={"ok": True, "result": result})


def _refusal(status: int, description: str) -> httpx.Response:
    answer = {"ok": False, "error_code": status, "description": description}
    return httpx.Response(status, json=answer)


def _as_bytes(headers: dict[str, str | bytes]) -> list[tuple[bytes, bytes]]:
    # Bytes, so a test can send a header value that is not ASCII.
    return [
        (name.encode(), value if isinstance(value, bytes) else value.encode())
        for name, value in headers.items()
    ]
