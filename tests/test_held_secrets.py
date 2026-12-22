"""The service's secrets are held, so a new one is taken up where it is read."""

import asyncio
import dataclasses
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.heartbeat_ping import PING_NAME
from lamplighter.app import main as main_module
from lamplighter.app.config import load_config
from lamplighter.app.main import service_parts
from lamplighter.app.model_keys import held_keys
from lamplighter.app.model_set import ModelSet
from lamplighter.app.service import ServiceParts
from lamplighter.ports import Secret
from tests.fake_clock import FakeClock
from tests.no_reader import no_reader
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import SETTINGS, place_of, service_config

# Made up: never a real key.
MADE_UP_KEY = Secret("anthropic", "made-up-key-0000")
MADE_UP_PING = Secret(
    PING_NAME, "https://hc-ping.com/0b5c7d3e-made-up0-ping-urlforatest1"
)


def _built(folder: Path, key: Secret | None) -> tuple[ServiceParts, list[str]]:
    config = service_config(folder)
    secrets = FakeSecrets({})
    parts = service_parts(
        config,
        place_of(config),
        held_keys(key),
        secrets,
        None,
        None,
        NO_SECRETS,
        FakeClock(),
        no_reader,
    )
    hosted = [
        entry.name for entry in load_config(SETTINGS).models if entry.local is None
    ]
    assert hosted, "the settings name a hosted model"
    return parts, hosted


def test_models_built_with_no_key_are_there_once_it_is_put(tmp_path: Path) -> None:
    parts, hosted = _built(tmp_path, None)
    models = parts.models(load_config(SETTINGS))
    assert not set(hosted) & set(models.clients)
    assert len(models.clients) == len(list(models.clients)) == len(models.health)
    parts.held.keys["anthropic"].put(MADE_UP_KEY)
    assert set(hosted) <= set(models.clients)
    asyncio.run(_closed(models))


def test_a_key_taken_out_strikes_its_models_and_breaks_no_run(tmp_path: Path) -> None:
    parts, hosted = _built(tmp_path, MADE_UP_KEY)
    models = parts.models(load_config(SETTINGS))
    assert set(hosted) <= set(models.clients)
    parts.held.keys["anthropic"].put(None)
    assert not set(hosted) & set(models.clients)
    # A run that chose one just before still finds its client.
    assert models.clients[hosted[0]].profile.adapter == "anthropic"
    assert "a model of no settings" not in models.clients
    asyncio.run(_closed(models))


def test_each_provider_has_a_key_of_its_own(tmp_path: Path) -> None:
    parts, _ = _built(tmp_path, MADE_UP_KEY)
    settings = load_config(SETTINGS)
    here = [entry for entry in settings.models if entry.local is not None]
    [paid] = [entry for entry in settings.models if entry.local is None]
    profile = dataclasses.replace(paid.profile, adapter="openai", cache_hints=0)
    other = dataclasses.replace(paid, name="other", profile=profile)
    models = parts.models(dataclasses.replace(settings, models=(*here, paid, other)))
    assert paid.name in models.clients
    assert "other" not in models.clients
    parts.held.keys["openai"].put(Secret("openai", "made-up-key-0003"))
    assert models.clients["other"].profile.adapter == "openai"
    assert "other" in models.clients
    parts.held.keys["anthropic"].put(None)
    assert paid.name not in models.clients
    assert "other" in models.clients
    asyncio.run(_closed(models))


def test_the_service_holds_what_it_was_built_with(tmp_path: Path) -> None:
    parts, _ = _built(tmp_path, MADE_UP_KEY)
    assert parts.held.keys["anthropic"].get() == MADE_UP_KEY
    assert parts.held.bot_token.get() is None
    assert parts.held.ping_url.get() is None
    assert parts.redaction is NO_SECRETS


def test_the_models_and_the_ping_read_the_held_secrets_at_each_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys: list[Callable[[], Secret | None]] = []
    urls: list[Callable[[], Secret | None]] = []

    def model(
        profile: object, key: Callable[[], Secret | None], *rest: object
    ) -> object:
        keys.append(key)
        return object()

    def ping(url: Callable[[], Secret | None]) -> object:
        urls.append(url)
        return object()

    monkeypatch.setattr(main_module, "AnthropicModel", model)
    monkeypatch.setattr(main_module, "HeartbeatPing", ping)
    config = service_config(tmp_path)
    parts = service_parts(
        config,
        place_of(config),
        held_keys(MADE_UP_KEY),
        FakeSecrets({}),
        None,
        MADE_UP_PING,
        NO_SECRETS,
        FakeClock(),
        no_reader,
    )
    asyncio.run(_closed(parts.models(load_config(SETTINGS))))
    assert keys and urls
    new_key = Secret("anthropic", "made-up-new-key-0001")
    new_url = Secret(PING_NAME, "https://hc-ping.com/made-up-new-ping-url-0002")
    parts.held.keys["anthropic"].put(new_key)
    parts.held.ping_url.put(new_url)
    assert all(key() is new_key for key in keys)
    assert [url() for url in urls] == [new_url]


async def _closed(models: ModelSet) -> None:
    await models.close()
