"""What stops a run of a test: the config's own `[run]` limits, each filled in."""

import dataclasses
from pathlib import Path

from lamplighter.app.config import load_config
from lamplighter.app.trial_limits import trial_cost, trial_limits
from lamplighter.core import RunLimits
from tests.config_kit import settings_file


def test_a_trial_has_every_limit_when_the_config_sets_none(tmp_path: Path) -> None:
    config = load_config(settings_file(tmp_path))
    unset = dataclasses.replace(
        config.run,
        max_steps=None,
        max_seconds=None,
        max_tokens=None,
        max_micro_dollars=None,
    )
    config = dataclasses.replace(config, run=unset)
    assert trial_limits(config) == RunLimits(40, 1_200, 4_000_000, 1_000_000)


def test_each_limit_of_the_config_s_own_is_kept(tmp_path: Path) -> None:
    config = load_config(settings_file(tmp_path))
    own = dataclasses.replace(
        config.run,
        max_steps=3,
        max_seconds=60,
        max_tokens=5_000,
        max_micro_dollars=20_000,
    )
    config = dataclasses.replace(config, run=own)
    assert trial_limits(config) == RunLimits(3, 60, 5_000, 20_000)
    assert trial_cost(config) == 20_000
