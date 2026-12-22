"""The settings of sub-runs: how many children one run may start."""

from dataclasses import dataclass

from lamplighter.core.sub_run_kinds import EXPLORE, RESEARCH


@dataclass(frozen=True, slots=True)
class SubRunSettings:
    """The `[sub_runs]` table of the settings file.

    `max_per_run` is the most sub-runs one run may start. At 0 no run is
    offered one. A child never starts a sub-run of its own, so there is
    no setting for depth.
    """

    max_per_run: int


# What a stored config that was saved before sub-runs existed runs with.
DEFAULT_SUB_RUNS = SubRunSettings(max_per_run=4)


def offered_sub_runs(settings: SubRunSettings) -> tuple[str, ...]:
    """Give the kinds of sub-run a run is offered: those that need no browser."""
    return (EXPLORE, RESEARCH) if settings.max_per_run > 0 else ()
