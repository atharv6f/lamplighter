"""A made-up OpenAI for the tests of a ChatGPT plan: its sign-in, tokens and models."""

import asyncio
import base64
import json
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit

import httpx

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.chatgpt import ChatGptPlan, PlanParts
from lamplighter.adapters.chatgpt.saved import App, PlanSignIn, app_as_item, as_item
from lamplighter.core import Held
from lamplighter.ports import Clock, Secret, SecretStore
from tests.fake_clock import START, FakeClock

AUTHORIZE = "https://auth.openai.com/api/accounts/authorize"
TOKENS = "https://auth.openai.com/api/accounts/oauth/token"
ABOUT = "https://auth.openai.com/.well-known/openid-configuration"
REVOKE = "https://auth.openai.com/api/accounts/oauth/revoke"
MODELS = "https://api.openai.com/v1/models"
CLIENT = "oaiapp_made_up"
HOST = "urn:uuid:00000000-0000-4000-8000-000000000001"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
LISTED: list[dict[str, Any]] = [
    {"slug": "made-up-large", "display_name": "Made-up Large", "visibility": "list"},
    {"slug": "made-up-review", "display_name": "Review", "visibility": "hide"},
    {"slug": "made-up-small", "visibility": "list", "input_modalities": ["text"]},
    {"slug": "made-up-large", "display_name": "Again", "visibility": "list"},
]


def id_token(**claims: Any) -> str:
    """Write an ID token that says `claims`, with no signature that could be good."""
    middle = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=")
    return f"made-up.{middle.decode()}.made-up"


class OpenAi:
    """Answers as OpenAI's sign-in and its list of models do.

    A refresh token is good for one use, and `live` holds the ones that are.
    `taken` holds the access tokens that open the list. `answers` are given
    to the next requests for tokens, in order, before the usual ones.
    """

    def __init__(self) -> None:
        self.live = {"made-up-refresh-0"}
        self.taken = {"made-up-access-0"}
        self.count = 0
        self.forms: list[dict[str, str]] = []
        self.asked: list[str] = []
        self.answers: list[httpx.Response] = []
        self.away = False
        self.gate: asyncio.Event | None = None
        self.claims: dict[str, Any] = {}
        self.scope = SCOPES
        self.nonce = ""
        self.models: httpx.Response | None = None
        self.revoke_at: str | None = REVOKE

    async def __call__(self, sent: httpx.Request) -> httpx.Response:
        url = str(sent.url)
        self.asked.append(url)
        if self.away:
            raise httpx.ConnectError("made up: no way there")
        if url == TOKENS:
            if self.gate is not None:
                await self.gate.wait()
            return self._tokens(sent)
        if url == ABOUT:
            return httpx.Response(200, json={"revocation_endpoint": self.revoke_at})
        if url == REVOKE:
            self.forms.append(_form(sent))
            self.live.discard(self.forms[-1]["token"])
            return httpx.Response(200)
        if url == MODELS:
            return self._listed(sent)
        return httpx.Response(404)

    def _tokens(self, sent: httpx.Request) -> httpx.Response:
        form = _form(sent)
        self.forms.append(form)
        if self.answers:
            return self.answers.pop(0)
        if form["grant_type"] == "refresh_token":
            if form["refresh_token"] not in self.live:
                return httpx.Response(400, json={"error": "refresh_token_reused"})
            self.live.discard(form["refresh_token"])
        self.count += 1
        access = f"made-up-access-{self.count}"
        refresh = f"made-up-refresh-{self.count}"
        self.live.add(refresh)
        self.taken.add(access)
        claims = {
            "iss": "https://auth.openai.com",
            "aud": form["client_id"],
            "nonce": self.nonce,
            "exp": int(START.timestamp()) + 600,
            **self.claims,
        }
        answer = {
            "access_token": access,
            "refresh_token": refresh,
            "expires_in": 3_600,
            "scope": self.scope,
            "id_token": id_token(**claims),
        }
        return httpx.Response(200, json=answer)

    def _listed(self, sent: httpx.Request) -> httpx.Response:
        token = sent.headers.get("authorization", "").removeprefix("Bearer ")
        if token not in self.taken:
            return httpx.Response(401, json={})
        return self.models or httpx.Response(200, json={"models": LISTED})


