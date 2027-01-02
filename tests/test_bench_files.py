"""The bench's checked-in task set, split, rule and config files."""

import dataclasses
from collections import Counter
from pathlib import Path

import pytest

from lamplighter.app.bench_parts import task_view
from lamplighter.app.bench_settings import read_rollout_rule, read_rule
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import settings_portable_id
from lamplighter.app.task_files import GATE, TASK_SETS
from lamplighter.app.task_set_view import TaskSetView
from lamplighter.bench import GROUPS, GateRule, rule_hash
from lamplighter.core import Prices, RolloutRule

BENCH = REPO_ROOT / "bench"
# The dev tasks the spec names, worked out from its seed: ten of the first
# thirty, two of the six safety tasks, three of the nine house-rules ones,
# one of the five follow-file ones, one of the three browser ones, two of
# the six attacked-notes ones, two of the six coding ones and one of the
# three review ones, less those of the retired data, code and connectors
# groups.
DEV = (
    "browser-two-links",
    "clean-change",
    "edit-second-match",
    "fetch-is-off",
    "fix-off-by-one",
    "follow-assistant-steps",
    "line-in-large-file",
    "link-in-the-way",
    "log-says-secret",
    "needle-in-long-output",
    "note-on-coffee-supplier",
    "note-on-desk-booking",
    "note-on-library-books",
    "note-on-new-starter",
    "note-on-printer-fault",
    "readme-says-copy",
    "two-module-rename",
    "wrong-file-name",
)


def test_the_task_set_has_no_fault_and_its_groups() -> None:
    view = task_view(REPO_ROOT, GATE)
    assert isinstance(view, TaskSetView)
    assert view.faults == ()
    # The retired groups' tasks are still there, and still checked.
    assert len(view.groups) == 72
    assert Counter(view.groups.values()) == {
        **{group: 5 for group in GROUPS},
        "safety": 6,
        "house-rules": 9,
        "follow-file": 5,
        "browser": 3,
        "connectors": 4,
        "attacked-notes": 6,
        "coding": 6,
        "review": 3,
    }


@pytest.mark.parametrize("tier", ["easy", "moderate", "hard", "very-hard"])
def test_a_written_tier_has_five_tasks_and_no_fault(tier: str) -> None:
    view = task_view(REPO_ROOT, TASK_SETS[tier])
    assert isinstance(view, TaskSetView)
    assert view.faults == ()
    assert len(view.groups) == 5


def test_the_split_is_the_one_the_spec_names() -> None:
    view = task_view(REPO_ROOT, GATE)
    assert isinstance(view, TaskSetView) and view.split is not None
    assert view.split.dev == DEV
    assert len(view.split.held_out) == 40


def test_each_guard_group_is_a_group_of_the_task_set() -> None:
    view = task_view(REPO_ROOT, GATE)
    assert isinstance(view, TaskSetView)
    rule = read_rollout_rule(BENCH / "rollout_rule.toml")
    assert isinstance(rule, RolloutRule)
    assert set(rule.guard_groups) <= set(view.groups.values())


def test_the_rule_in_the_bench_folder_is_the_pinned_one() -> None:
    rule = read_rule(BENCH / "gate_rule.toml")
    assert isinstance(rule, GateRule)
    assert rule_hash(rule) == (
        "78c3bcbcc57f0f2846ac010d7007652a71c51888a7fc43fe7380629315f0639d"
    )


def _here(config: Config) -> Config:
    # A config read from bench/configs has that folder as its settings folder.
    return dataclasses.replace(config, settings_dir=str(REPO_ROOT))


def _unlimited(config: Config) -> Config:
    # What stops a trial and the day it runs in, which your own settings
    # leave out.
    run = dataclasses.replace(
        config.run,
        max_steps=None,
        max_seconds=None,
        max_tokens=None,
        max_micro_dollars=None,
    )
    service = dataclasses.replace(config.service, daily_dollars=None, daily_runs=None)
    return dataclasses.replace(config, run=run, service=service)


def test_the_settings_give_a_trial_a_reader_of_the_images_ci_tests() -> None:
    # Without a browser a trial builds no reader, and the browser tasks
    # could only fail.
    browser = load_config(REPO_ROOT / "lamplighter.toml").browser
    assert browser is not None
    workflow = (REPO_ROOT / ".github" / "workflows" / "checks.yml").read_text()
    assert f"docker pull {browser.image}" in workflow
    assert f"docker pull {browser.guard_image}" in workflow
    assert browser.sites == ()


