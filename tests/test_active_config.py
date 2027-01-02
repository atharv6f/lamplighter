"""A run takes the active config from the store, built to run where the settings say."""

import asyncio
import dataclasses
import json
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryConfigStore,
    InMemoryRolloutLedger,
)
from lamplighter.app.active_config import NO_CONFIG, active_config
from lamplighter.app.chat import run_spec
from lamplighter.app.config import Config, load_config, read_place
from lamplighter.app.config_record import (
    config_from_record,
    config_record,
    refused_config,
)
from lamplighter.core import harness_texts
from lamplighter.ports import Failure, JsonObject, config_record_id
from tests.config_kit import changed, made_up_record, settings_file
from tests.fake_clock import FakeClock
from tests.rollout_kit import override
from tests.settings_text import GOOD, labelled, with_browser, with_local
from tests.stub_tools import StubTools
from tests.test_own_files import write_skill, write_tool_description
from tests.tooling_kit import tooling_for

# Where the made-up local model's weights come from and are kept.
WEIGHTS = f"""weights_dir = "~/lamplighter-models/weights/made-up"
weights_from = {{ repo = "made-up/local", revision = "{"a" * 40}", files = ["m.gguf"] }}
"""


def from_its_record(config: Config, settings: Path) -> Config:
    return config_from_record(config_record(config), read_place(settings))


def test_the_place_is_what_the_settings_file_says_of_where_runs_happen(
    tmp_path: Path,
) -> None:
    settings = settings_file(tmp_path, with_local())
    config = load_config(settings)
    place = read_place(settings)
    assert place.store == config.store
    assert place.traces == config.traces
    assert (place.work_dir, place.scratch_dir, place.shell_path) == (
        config.tools.work_dir,
        config.tools.scratch_dir,
        config.tools.shell_path,
    )
    assert place.own_dir == config.context.own_dir
    assert (place.settings_dir, place.checkout) == (
        config.settings_dir,
        config.checkout,
    )
    local = next(entry.local for entry in config.models if entry.local is not None)
    assert {name: (s.base_url, s.server_dir) for name, s in place.servers.items()} == {
        "local": (local.base_url, local.server_dir)
    }


def test_a_draft_that_does_not_load_still_gives_its_place(tmp_path: Path) -> None:
    broken = GOOD.replace("[run]\n", "[run]\nmade_up = 1\n")
    settings = settings_file(tmp_path, broken)
    with pytest.raises(ValueError):
        load_config(settings)
    assert read_place(settings).shell_path == "/usr/bin:/bin"


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ('shell_path = "/usr/bin:/bin"', 'shell_path = "bin"', "tools.shell_path"),
        ('work_dir = "~/made-up-work"', 'work_dir = "made-up"', "tools.work_dir"),
        ('own_dir = "~/made-up-own"', "own_dir = 1", "context.own_dir"),
        ('dir = "~/.lamplighter"', 'dir = "relative"', "store.dir"),
        ("http://127.0.0.1:9931", "http://example.com:9931", "base_url"),
        ('project = "made-up-project"', 'project = "Made Up"', "traces.project"),
        ('scratch_dir = "~/made-up-scratch"', 'scratch_dir = "~"', "home folder"),
        ('own_dir = "~/made-up-own"', 'own_dir = "made-up-own"', "context.own_dir"),
        (
            'server_dir = "~/lamplighter-models/llama"',
            'server_dir = "~/elsewhere"',
            "server_dir",
        ),
        ('name = "local"', 'name = "Local"', "name"),
    ],
)
def test_a_place_the_settings_file_would_refuse_is_refused(
    tmp_path: Path, old: str, new: str, said: str
) -> None:
    text = with_local().replace(old, new)
    assert text != with_local()
    path = tmp_path / "settings.toml"
    path.write_text(text)
    with pytest.raises(ValueError, match=said.replace(".", r"\.")):
        read_place(path)


def test_a_record_gives_back_the_config_it_was_made_from(tmp_path: Path) -> None:
    (tmp_path / "own").mkdir()
    (tmp_path / "own" / "AGENTS.md").write_text("Made-up standing words.\n")
    write_skill(tmp_path / "own", "read-first")
    write_tool_description(tmp_path / "own", "shell.md", "Run a made-up command.\n")
    settings = settings_file(tmp_path, with_local())
    config = load_config(settings)
    assert config.own.skills and config.own.tool_descriptions
    stored_as = config_record_id(config_record(config))
    assert from_its_record(config, settings) == dataclasses.replace(
        config, stored_as=stored_as
    )


def test_the_settings_folder_is_resolved(tmp_path: Path) -> None:
    settings = settings_file(tmp_path / "real")
    (tmp_path / "link").symlink_to(settings.parent)
    place = read_place(tmp_path / "link" / settings.name)
    assert place.settings_dir == str(settings.parent.resolve())


