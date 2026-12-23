"""The promises of the key check port, checked on every adapter that implements it."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters import FakeKeyCheck
from lamplighter.adapters.anthropic import AnthropicKeyCheck
from lamplighter.adapters.chatgpt.saved import as_item
from lamplighter.adapters.openai_chat import GOOGLE_ADDRESS, ChatAccount
from lamplighter.adapters.responses import (
    OPENAI,
    OPENROUTER,
    Provider,
    ResponsesKeyCheck,
)
from lamplighter.ports import Failure, KeyCheck, Secret
from tests.chatgpt.world import World, sign_in

GOOD = "made-up-good-key"
BAD = "made-up-bad-key"
PAGES = {
    "anthropic": "https://api.anthropic.com/v1/models",
    "openai": "https://api.openai.com/v1/models",
    "openrouter": "https://openrouter.ai/api/v1/key",
}


@dataclass(frozen=True)
class Kind:
    """How to build one kind of check: at a provider that is there, and one away.

    `good` and `bad` are a key it takes and one it refuses.
    """

    there: Callable[[], KeyCheck]
    away: Callable[[], KeyCheck]
    good: str = GOOD
    bad: str = BAD


def answer(request: httpx.Request) -> httpx.Response:
    """Answer as a provider does: its page to the good key, and a 401 to any other."""
    if str(request.url) not in PAGES.values():
        return httpx.Response(404)
    given = request.headers.get("x-api-key") or request.headers.get("authorization")
    good = given in (GOOD, f"Bearer {GOOD}")
    return httpx.Response(200 if good else 401, json={})


def gone(request: httpx.Request) -> httpx.Response:
    """Drop the connection, as a provider that cannot be reached."""
    raise httpx.ConnectError(f"made up: no way to {request.url}")


def client(answers: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    """Give an HTTP client whose every request `answers` answers."""
    return httpx.AsyncClient(transport=httpx.MockTransport(answers))


def at(provider: Provider) -> Kind:
    """Give the checks of one provider of the Responses API."""
    return Kind(
        lambda: ResponsesKeyCheck(provider, client(answer)),
        lambda: ResponsesKeyCheck(provider, client(gone)),
    )


def chat_answer(request: httpx.Request) -> httpx.Response:
    """Answer as a chat completions provider: a good key is told of no such model."""
    if (request.method, request.url.path[-17:]) != ("POST", "/chat/completions"):
        # Its list of models is open to anyone.
        return httpx.Response(200, json={"data": []})
    good = request.headers.get("authorization") == f"Bearer {GOOD}"
    return httpx.Response(404 if good else 401, json={})


def _fake_away() -> KeyCheck:
    check = FakeKeyCheck([GOOD])
    check.away = True
    return check


def _plan_away() -> KeyCheck:
    world = World(Path("/made-up"), sign_in(0))
    world.openai.away = True
    return world.plan()


KINDS = {
    "anthropic": Kind(
        lambda: AnthropicKeyCheck(client(answer)),
        lambda: AnthropicKeyCheck(client(gone)),
    ),
    "openai": at(OPENAI),
    "openrouter": at(OPENROUTER),
    "google": Kind(
        lambda: ChatAccount("Google", GOOGLE_ADDRESS, client(chat_answer)),
        lambda: ChatAccount("Google", GOOGLE_ADDRESS, client(gone)),
    ),
    "chatgpt": Kind(
        World(Path("/made-up"), sign_in(0)).plan,
        _plan_away,
        good=as_item(sign_in(0)).reveal(),
        bad=as_item(sign_in(9)).reveal(),
    ),
    "fake": Kind(lambda: FakeKeyCheck([GOOD]), _fake_away),
}


@pytest.fixture(params=KINDS.values(), ids=list(KINDS))
def kind(request: pytest.FixtureRequest) -> Kind:
    return request.param


def checked(check: KeyCheck, key: str) -> Failure | None:
    return asyncio.run(check.check(Secret("made-up", key)))


def test_a_good_key_is_taken(kind: Kind) -> None:
    assert checked(kind.there(), kind.good) is None


def test_a_bad_key_is_refused_and_not_shown(kind: Kind) -> None:
    refused = checked(kind.there(), kind.bad)
    assert refused is not None and refused.kind == "needs_user"
    assert kind.bad not in repr(refused)


def test_a_provider_that_is_away_says_nothing_of_the_key(kind: Kind) -> None:
    unknown = checked(kind.away(), kind.good)
    assert unknown is not None and unknown.kind == "unavailable"
    assert kind.good not in repr(unknown)


@pytest.mark.parametrize(
    ("status", "body"),
    [(403, b""), (429, b""), (500, b""), (302, b""), (401, b"Missing scopes: x")],
)
def test_any_other_answer_says_nothing_of_the_key(status: int, body: bytes) -> None:
    http = client(lambda _: httpx.Response(status, content=body))
    unknown = checked(ResponsesKeyCheck(OPENAI, http), GOOD)
    assert unknown is not None and unknown.kind == "unavailable"


def test_a_provider_that_never_answers_is_given_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("lamplighter.adapters.key_ask._WAIT_S", 0.01)

    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.Event().wait()
        raise AssertionError(request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(hang))
    unknown = checked(ResponsesKeyCheck(OPENAI, http), GOOD)
    assert unknown is not None and unknown.kind == "unavailable"
