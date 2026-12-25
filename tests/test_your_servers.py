"""A model you put on this Mac yourself, from the settings to its client."""

import asyncio
import dataclasses
import re
from pathlib import Path

import pytest

from lamplighter.adapters.ollama import OllamaModel
from lamplighter.adapters.openai_chat import FileModel, LmStudioModel, OpenAIChatModel
from lamplighter.app import main
from lamplighter.app.config import Config, load_config, read_place, servers_now
from lamplighter.app.config_record import (
    config_from_record,
    config_record,
    refused_config,
)
from lamplighter.app.file_server import FileServer, ServedFile
from lamplighter.app.main import models_with_keys
from lamplighter.app.model_keys import held_keys, provider_needed
from lamplighter.app.model_settings import YourServer
from lamplighter.app.models_command import entry_field
from lamplighter.app.service_commands import local_model
from lamplighter.app.shut_ports import ports_named
from lamplighter.core import Prices
from lamplighter.ports import Failure, ServerKind, config_record_id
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
FROM_FILE = COMMON + (
    'adapter = "openai_chat"\napp = "lamplighter"\nmodel_file = "/made up/a.gguf"\n'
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


def test_a_model_run_from_a_file_is_read_and_gets_its_own_client(
    tmp_path: Path,
) -> None:
    config = loaded(tmp_path, FROM_FILE)
    entry = config.default_model()
    assert entry.yours == YourServer("lamplighter", "", "/made up/a.gguf")
    assert entry.profile.stays_on_mac and entry.base_url is None
    models = models_with_keys(config, held_keys(), FakeClock())
    assert type(models.clients["yours"]) is FileModel
    # Nothing is started, and nothing is at a port another program must not
    # be let through to.
    ports = ports_named(config, None)
    assert ports == ports_named(loaded(tmp_path, OLLAMA), None) - {11434}
    down = asyncio.run(models.health["yours"].health())
    assert isinstance(down, Failure)


def test_a_stored_config_leaves_out_the_file_and_finds_it_again(
    tmp_path: Path,
) -> None:
    settings = settings_file(tmp_path, settings_with(FROM_FILE))
    config = load_config(settings)
    record = config_record(config)
    assert refused_config(record) is None
    assert "/made up/a.gguf" not in str(record)
    again = config_from_record(record, read_place(settings))
    assert again.default_model().yours == config.default_model().yours


def test_where_the_models_are_now_is_read_from_the_file_as_it_is(
    tmp_path: Path,
) -> None:
    settings = settings_file(tmp_path, settings_with(OLLAMA))
    assert servers_now(settings)["yours"].base_url == "http://127.0.0.1:11434"
    settings.write_text(settings.read_text().replace("11434", "11500"))
    assert servers_now(settings)["yours"].base_url == "http://127.0.0.1:11500"
    # A file you are part way through editing, and one that is gone.
    settings.write_text(settings.read_text().replace("127.0.0.1", "far"))
    assert servers_now(settings) == {}
    settings.write_text("not toml")
    assert servers_now(settings) == {}
    settings.unlink()
    assert servers_now(settings) == {}


def test_the_kind_changes_the_config_id(tmp_path: Path) -> None:
    ids = {
        config_record_id(config_record(loaded(tmp_path, model)))
        for model in (LM_STUDIO, LLAMA_CPP, FROM_FILE)
    }
    assert len(ids) == 3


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
        (LM_STUDIO + 'model_file = "/a.gguf"\n', "model_file is not a field"),
        (FROM_FILE + 'base_url = "http://127.0.0.1:1"\n', "base_url is not a field"),
        (re.sub("model_file.*\n", "", FROM_FILE), "model_file is missing"),
        (FROM_FILE.replace("/made up", "made up"), "must be the full path"),
        (FROM_FILE.replace("a.gguf", "a.bin"), "must be the full path"),
        (FROM_FILE.replace("a.gguf", "../a.gguf"), "must be the full path"),
        (FROM_FILE.replace("a.gguf", "\\na.gguf"), "must be the full path"),
        (FROM_FILE.replace('app = "lamplighter"\n', ""), "only for a model with app"),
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
    models = loaded(tmp_path, FROM_FILE).models
    assert entry_field(models, "yours", "app") == "lamplighter"
    assert entry_field(models, "yours", "model_file") == "/made up/a.gguf"


def test_the_service_installs_no_agent_for_a_server_you_run(tmp_path: Path) -> None:
    config = loaded(tmp_path, OLLAMA)
    answer = local_model(config, tmp_path / "s.toml", "yours", tmp_path)
    assert answer == "yours is run by an app of yours, or from a file when it is used."


@pytest.mark.parametrize("says", [True, False])
def test_a_model_file_sees_images_only_when_its_settings_say_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, says: bool
) -> None:
    # What a chat was told of its model must hold, whatever lies beside the file.
    model = tmp_path / "a.gguf"
    projector = tmp_path / "mmproj-a.gguf"
    given: list[ServedFile] = []

    class Seen(FileServer):
        def __init__(self) -> None:
            pass

        def ready(self, file: ServedFile) -> Failure | None:
            given.append(file)
            return None

    monkeypatch.setattr(main, "file_server", Seen)
    text = FROM_FILE.replace("/made up/a.gguf", str(model))
    config = loaded(tmp_path, text + f"images = {str(says).lower()}\n")
    models = models_with_keys(config, held_keys(), FakeClock())
    # A model can be chosen before it is downloaded, with what it sees with.
    for file in (model, projector):
        file.write_bytes(b"made up")

    async def ask() -> None:
        assert await models.health["yours"].health() is None
        await models.close()

    asyncio.run(ask())
    assert [file.projector for file in given] == [projector if says else None]