def test_two_local_models_of_one_name_are_refused(tmp_path: Path) -> None:
    # The draft would be refused, so neither server may stand for the
    # config in use.
    second = (
        '\n[[models]]\nname = "local"\nadapter = "openai_chat"\n'
        'base_url = "http://127.0.0.1:9955"\n'
        'server_dir = "~/lamplighter-models/other"\n'
    )
    with pytest.raises(ValueError, match="two \\[\\[models\\]\\] tables"):
        read_place(settings_file(tmp_path, with_local() + second))


def test_an_anthropic_model_with_a_server_place_is_refused(tmp_path: Path) -> None:
    text = GOOD.replace(
        'adapter = "anthropic"', 'adapter = "anthropic"\nbase_url = "made-up"', 1
    )
    assert text != GOOD
    with pytest.raises(ValueError, match="base_url is not a field of an anthropic"):
        read_place(settings_file(tmp_path, text))


def test_a_settings_file_without_models_gives_no_servers(tmp_path: Path) -> None:
    start = GOOD.index("[[models]]")
    end = GOOD.index("[[routes]]")
    place = read_place(settings_file(tmp_path, GOOD[:start] + GOOD[end:]))
    assert place.servers == {}


def test_a_stored_config_runs_under_its_stored_id(tmp_path: Path) -> None:
    record = made_up_record(tmp_path)
    descriptions = {"made_up_tool": "A tool no code has.\n"}
    record = changed(record, "tool_descriptions", to=descriptions)
    config = config_from_record(record, read_place(settings_file(tmp_path)))
    assert config_record_id(config_record(config)) != config_record_id(record)
    assert config.stored_as == config_record_id(record)


def run_config_id(settings: Path) -> str:
    """Give the config id an ordinary run of these settings saves."""
    config = load_config(settings)
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(1_000))
    return run_spec(config, tooling, "", kept_here=False).config_id


def test_a_label_and_where_the_weights_come_from_keep_a_runs_config_id(
    tmp_path: Path,
) -> None:
    # Neither changes what a run does, so a run saved before they were
    # written still matches the settings.
    plain = with_local()
    settings = settings_file(tmp_path, plain)
    before = run_config_id(settings)
    named = 'name = "local"\n'
    shown = labelled(plain, "local", "Made-up 35B").replace(named, named + WEIGHTS)
    settings_file(tmp_path, shown)
    local = next(e for e in load_config(settings).models if e.name == "local")
    assert local.label == "Made-up 35B"
    assert local.local is not None and local.local.weights is not None
    assert run_config_id(settings) == before
    # A field that changes a run still gives a new id.
    settings_file(
        tmp_path, shown.replace("concurrent_requests = 2", "concurrent_requests = 1")
    )
    assert run_config_id(settings) != before


def test_a_stored_config_runs_with_the_facts_after_your_own_texts(
    tmp_path: Path,
) -> None:
    # A record stored before the facts were in the code holds no trace of
    # them, since they come with the code: its run gets them all the same,
    # after its standing instructions and skills.
    write_skill(tmp_path / "own", "read-first")
    (tmp_path / "own" / "AGENTS.md").write_text("Answer in metric units.\n")
    settings = settings_file(tmp_path)
    record = config_record(load_config(settings))
    assert "about_lamplighter" not in json.dumps(record)
    config = config_from_record(record, read_place(settings))
    tooling = tooling_for(config, StubTools(FakeClock()))(InMemoryBlobStore(1_000))
    texts = run_spec(config, tooling, "", kept_here=False).system_texts
    assert texts[0] == config.run.system
    assert texts[2].startswith("<standing_instructions>")
    assert texts[3].startswith("<available_skills>")
    assert texts[4:] == (harness_texts.ABOUT_LAMPLIGHTER,)


def test_the_record_of_a_stored_config_is_the_record_again(tmp_path: Path) -> None:
    settings = settings_file(tmp_path, with_local())
    record = config_record(load_config(settings))
    again = config_record(config_from_record(record, read_place(settings)))
    assert config_record_id(again) == config_record_id(record)


def test_a_config_runs_where_the_place_says_not_where_its_draft_was(
    tmp_path: Path,
) -> None:
    record = made_up_record(tmp_path / "there", with_local())
    here = with_local().replace("9931", "9934").replace("made-up-work", "work-here")
    place = read_place(settings_file(tmp_path / "here", here))
    config = config_from_record(record, place)
    assert config.tools.work_dir == place.work_dir
    assert config.tools.work_dir.endswith("work-here")
    local = next(entry.local for entry in config.models if entry.local is not None)
    assert local.base_url == "http://127.0.0.1:9934"
    assert config.context.own_dir == place.own_dir


