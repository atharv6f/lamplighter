"""The promises of the model list port, checked on every adapter of it."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters import FakeModelList
from lamplighter.adapters.chatgpt.saved import as_item
from lamplighter.adapters.openai_chat import ChatAccount
from lamplighter.ports import Failure, ModelList, OfferedModel, Secret
from tests.chatgpt.world import World, sign_in

GOOD = "made-up-good-key"
BAD = "made-up-bad-key"
ADDRESS = "https://models.example.com/v1"
MODELS = (OfferedModel("made-up-large", 64_000), OfferedModel("made-up-small", None))
WIRE = [
    {"id": "made-up-large", "max_model_len": 64_000},
    {"id": "made-up-small", "object": "model"},
    {"id": "made-up-large", "max_model_len": 1},
]


@dataclass(frozen=True)
class Kind:
    """How to build one kind of list: at an account that is there, and one away.

    `good` and `bad` are a key it takes and one it refuses, and `models` is
    what the good one gets.
    """

    there: Callable[[], ModelList]
    away: Callable[[], ModelList]
    good: str = GOOD
    bad: str = BAD
    models: tuple[OfferedModel, ...] = MODELS


def account(answers: Callable[[httpx.Request], httpx.Response]) -> ChatAccount:
    """Give an account whose every request `answers` answers."""
    http = httpx.AsyncClient(transport=httpx.MockTransport(answers))
    return ChatAccount("Made up", ADDRESS, http)


def answer(request: httpx.Request) -> httpx.Response:
    """Give the list to the good key at its own address, and a 401 to any other."""
    if (request.method, str(request.url)) != ("GET", f"{ADDRESS}/models"):
        return httpx.Response(404)
    good = request.headers.get("authorization") == f"Bearer {GOOD}"
    return httpx.Response(200 if good else 401, json={"data": WIRE} if good else {})


def gone(request: httpx.Request) -> httpx.Response:
    """Drop the connection, as an account that cannot be reached."""
    raise httpx.ConnectError(f"made up: no way to {request.url}")


def _fake_away() -> ModelList:
    listed = FakeModelList(GOOD, MODELS)
    listed.away = True
    return listed


def _plan_away() -> ModelList:
    world = World(Path("/made-up"), sign_in(0))
    world.openai.away = True
    return world.plan()


KINDS = {
    "chat completions": Kind(lambda: account(answer), lambda: account(gone)),
    "chatgpt": Kind(
        World(Path("/made-up"), sign_in(0)).plan,
        _plan_away,
        good=as_item(sign_in(0)).reveal(),
        bad=as_item(sign_in(9)).reveal(),
        models=(
            OfferedModel("made-up-large", None, "Made-up Large", True),
            OfferedModel("made-up-small", None, None, False),
        ),
    ),
    "fake": Kind(lambda: FakeModelList(GOOD, MODELS), _fake_away),
}


@pytest.fixture(params=KINDS.values(), ids=list(KINDS))
def kind(request: pytest.FixtureRequest) -> Kind:
    return request.param


def offered(listed: ModelList, key: str) -> tuple[OfferedModel, ...] | Failure:
    return asyncio.run(listed.offered(Secret("made_up", key)))


def test_a_good_key_gets_each_model_once_in_order(kind: Kind) -> None:
    assert offered(kind.there(), kind.good) == kind.models


def test_a_bad_key_is_refused_and_not_shown(kind: Kind) -> None:
    refused = offered(kind.there(), kind.bad)
    assert isinstance(refused, Failure) and refused.kind == "needs_user"
    assert kind.bad not in repr(refused)


def test_an_account_that_is_away_gives_no_list(kind: Kind) -> None:
    unknown = offered(kind.away(), kind.good)
    assert isinstance(unknown, Failure) and unknown.kind == "unavailable"
    assert kind.good not in repr(unknown)


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (200, b"<html>"),
        (200, b'{"data": []}'),
        (200, b'{"data": ["a"]}'),
        (404, b'{"data": [{"id": "a"}]}'),
    ],
    ids=["a page", "no models", "not the form", "not found"],
)
def test_an_answer_that_is_no_list_is_not_known(status: int, body: bytes) -> None:
    unknown = offered(account(lambda _: httpx.Response(status, content=body)), GOOD)
    assert isinstance(unknown, Failure) and unknown.kind == "unavailable"


def test_an_account_that_never_answers_is_given_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("lamplighter.adapters.openai_chat.account._WAIT_S", 0.01)

    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.Event().wait()
        raise AssertionError(request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(hang))
    unknown = offered(ChatAccount("Made up", ADDRESS, http), GOOD)
    assert isinstance(unknown, Failure) and unknown.kind == "unavailable"
