"""A made-up sign-in world for the broker tests: a token endpoint, a store, a clock."""

import asyncio
import threading
from collections.abc import Callable, Coroutine
from concurrent.futures import Executor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.broker import OAuthBroker, ServerSignIn
from lamplighter.adapters.broker.item import (
    OAuthItem,
    StaticItem,
    bound_values,
    encoded,
    item_name,
)
from lamplighter.ports import (
    Failure,
    FailureKind,
    HttpServer,
    OAuthSignIn,
    Secret,
    StaticSignIn,
    StdioServer,
    utc_text,
)
from tests.fake_clock import START, FakeClock

URL = "https://mcp.example.invalid/mcp"
TOKEN_URL = "https://auth.example.invalid/token"
REVOKE_URL = "https://auth.example.invalid/revoke"
SIGN_IN = OAuthSignIn(
    kind="oauth",
    issuer="https://auth.example.invalid",
    authorization_endpoint="https://auth.example.invalid/authorize",
    token_endpoint=TOKEN_URL,
    revocation_endpoint=REVOKE_URL,
    registration_endpoint=None,
    resource=URL,
    scopes=("notes.read", "notes.write"),
    client="typed",
    client_secret=True,
    redirect_port=0,
    redirect_host="127.0.0.1",
    extra_authorization={},
)
HTTP = HttpServer("http", URL)
LOCAL = StdioServer("stdio", ("/usr/bin/true",), "a" * 64, "NOTES_TOKEN", {})
CLIENT_SECRET = "made-up-client-secret"
FIRST_REFRESH = "made-up-refresh-0"
STATIC_TOKEN = "made-up-static-token"

type Answer = Callable[[int], httpx.Response]


def oauth_item(**changes: Any) -> OAuthItem:
    item = OAuthItem(
        bound=bound_values(SIGN_IN, HTTP),
        client_id="made-up-client",
        client_secret=Secret("connector_notes_client_secret", CLIENT_SECRET),
        refresh_token=Secret("connector_notes_refresh", FIRST_REFRESH),
        refresh_expires_at=None,
        access_token=None,
        access_expires_at=None,
        scopes=SIGN_IN.scopes,
        signed_in_at=utc_text(START),
    )
    fields = {name: getattr(item, name) for name in item.__slots__}
    return OAuthItem(**{**fields, **changes})


def static_item(expires_on: str | None = None) -> StaticItem:
    return StaticItem(
        bound=bound_values(StaticSignIn("static", expires_on is not None), LOCAL),
        token=Secret("connector_files_token", STATIC_TOKEN),
        expires_on=expires_on,
        signed_in_at=utc_text(START),
    )


def granted(number: int, **extra: Any) -> httpx.Response:
    """A refresh's answer: the n-th access token, and the n-th refresh token."""
    body = {
        "access_token": f"made-up-access-{number}",
        "refresh_token": f"made-up-refresh-{number}",
        "expires_in": 3_600,
        "token_type": "Bearer",
        **extra,
    }
    return httpx.Response(200, json={k: v for k, v in body.items() if v is not None})


class TokenEndpoint:
    """A made-up token endpoint that counts its refreshes and keeps each form.

    `answers` holds the answers to the next refreshes in order; past them
    each refresh gets the next tokens. A refresh token in `turned_down` is
    answered `invalid_grant`. `gate`, when set, holds each answer until it
    is set, and `answered` names each request that got its answer.
    """

    def __init__(self) -> None:
        self.forms: list[dict[str, str]] = []
        self.urls: list[str] = []
        self.answers: list[Answer] = []
        self.turned_down: set[str] = set()
        self.gate: asyncio.Event | None = None
        self.started = asyncio.Event()
        self.answered: list[str] = []

    async def __call__(self, sent: httpx.Request) -> httpx.Response:
        self.urls.append(str(sent.url))
        form = parse_qs(sent.content.decode("ascii"))
        self.forms.append({key: values[0] for key, values in form.items()})
        self.started.set()
        if self.gate is not None:
            await self.gate.wait()
        self.answered.append(str(sent.url))
        number = len(self.forms)
        if self.forms[-1].get("refresh_token") in self.turned_down:
            return httpx.Response(400, json={"error": "invalid_grant"})
        if self.answers:
            return self.answers.pop(0)(number)
        return granted(number)