def test_a_record_the_check_refuses_does_not_run(tmp_path: Path) -> None:
    record = changed(made_up_record(tmp_path), "instructions", to="Hidden ​.\n")
    assert refused_config(record) is not None
    with pytest.raises(ValueError, match="The config is refused"):
        config_from_record(record, read_place(settings_file(tmp_path)))


def test_a_local_model_with_no_server_in_the_place_does_not_run(
    tmp_path: Path,
) -> None:
    record = made_up_record(tmp_path / "there", with_local())
    place = read_place(settings_file(tmp_path / "here"))
    with pytest.raises(ValueError, match="the local model local"):
        config_from_record(record, place)


def test_a_record_that_does_not_fit_the_place_does_not_run(tmp_path: Path) -> None:
    # The record's largest tool result needs more room in one saved record
    # than this place's store gives.
    small = GOOD.replace("max_record_bytes = ", "max_record_bytes = 1_000_000 #")
    record = changed(
        made_up_record(tmp_path), "settings", "tools", "output_cap_chars", to=200_000
    )
    assert refused_config(record) is None
    place = read_place(settings_file(tmp_path / "here", small))
    with pytest.raises(ValueError, match="store.max_record_bytes"):
        config_from_record(record, place)


def test_a_description_of_a_tool_the_code_lacks_is_left_out_and_said(
    tmp_path: Path,
) -> None:
    record = made_up_record(tmp_path)
    descriptions = {"made_up_tool": "A tool no code has.\n"}
    record = changed(record, "tool_descriptions", to=descriptions)
    config = config_from_record(record, read_place(settings_file(tmp_path)))
    assert config.own.tool_descriptions == ()
    assert any("made_up_tool" in line for line in config.own.refused)


def stores_with(
    record: JsonObject | None,
) -> tuple[InMemoryRolloutLedger, InMemoryConfigStore]:
    ledger = InMemoryRolloutLedger()
    configs = InMemoryConfigStore(refused_config)
    if record is not None:
        config_id = asyncio.run(configs.put(record))
        assert isinstance(config_id, str)
        assert asyncio.run(ledger.append(override(config_id, None))) is None
    return ledger, configs


def test_with_no_config_made_active_no_run_starts(tmp_path: Path) -> None:
    ledger, configs = stores_with(None)
    found = asyncio.run(
        active_config(ledger, configs, read_place(settings_file(tmp_path)))
    )
    assert isinstance(found, Failure)
    assert (found.kind, found.message) == ("needs_user", NO_CONFIG)


def test_a_run_takes_the_active_config_and_not_the_draft(tmp_path: Path) -> None:
    record = made_up_record(tmp_path / "stored")
    settings = settings_file(
        tmp_path / "draft", GOOD.replace("max_steps = ", "max_steps = 7 #")
    )
    ledger, configs = stores_with(record)
    found = asyncio.run(active_config(ledger, configs, read_place(settings)))
    assert isinstance(found, Config)
    assert config_record(found) == record
    assert found.run.max_steps != 7
    assert found.settings_dir == str(settings.parent)


def test_a_stored_config_that_is_gone_is_said(tmp_path: Path) -> None:
    ledger, _ = stores_with(made_up_record(tmp_path))
    empty = InMemoryConfigStore(refused_config)
    found = asyncio.run(
        active_config(ledger, empty, read_place(settings_file(tmp_path)))
    )
    assert isinstance(found, Failure)
    assert "is stored" in found.message


def test_a_record_with_a_browser_runs_with_this_macs_programs(tmp_path: Path) -> None:
    config = load_config(settings_file(tmp_path / "there", with_browser()))
    assert config.browser is not None
    here = with_browser().replace("/opt/made-up/bin/node", "/usr/local/bin/node")
    run = config_from_record(
        config_record(config), read_place(settings_file(tmp_path / "here", here))
    )
    assert run.browser == dataclasses.replace(
        config.browser, node="/usr/local/bin/node"
    )


def test_a_record_with_a_browser_does_not_run_where_none_is_set(
    tmp_path: Path,
) -> None:
    record = made_up_record(tmp_path / "there", with_browser())
    place = read_place(settings_file(tmp_path / "here"))
    assert place.browser is None
    with pytest.raises(ValueError, match=r"no \[browser\] section"):
        config_from_record(record, place)


def test_a_place_with_a_browser_runs_a_record_without_one(tmp_path: Path) -> None:
    record = made_up_record(tmp_path / "there")
    place = read_place(settings_file(tmp_path / "here", with_browser()))
    assert place.browser is not None
    assert config_from_record(record, place).browser is None
