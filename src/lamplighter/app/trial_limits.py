"""What stops a run of a test, such as a trial of the bench, whatever you allow yours.

A run of a test has nobody to stop it and spends from the test's own budget,
so unlike a run of yours it always has every limit. They are the config's
`[run]` limits, so two configs are compared under the same ones.
"""

from lamplighter.app.config import Config
from lamplighter.core import RunLimits

_STEPS = 40
_SECONDS = 1_200
_TOKENS = 4_000_000
_MICRO_DOLLARS = 1_000_000


def trial_limits(config: Config) -> RunLimits:
    """Give what stops a trial of the config: its `[run]` limits, each filled in."""
    run = config.run
    return RunLimits(
        steps=_STEPS if run.max_steps is None else run.max_steps,
        seconds=_SECONDS if run.max_seconds is None else run.max_seconds,
        tokens=_TOKENS if run.max_tokens is None else run.max_tokens,
        micro_dollars=trial_cost(config),
    )


def trial_cost(config: Config) -> int:
    """Give the most a trial of the config may spend, in millionths of a dollar."""
    own = config.run.max_micro_dollars
    return _MICRO_DOLLARS if own is None else own
