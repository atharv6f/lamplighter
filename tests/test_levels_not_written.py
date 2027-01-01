"""A model whose settings entry says no levels, as one written before there were any."""

import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.app.chat import run_spec
from lamplighter.app.config import Config, load_config, read_place
from lamplighter.app.config_record import (
    config_from_record,
    config_record,
    refused_config,
)
from lamplighter.app.levels_said import LevelsSaid
from lamplighter.app.thinking_levels import entry_levels
from lamplighter.core import RunSpec
from lamplighter.ports import EffortRange, config_record_id
from tests.config_kit import settings_file
from tests.fake_clock import FakeClock
from tests.settings_text import GOOD, LOCAL, with_local
from tests.stub_tools import StubTools
from tests.tooling_kit import tooling_for

FIVE = ("low", "medium", "high", "xhigh", "max")
QWEN4 = EffortRange(("none", "low", "high", "xhigh"), "high")
NO_CHOICE = EffortRange()
REV = "a" * 40
WHERE = f"""server_dir = "~/lamplighter-models/llama"
weights_dir = "~/lamplighter-models/weights/Qwen4-35B-A3B-UD-Q4_K_M"
weights_from = {{ repo = "a/Qwen4-35B-A3B-GGUF", revision = "{REV}", files = ["m"] }}
"""
# One that this repo's scripts start: only its weights say which model it is.
BY_SCRIPT = LOCAL.replace('server_dir = "~/lamplighter-models/llama"\n', WHERE)
YOURS = """
[[models]]
name = "local"
label = "Made-up name"
model = "MODEL"
window = 65_536
max_output = 16_000
tool_calls = true
cache_hints = 0
count_error_permille = 100
concurrent_requests = 1
"""
FILE = (
    'adapter = "openai_chat"\napp = "lamplighter"\nmodel_file = "/made-up/FILE.gguf"\n'
)
LM_STUDIO = (
    'adapter = "openai_chat"\napp = "lm_studio"\nbase_url = "http://127.0.0.1:1234"\n'
)
OLLAMA = 'adapter = "ollama"\nbase_url = "http://127.0.0.1:11434"\n'


def with_here(model: str) -> str:
    """Give the settings with this as the model on this Mac."""
    text = with_local()
    assert text.count(LOCAL.lstrip()) == 1
    return text.replace(LOCAL.lstrip(), model.lstrip())


def hosted(adapter: str, model: str) -> str:
    """Give the settings with the paid model at this account."""
    text = GOOD.replace('adapter = "anthropic"', f'adapter = "{adapter}"')
    text = text.replace('model = "made-up-1"', f'model = "{model}"')
    # Only Anthropic is told where to cache.
    hints = "4" if adapter == "anthropic" else "0"
    text = text.replace("cache_hints = 4", f"cache_hints = {hints}")
    if adapter != "chatgpt":
        return text
    # A plan has no prices.
    start, end = text.index("[models.prices]"), text.index("[[routes]]")
    return text[:start] + text[end:]


def of_a_run(folder: Path, text: str) -> tuple[Config, RunSpec]:
    """Give the settings as they are stored and read back, and a run's spec of them."""
    settings = settings_file(folder, text)
    record = config_record(load_config(settings))
    assert refused_config(record) is None
    config = config_from_record(record, read_place(settings))
    tools = tooling_for(config, StubTools(FakeClock()))
    return config, run_spec(config, tools(InMemoryBlobStore(1_000)), "", False)


