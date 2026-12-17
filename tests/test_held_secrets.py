"""The service's secrets are held, so a new one is taken up where it is read."""

import asyncio
from pathlib import Path

from lamplighter.adapters import FakeSecrets
from lamplighter.app.config import load_config
from lamplighter.app.main import service_parts
from lamplighter.app.service import ServiceParts
from lamplighter.ports import Secret
from tests.fake_clock import FakeClock
from tests.no_reader import no_reader
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import SETTINGS, place_of, service_config

# Made up: never a real key.
MADE_UP_KEY = Secret("anthropic", "made-up-key-0000")


def _built(folder: Path, key: Secret | None) -> tuple[ServiceParts, list[str]]:
    config = service_config(folder)
    secrets = FakeSecrets({})
    parts = service_parts(
        config,
        place_of(config),
        key,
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


def _hosted_built(parts: ServiceParts, hosted: list[str]) -> bool:
    # The settings as written, whose hosted models call the Anthropic API.
    models = parts.models(load_config(SETTINGS))
    found = all(name in models.clients for name in hosted)

    async def close() -> None:
        await models.close()

    asyncio.run(close())
    return found


def test_a_key_put_in_its_holder_is_used_at_the_next_build(tmp_path: Path) -> None:
    parts, hosted = _built(tmp_path, None)
    assert not _hosted_built(parts, hosted)
    parts.held.key.put(MADE_UP_KEY)
    assert _hosted_built(parts, hosted)


def test_the_service_holds_what_it_was_built_with(tmp_path: Path) -> None:
    parts, _ = _built(tmp_path, MADE_UP_KEY)
    assert parts.held.key.get() == MADE_UP_KEY
    assert parts.held.bot_token.get() is None
    assert parts.held.ping_url.get() is None
    assert parts.redaction is NO_SECRETS