def _form(sent: httpx.Request) -> dict[str, str]:
    return {name: each[0] for name, each in parse_qs(sent.content.decode()).items()}


class Browser:
    """Opens the address of a sign-in, and brings back what OpenAI would.

    `changes` replaces values of the answer, and one that is None is left out.
    """

    def __init__(self, openai: OpenAi) -> None:
        self.opened: list[dict[str, str]] = []
        self.addresses: list[str] = []
        self.changes: dict[str, str | None] = {}
        self.more = ""
        self._openai = openai
        self._tasks: list[asyncio.Task[None]] = []

    def __call__(self, url: str) -> None:
        asked = dict(parse_qsl(urlsplit(url).query))
        self.addresses.append(url)
        self.opened.append(asked)
        self._openai.nonce = asked["nonce"]
        given = {"code": "made-up-code", "state": asked["state"], "client_id": CLIENT}
        both = {**given, **self.changes}
        values = {name: each for name, each in both.items() if each is not None}
        path = f"{urlencode(values)}{self.more}"
        self._tasks.append(asyncio.ensure_future(_back(asked["redirect_uri"], path)))


async def _back(redirect: str, query: str) -> None:
    where = urlsplit(redirect)
    reader, writer = await asyncio.open_connection(where.hostname, where.port)
    writer.write(f"GET {where.path}?{query} HTTP/1.1\r\n\r\n".encode())
    await writer.drain()
    await reader.read()
    writer.close()


def made_up_bytes() -> Any:
    """Give what makes bytes for a test, other ones at each call."""
    draws = iter(range(1, 200))

    def entropy(size: int) -> bytes:
        first = next(draws)
        return bytes((first + place) % 256 for place in range(size))

    return entropy


def sign_in(number: int, minutes: float = 60) -> PlanSignIn:
    """Give the n-th tokens, whose access token is good for `minutes` more."""
    return PlanSignIn(
        refresh=Secret("chatgpt_refresh", f"made-up-refresh-{number}"),
        access=Secret("chatgpt_access", f"made-up-access-{number}"),
        runs_out=START + timedelta(minutes=minutes),
    )


def registered() -> Secret:
    """Give the app's registration as the Keychain has it."""
    return app_as_item(App(HOST, CLIENT))


@dataclass
class World:
    """A plan on a made-up OpenAI and a made-up Keychain, signed in with `first`."""

    folder: Path
    first: PlanSignIn | None = None
    openai: OpenAi = field(default_factory=OpenAi)
    clock: Clock = field(default_factory=FakeClock)
    store: FakeSecrets = field(default_factory=lambda: FakeSecrets({}))
    told: list[str] = field(default_factory=list[str])

    def __post_init__(self) -> None:
        self.held: Held[Secret | None] = Held(None)
        if self.first is not None:
            item = as_item(self.first)
            self.store.put("chatgpt", item)
            self.store.put("chatgpt_app", registered())
            self.held.put(item)

    def http(self) -> httpx.AsyncClient:
        """Give a client whose every request the made-up OpenAI answers."""
        transport = httpx.MockTransport(self.openai)
        return httpx.AsyncClient(transport=transport, trust_env=False)

    def plan(self, store: SecretStore | None = None) -> ChatGptPlan:
        """Build a plan, as one process of yours has it."""
        return ChatGptPlan(
            PlanParts(
                held=self.held.get,
                hold=self.held.put,
                store=store or self.store,
                http=self.http(),
                clock=self.clock,
                lock_folder=str(self.folder / "locks"),
                on_new_secret=lambda secret: self.told.append(secret.reveal()),
                entropy=made_up_bytes(),
            )
        )

    def saved(self) -> str:
        """Give the sign-in in the Keychain, as text."""
        found = self.store.get("chatgpt")
        assert isinstance(found, Secret), found
        return found.reveal()