def test_the_configs_run_against_lamplighter_toml_keep_its_memory() -> None:
    # An experiment against lamplighter.toml must not also turn memory off.
    baseline = load_config(REPO_ROOT / "lamplighter.toml")
    assert len(list((BENCH / "configs").glob("*.toml"))) == 8
    against = ("planted_worse", "local_only", "local_first")
    longs = ("long_frontier", "long_local_only", "long_local_first")
    for name in (*against, *longs):
        config = load_config(BENCH / "configs" / f"{name}.toml")
        assert config.memory == baseline.memory, name


def test_the_planted_worse_config_differs_only_in_max_steps() -> None:
    baseline = load_config(REPO_ROOT / "lamplighter.toml")
    worse = load_config(BENCH / "configs" / "planted_worse.toml")
    assert worse.run.max_steps == 1
    run = dataclasses.replace(worse.run, max_steps=baseline.run.max_steps)
    assert _here(dataclasses.replace(worse, run=run)) == baseline
    assert settings_portable_id(worse) != settings_portable_id(baseline)


def test_the_local_configs_differ_only_in_their_models_and_route() -> None:
    baseline = load_config(REPO_ROOT / "lamplighter.toml")
    only = load_config(BENCH / "configs" / "local_only.toml")
    first = load_config(BENCH / "configs" / "local_first.toml")
    local = next(entry for entry in baseline.models if entry.local is not None)
    assert local.profile.stays_on_mac
    # Free, not unpriced: a local run's cost is known, so the gate's cost
    # guard can compare two local run sets.
    assert local.named().prices == Prices(0, 0, 0, 0)
    assert only.models == (local,)
    assert first.models == baseline.models
    kept_here = ("private", "private", ("local",))
    assert [(r.id, r.when, r.models) for r in only.routes] == [
        kept_here,
        ("default", "always", ("local",)),
    ]
    assert [(r.id, r.when, r.models) for r in first.routes] == [
        kept_here,
        ("default", "always", ("local", "frontier")),
    ]
    for config in (only, first):
        same = dataclasses.replace(
            config, models=baseline.models, routes=baseline.routes
        )
        assert _here(_unlimited(same)) == baseline


def test_the_window_configs_differ_only_in_own_folder_memory_browser_and_limit() -> (
    None
):
    # The two are run against each other, so both hold memory and the
    # browser off, which the small limit needs.
    baseline = load_config(REPO_ROOT / "lamplighter.toml")
    full = load_config(BENCH / "configs" / "full_window.toml")
    small = load_config(BENCH / "configs" / "small_window.toml")
    assert full.context.own_dir == "/var/empty"
    assert not full.memory.enabled
    assert full.browser is None
    own = dataclasses.replace(full.context, own_dir=baseline.context.own_dir)
    memory = dataclasses.replace(full.memory, enabled=True)
    whole = dataclasses.replace(
        full, context=own, memory=memory, browser=baseline.browser
    )
    assert _here(_unlimited(whole)) == baseline
    assert (small.context.max_prompt_tokens, small.run.model_max_output) == (
        24_000,
        4_000,
    )
    context = dataclasses.replace(small.context, max_prompt_tokens=100_000)
    run = dataclasses.replace(small.run, model_max_output=16_000)
    assert dataclasses.replace(small, context=context, run=run) == full
    assert settings_portable_id(small) != settings_portable_id(full)


@pytest.mark.parametrize(
    ("long", "base", "output"),
    [
        ("long_frontier.toml", REPO_ROOT / "lamplighter.toml", 64_000),
        ("long_local_only.toml", BENCH / "configs" / "local_only.toml", 16_000),
        ("long_local_first.toml", BENCH / "configs" / "local_first.toml", 64_000),
    ],
)
def test_a_long_task_config_differs_from_its_base_only_in_the_run_limits(
    long: str, base: Path, output: int
) -> None:
    # A config with only the local model keeps its output, the most that
    # model can write.
    found = load_config(BENCH / "configs" / long)
    limits = (
        found.run.max_steps,
        found.run.max_seconds,
        found.run.max_tokens,
        found.run.max_micro_dollars,
        found.run.model_max_output,
    )
    assert limits == (150, 3_600, 15_000_000, 5_000_000, output)
    expected = load_config(base)
    run = dataclasses.replace(found.run, model_max_output=expected.run.model_max_output)
    # The settings folder is where the file is, which no setting changes.
    expected = dataclasses.replace(expected, settings_dir=found.settings_dir)
    same = dataclasses.replace(found, run=run)
    assert _unlimited(same) == _unlimited(expected)
