"""A model on a server you run yourself, from the settings to its client."""

import asyncio
import dataclasses
import re
from pathlib import Path

import pytest

from lamplighter.adapters.ollama import OllamaModel
from lamplighter.adapters.openai_chat import LmStudioModel, OpenAIChatModel
from lamplighter.app.config import Config, load_config, read_place
from lamplighter.app.config_record import (
    config_from_record,
    config_record,
    refused_config,
)
from lamplighter.app.main import models_with_keys
from lamplighter.app.model_keys import held_keys, provider_needed
from lamplighter.app.model_settings import YourServer
from lamplighter.app.models_command import entry_field
from lamplighter.app.service_commands import local_model
from lamplighter.app.shut_ports import ports_named
from lamplighter.core import Prices
from lamplighter.ports import ServerKind, config_record_id
from tests.config_kit import settings_file
from tests.fake_clock import FakeClock
from tests.settings_text import GOOD

COMMON = """
[[models]]
name = "yours"
model = "made-up:30b"
window = 32_768
max_output = 8_000
tool_calls = true
cache_hints = 0
count_error_permille = 100
concurrent_requests = 1
"""
OLLAMA = COMMON + 'adapter = "ollama"\nbase_url = "http://127.0.0.1:11434"\n'
LM_STUDIO = (
    COMMON
    + 'adapter = "openai_chat"\napp = "lm_studio"\nbase_url = "http://127.0.0.1:1234"\n'
)
LLAMA_CPP = LM_STUDIO.replace("lm_studio", "llama_cpp").replace("1234", "8080")


def settings_with(model: str) -> str:
    """Give the settings with `model` as the one an ordinary run starts on."""
    at = GOOD.index("[[routes]]")
    routes = GOOD[at:].replace('models = ["frontier"]', 'models = ["yours"]', 1)
    return GOOD[:at] + model.lstrip() + "\n" + routes


def loaded(folder: Path, model: str) -> Config:
    return load_config(settings_file(folder, settings_with(model)))


EACH = pytest.mark.parametrize(
    ("model", "kind", "port", "client"),
    [
        (OLLAMA, "ollama", 11434, OllamaModel),
        (LM_STUDIO, "lm_studio", 1234, LmStudioModel),
        (LLAMA_CPP, "llama_cpp", 8080, OpenAIChatModel),
    ],
)


@EACH
def test_each_kind_is_read_and_gets_its_own_client(
    tmp_path: Path, model: str, kind: ServerKind, port: int, client: type
) -> None:
    config = loaded(tmp_path, model)
    entry = config.default_model()
    assert entry.yours == YourServer(kind, f"http://127.0.0.1:{port}")
    assert entry.local is None and entry.prices is None
    # It runs on this Mac: it costs nothing, and needs nobody's key.
    assert entry.profile.stays_on_mac
    assert entry.named().prices == Prices(0, 0, 0, 0)
    assert provider_needed(config) is None
    models = models_with_keys(config, held_keys(), FakeClock())
    assert type(models.clients["yours"]) is client
    # The client is what says whether it can be asked now.
    assert models.health == {"yours": models.clients["yours"]}

    async def close() -> None:
        await models.close()

    asyncio.run(close())


@EACH
def test_its_port_is_shut_to_what_a_run_starts(
    tmp_path: Path, model: str, kind: ServerKind, port: int, client: type
) -> None:
    assert port in ports_named(loaded(tmp_path, model), None)


@EACH
def test_a_stored_config_says_its_kind_and_not_its_address(
    tmp_path: Path, model: str, kind: ServerKind, port: int, client: type
) -> None:
    settings = settings_file(tmp_path, settings_with(model))
    config = load_config(settings)
    record = config_record(config)
    assert refused_config(record) is None
    assert str(port) not in str(record)
    again = config_from_record(record, read_place(settings))
    assert again == dataclasses.replace(config, stored_as=config_record_id(record))


def test_the_kind_changes_the_config_id(tmp_path: Path) -> None:
    ids = {
        config_record_id(config_record(loaded(tmp_path, model)))
        for model in (LM_STUDIO, LLAMA_CPP)
    }
    assert len(ids) == 2


@pytest.mark.parametrize(
    ("model", "message"),
    [
        (OLLAMA + 'app = "ollama"\n', "app is not a field of an ollama model"),
        (OLLAMA + 'server_dir = "~/lamplighter-models/a"\n', "server_dir is not a"),
        (OLLAMA + 'weights_dir = "~/lamplighter-models/a"\n', "weights_dir is not a"),
        (OLLAMA + 'count = "none"\n', "count is not a field"),
        (LM_STUDIO + 'count = "none"\n', "count is not a field"),
        (LM_STUDIO + "thinking_cap = 9\n", "thinking_cap is not a field"),
        (LM_STUDIO.replace("lm_studio", "ollama"), "app must be one of"),
        (LM_STUDIO.replace('"lm_studio"', "1"), "app must be one of"),
        (OLLAMA.replace("127.0.0.1", "192.168.1.9"), "base_url must be http"),
        (re.sub("base_url.*\n", "", OLLAMA), "base_url is missing"),
        (re.sub("base_url.*\n", "", LM_STUDIO), "base_url is missing"),
        (OLLAMA.replace("cache_hints = 0", "cache_hints = 1"), "cache_hints"),
    ],
)
def test_a_field_that_breaks_its_rule_is_refused(
    tmp_path: Path, model: str, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        loaded(tmp_path, model)


def test_the_models_command_gives_its_kind_and_its_address(tmp_path: Path) -> None:
    models = loaded(tmp_path, LM_STUDIO).models
    assert entry_field(models, "yours", "app") == "lm_studio"
    assert entry_field(models, "yours", "base_url") == "http://127.0.0.1:1234"


def test_the_service_installs_no_agent_for_a_server_you_run(tmp_path: Path) -> None:
    config = loaded(tmp_path, OLLAMA)
    answer = local_model(config, tmp_path / "s.toml", "yours", tmp_path)
    assert answer == "yours is on a model server you run yourself."
