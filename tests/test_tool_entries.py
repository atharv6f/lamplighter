"""The tools and front a settings file gives, outside a run, match what a run sends."""

import dataclasses
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.app.bench_trial import trial_config
from lamplighter.app.chat import run_spec
from lamplighter.app.config import load_config
from lamplighter.app.main import (
    chat_rebuild,
    settings_portable_id,
    tool_entries,
    trial_rebuild,
)
from lamplighter.app.own_context import OwnContext
from lamplighter.app.own_files import ReadSkill
from lamplighter.core import asking_run_spec, harness_texts, run_tools
from lamplighter.core.asking import with_asking
from tests.fake_clock import FakeClock
from tests.stub_tools import StubTools
from tests.test_bench_trial import Trial
from tests.tooling_kit import tooling_for


def test_the_settings_give_the_portable_id_a_trial_works_out(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    request = trial.request()
    config = load_config(trial.settings)
    assert settings_portable_id(config) == trial.portable(request)
    assert trial_config(request).tools.work_dir != config.tools.work_dir


def test_the_list_holds_every_built_in_tool(tmp_path: Path) -> None:
    config = load_config(Trial(tmp_path).settings)
    assert [entry.spec.name for entry in tool_entries(config)] == [
        "edit_file",
        "load_skill",
        "look_at_page",
        "read_file",
        "read_only_shell",
        "read_output",
        "search_files",
        "shell",
        "web_fetch",
        "web_search",
        "write_file",
        "zoom_image",
    ]


def test_the_capture_rebuild_holds_the_front_a_run_sends(tmp_path: Path) -> None:
    skill = ReadSkill("pdf-forms", "Made-up skill.", "Do it.\n", (), (), "")
    own = OwnContext("Answer in metric units.\n", (skill,), (), (), ())
    config = dataclasses.replace(load_config(Trial(tmp_path).settings), own=own)
    tools = StubTools(FakeClock())
    spec = run_spec(
        config, tooling_for(config, tools)(InMemoryBlobStore(1_000)), "", False
    )
    # A chat adds what asks you, and a trial of the bench has nobody to ask.
    assert trial_rebuild(config).system_texts[:-1] == spec.system_texts[:-1]
    assert not {"ask_you", "hand_over"} & {
        tool.name for tool in trial_rebuild(config).tools
    }
    spec = asking_run_spec(spec)
    rebuild = chat_rebuild(config)
    # The set is sent to several models, so its facts name none.
    assert rebuild.system_texts[:-1] == spec.system_texts[:-1]
    assert len(rebuild.system_texts) == 6
    assert spec.system_texts[-1] == harness_texts.ABOUT_LAMPLIGHTER
    facts = rebuild.system_texts[-1]
    assert "- Models: The user picks one in the app, at a provider" in facts
    assert harness_texts.MODEL_IN_USE not in facts
    # A run lists memory's tools and the explorer beside the built-in ones,
    # as the loop lists them from its spec.
    run_lists = run_tools(
        tool_entries(config),
        spec.memory,
        spec.sub_runs,
        spec.sub_run_output_cap,
        spec.site_names,
    )
    assert rebuild.tools == tuple(entry.spec for entry in with_asking(run_lists))
    names = [tool.name for tool in rebuild.tools]
    assert "load_skill" in names and "remember" in names and "explore" in names


def test_a_run_and_the_capture_rebuild_list_your_own_tool_descriptions(
    tmp_path: Path,
) -> None:
    config = load_config(Trial(tmp_path).settings)
    own = dataclasses.replace(
        config.own, tool_descriptions=(("shell", "Run one made-up command."),)
    )
    config = dataclasses.replace(config, own=own)
    tools = StubTools(FakeClock())
    tooling = tooling_for(config, tools)(InMemoryBlobStore(1_000))
    assert run_spec(config, tooling, "", False).tool_descriptions == (
        ("shell", "Run one made-up command."),
    )
    rebuild = chat_rebuild(config)
    listed = {tool.name: tool.description for tool in rebuild.tools}
    assert listed["shell"] == "Run one made-up command."
    coded = {entry.spec.name: entry.spec.description for entry in tool_entries(config)}
    assert listed["read_file"] == coded["read_file"]