class FlakySecrets(FakeSecrets):
    """A store whose next reads and writes fail, as a locked Keychain's would.

    A locked Keychain gives `needs_user`, as a missing item does, and
    `failing_kind` can name another kind. A name in `unreadable` fails at
    every read. `hold`, when set, keeps each `put` and `remove` waiting in
    its worker thread until it is set, and `in_put` or `in_remove` says
    one is waiting.
    """

    def __init__(self, values: dict[str, str]) -> None:
        super().__init__(values)
        self.failing_gets = 0
        self.failing_puts = 0
        self.failing_removes = 0
        self.unreadable: set[str] = set()
        self.failing_kind: FailureKind = "needs_user"
        self.puts = 0
        self.hold: threading.Event | None = None
        self.in_put = threading.Event()
        self.in_remove = threading.Event()

    def get(self, name: str) -> Secret | Failure:
        if name in self.unreadable:
            return self._locked()
        if self.failing_gets:
            self.failing_gets -= 1
            return self._locked()
        return super().get(name)

    def put(self, name: str, value: Secret) -> None | Failure:
        self.puts += 1
        if self.hold is not None:
            self.in_put.set()
            self.hold.wait(timeout=10)
        if self.failing_puts:
            self.failing_puts -= 1
            return self._locked()
        return super().put(name, value)

    def remove(self, name: str) -> None | Failure:
        if self.hold is not None:
            self.in_remove.set()
            self.hold.wait(timeout=10)
        if self.failing_removes:
            self.failing_removes -= 1
            return self._locked()
        return super().remove(name)

    def _locked(self) -> Failure:
        return Failure(self.failing_kind, "none", "The made-up store is locked.", "x")


class ThreadsCounted(asyncio.SelectorEventLoop):
    """An event loop that counts the work it gave to threads that is not yet done.

    The count goes down in the loop, in the same turn as the task that
    awaits the work is woken, so a count of zero never comes before the
    work's result has reached the loop. Work whose wait is cancelled is
    done at the cancel, though its thread may still run.
    """

    def __init__(self) -> None:
        super().__init__()
        self.in_threads = 0

    def run_in_executor[T, *Ts](
        self, executor: Executor | None, func: Callable[[*Ts], T], *args: *Ts
    ) -> asyncio.Future[T]:
        given = super().run_in_executor(executor, func, *args)
        self.in_threads += 1
        given.add_done_callback(self._back)
        return given

    def _back(self, _: asyncio.Future[Any]) -> None:
        self.in_threads -= 1


class YieldingClock(FakeClock):
    """A fake clock whose sleep lets other tasks run, as a real one does.

    On a loop that counts its threads, time passes only once the work it
    gave them is done. A real sleep of a tenth of a second gives a thread
    that reads the store all the time it needs, however busy the machine.
    """

    async def sleep(self, seconds: float) -> None:
        loop = asyncio.get_running_loop()
        while isinstance(loop, ThreadsCounted) and loop.in_threads:
            await asyncio.sleep(0.001)
        await super().sleep(seconds)
        await asyncio.sleep(0)


class StandingClock(YieldingClock):
    """A fake clock no sleep moves, for a wait on work done in real time.

    The store is read in a worker thread. On a busy machine that takes
    longer than the few turns of the loop a fake minute passes in, so a wait
    measured on a moving fake clock would give up on a process that works.
    """

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        await asyncio.sleep(0.001)


class World:
    """One store and one token endpoint, which every broker of a test shares."""

    def __init__(self, tmp_path: Path, item: OAuthItem | StaticItem | None) -> None:
        values: dict[str, str] = {}
        self.secrets = FlakySecrets(values)
        self.store_item("notes", item)
        self.endpoint = TokenEndpoint()
        self.clock = YieldingClock()
        self.lock_folder = str(tmp_path / "connectors")
        self.told: list[Secret] = []

    def store_item(self, server: str, item: OAuthItem | StaticItem | None) -> None:
        if item is None:
            self.secrets.saved.pop(item_name(server), None)
            return
        value = encoded(server, item)
        assert isinstance(value, Secret)
        self.secrets.saved[item_name(server)] = value

    def broker(self, servers: dict[str, ServerSignIn] | None = None) -> OAuthBroker:
        http = httpx.AsyncClient(transport=httpx.MockTransport(self.endpoint))
        return OAuthBroker(
            servers or {"notes": ServerSignIn(HTTP, SIGN_IN)},
            self.secrets,
            self.clock,
            http,
            self.lock_folder,
            self.told.append,
        )

    def later(self, seconds: float) -> datetime:
        return self.clock.now() + timedelta(seconds=seconds)

    def run[T](self, work: Coroutine[Any, Any, T]) -> T:
        """Run `work` on a loop that counts its threads, so the clock waits on them.

        For a test where one broker waits on the lock while another holds it
        and reads or writes the store in a thread.
        """
        return asyncio.run(work, loop_factory=ThreadsCounted)
