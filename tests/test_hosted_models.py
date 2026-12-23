"""Where each hosted model is called, and with whose key, as `main` builds them."""

import asyncio
import dataclasses
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

import lamplighter.app.main as main_module
from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.openai_chat import GOOGLE
from lamplighter.app.accounts import Account
from lamplighter.app.config import load_config
from lamplighter.app.main import guarded_keys, hosted_clients, key_checks
from lamplighter.app.model_keys import ModelKeys, held_keys
from lamplighter.app.model_settings import PROVIDERS
from lamplighter.ports import (
    ErrorEvent,
    Message,
    ModelClient,
    ModelRequest,
    Secret,
    TextPart,
)
from tests.fake_clock import FakeClock
from tests.openai_chat.hosted_server import profile_for
from tests.service_kit import SETTINGS

OWN = Account(
    "at_models_example_com", "models.example.com", "https://models.example.com/v1"
)
TOKEN = "made-up-access-token-0001"
CHAT = "/chat/completions"
ASKED = ModelRequest(
    system=(),
    messages=(Message("user", (TextPart("Hello."),)),),
    tools=(),
    max_output=100,
    cache_hints=(),
    deadline_ms=1_000,
    retries=0,
)
type Seen = list[tuple[str, str | None]]


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> Seen:
    """Give each address called, with the key it was called with."""
    called: Seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        given = request.headers.get("authorization") or request.headers.get("x-api-key")
        called.append((str(request.url), given))
        return httpx.Response(401, json={})

    build: Callable[..., httpx.AsyncClient] = httpx.AsyncClient

    def client(**given: object) -> httpx.AsyncClient:
        # Your shell's proxy settings must never carry a key.
        assert given == {"trust_env": False}
        return build(transport=httpx.MockTransport(answer))

    monkeypatch.setattr(main_module.httpx, "AsyncClient", client)
    return called


def key_of(name: str) -> str:
    return f"made-up-key-of-{name}"


def keys_for(*names: str, **addresses: str) -> ModelKeys:
    given = [Secret(name, key_of(name)) for name in (*names, *addresses)]
    return held_keys(*given, addresses=addresses)


def signed_in() -> ModelKeys:
    """Give the keys of someone signed in to ChatGPT, with a token good for years."""
    item = f"4102444800|{TOKEN}|made-up-refresh-token-0001"
    return held_keys(Secret("chatgpt", item))


def built(name: str, keys: ModelKeys) -> ModelClient:
    profile = dataclasses.replace(profile_for(GOOGLE), adapter=name)
    return hosted_clients(FakeClock(), load_config(SETTINGS).store).client(
        profile, keys
    )


def asked(client: ModelClient) -> ErrorEvent:
    """Ask the model, and give how it ended."""

    async def last() -> object:
        return [event async for event in client.stream(ASKED)][-1]

    ended = asyncio.run(last())
    assert isinstance(ended, ErrorEvent)
    return ended


@pytest.mark.parametrize(
    ("name", "address"),
    [
        ("anthropic", "https://api.anthropic.com/v1/messages"),
        ("openai", "https://api.openai.com/v1/responses"),
        ("openrouter", "https://openrouter.ai/api/v1/responses"),
        (
            "google",
            f"https://generativelanguage.googleapis.com/v1beta/openai{CHAT}",
        ),
        ("deepseek", f"https://api.deepseek.com{CHAT}"),
        (OWN.name, f"{OWN.address}{CHAT}"),
    ],
)
def test_a_model_is_called_at_its_provider_with_that_ones_key(
    seen: Seen, name: str, address: str
) -> None:
    added = {"deepseek": "https://api.deepseek.com", OWN.name: OWN.address}
    asked(built(name, keys_for(*PROVIDERS, **added)))
    [(called, given)] = seen
    assert called == address
    assert given is not None and given.removeprefix("Bearer ") == key_of(name)


def test_an_account_that_moves_is_called_where_it_is_now(seen: Seen) -> None:
    keys = keys_for(**{OWN.name: OWN.address})
    client = built(OWN.name, keys)
    keys.addresses[OWN.name] = "https://models.example.com/v2"
    asked(client)
    assert seen[0][0] == f"https://models.example.com/v2{CHAT}"


def test_an_account_you_took_out_is_not_called(seen: Seen) -> None:
    keys = keys_for(**{OWN.name: OWN.address})
    client = built(OWN.name, keys)
    keys.addresses.clear()
    assert asked(client).failure.kind == "needs_user"
    assert seen == []


@pytest.mark.parametrize("name", [name for name in PROVIDERS if name != "chatgpt"])
def test_each_providers_key_is_checked_at_that_provider(seen: Seen, name: str) -> None:
    key = Secret(name, key_of(name))
    refused = asyncio.run(key_checks(None).by_provider[name].check(key))
    assert refused is not None and refused.kind == "needs_user"
    hosts = {
        "anthropic": "api.anthropic.com",
        "openai": "api.openai.com",
        "google": "generativelanguage.googleapis.com",
        "openrouter": "openrouter.ai",
    }
    assert {httpx.URL(at).host for at, _ in seen} == {hosts[name]}


def test_a_model_of_your_plan_is_called_with_its_token(
    seen: Seen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    keys = signed_in()
    guarded_keys(keys, FakeSecrets({}))
    asked(built("chatgpt", keys))
    assert seen == [("https://api.openai.com/v1/responses", f"Bearer {TOKEN}")]


def test_a_newer_sign_in_in_the_keychain_is_taken_up_when_the_held_one_is_over(
    seen: Seen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    keys = held_keys(Secret("chatgpt", "0|made-up-old-token|made-up-old-refresh"))
    newer = signed_in()["chatgpt"].get()
    assert newer is not None
    keychain = FakeSecrets({})
    keychain.put("chatgpt", newer)
    guarded_keys(keys, keychain)
    asked(built("chatgpt", keys))
    assert [given for _, given in seen] == [f"Bearer {TOKEN}"]
    assert keys["chatgpt"].get() is newer


def test_a_model_of_a_plan_with_no_sign_in_is_not_called(seen: Seen) -> None:
    assert asked(built("chatgpt", held_keys())).failure.kind == "needs_user"
    assert seen == []


def test_the_sign_in_to_your_plan_is_checked_by_the_plan_itself(seen: Seen) -> None:
    keys = signed_in()
    guarded_keys(keys, FakeSecrets({}))
    item = keys["chatgpt"].get()
    assert item is not None
    asyncio.run(key_checks(keys.plan).by_provider["chatgpt"].check(item))
    assert seen == [("https://api.openai.com/v1/models", f"Bearer {TOKEN}")]


def test_each_token_of_the_sign_in_is_scrubbed_not_only_the_two_as_one() -> None:
    keys = signed_in()
    scrub = guarded_keys(keys, FakeSecrets({}), Secret("telegram", key_of("bot")))
    for text in (TOKEN, "made-up-refresh-token-0001", key_of("bot")):
        assert text not in scrub.text("event log", f"It said {text}.")


def test_an_accounts_key_is_checked_where_the_account_is(seen: Seen) -> None:
    check = key_checks(None).at_account(OWN)
    asyncio.run(check.check(Secret(OWN.name, key_of(OWN.name))))
    assert seen and all(at.startswith(OWN.address) for at, _ in seen)