@pytest.mark.parametrize(
    ("name", "text", "levels"),
    [
        (
            "frontier",
            hosted("anthropic", "claude-opus-5-5"),
            EffortRange(FIVE, "medium"),
        ),
        ("frontier", hosted("openai", "gpt-6.2-sol"), EffortRange(FIVE, "medium")),
        ("frontier", hosted("chatgpt", "gpt-6.2-sol"), EffortRange(FIVE, "medium")),
        ("frontier", hosted("anthropic", "made-up-1"), NO_CHOICE),
        ("local", with_here(BY_SCRIPT), QWEN4),
        ("local", with_here(LOCAL), NO_CHOICE),
        (
            "local",
            with_here(
                YOURS.replace("MODEL", "a") + FILE.replace("FILE", "Qwen4-35B-A3B-Q4")
            ),
            QWEN4,
        ),
        # Its app would have to say whether this one can think.
        (
            "local",
            with_here(YOURS.replace("MODEL", "qwen4-35b-a3b") + OLLAMA),
            NO_CHOICE,
        ),
        (
            "local",
            with_here(YOURS.replace("MODEL", "qwen4-35b-a3b") + LM_STUDIO),
            NO_CHOICE,
        ),
    ],
)
def test_a_run_of_a_stored_config_goes_by_the_levels_of_the_list(
    tmp_path: Path, name: str, text: str, levels: EffortRange
) -> None:
    _, spec = of_a_run(tmp_path, text)
    (profile,) = [each.profile for each in spec.models if each.name == name]
    assert EffortRange(profile.efforts, profile.usual_effort) == levels


def test_the_config_stays_as_it_was_stored(tmp_path: Path) -> None:
    config, spec = of_a_run(tmp_path, hosted("anthropic", "claude-opus-5-5"))
    assert config.default_model().profile.efforts == ()
    # The same id as before, so there is nothing for you to put in use.
    assert "efforts" not in str(config_record(config))
    assert spec.portable_config_id == config_record_id(config_record(config))


def test_levels_that_an_entry_says_are_its_own(tmp_path: Path) -> None:
    entry = load_config(
        settings_file(tmp_path, hosted("anthropic", "claude-opus-5-5"))
    ).default_model()
    fewer = dataclasses.replace(entry.profile, efforts=("low", "high"))
    said = dataclasses.replace(entry, profile=fewer)
    assert entry_levels(said) == EffortRange(("low", "high"))


# What only an app on this Mac can say.

EARLIER = with_here(YOURS.replace("MODEL", "made-up:31b") + OLLAMA)
ON_OFF = EffortRange(("none", "high"), "high")


def test_what_an_app_said_since_is_what_the_next_run_goes_by(tmp_path: Path) -> None:
    config, spec = of_a_run(tmp_path, EARLIER)
    said = LevelsSaid()
    assert said.put_in(spec, config.models) == spec
    said.hear("ollama", {"made-up:31b": ON_OFF})
    now = said.put_in(spec, config.models)
    (profile,) = [each.profile for each in now.models if each.name == "local"]
    assert EffortRange(profile.efforts, profile.usual_effort) == ON_OFF
    # Nothing else of the run moved, its config's id among them.
    assert dataclasses.replace(now, models=spec.models) == spec
    assert [m for m in now.models if m.name != "local"] == [
        m for m in spec.models if m.name != "local"
    ]


def test_an_app_is_needed_only_until_it_answered(tmp_path: Path) -> None:
    config, _ = of_a_run(tmp_path, EARLIER)
    said = LevelsSaid()
    assert said.lacks(config.models)
    said.hear("lm_studio", {})
    assert said.lacks(config.models)
    # It answered, and this model is one that cannot think.
    said.hear("ollama", {"made-up:31b": NO_CHOICE})
    assert not said.lacks(config.models)


def test_no_app_is_needed_for_the_rest(tmp_path: Path) -> None:
    ours = YOURS.replace("MODEL", "a") + FILE.replace("FILE", "made-up-name")
    known = YOURS.replace("cache_hints", 'efforts = ["low", "high"]\ncache_hints')
    for text in (with_here(ours), with_here(known + OLLAMA), GOOD, with_here(LOCAL)):
        config = load_config(settings_file(tmp_path, text))
        assert not LevelsSaid().lacks(config.models)


def test_a_busy_app_that_leaves_the_levels_out_takes_nothing_back(
    tmp_path: Path,
) -> None:
    config, _ = of_a_run(tmp_path, EARLIER)
    (entry,) = [each for each in config.models if each.name == "local"]
    said = LevelsSaid()
    said.hear("ollama", {"made-up:31b": ON_OFF})
    said.hear("ollama", {"made-up:31b": NO_CHOICE})
    assert said.levels(entry) == ON_OFF
