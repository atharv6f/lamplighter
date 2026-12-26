"""The settings of sub-runs: whether a run may start one."""

from dataclasses import dataclass

from lamplighter.core.sub_run_kinds import EXPLORE, RESEARCH


@dataclass(frozen=True, slots=True)
class SubRunSettings:
    """The `[sub_runs]` table of the settings file.

    `offered` says whether a run may start sub-runs. It may start as many as
    its work needs: what they spend counts toward the limits you set for a
    run and a day. A child never starts a sub-run of its own, so there is no
    setting for depth.
    """

    offered: bool


# What a stored config that was saved before sub-runs existed runs with.
DEFAULT_SUB_RUNS = SubRunSettings(offered=True)


def offered_sub_runs(settings: SubRunSettings) -> tuple[str, ...]:
    """Give the kinds of sub-run a run is offered: those that need no browser."""
    return (EXPLORE, RESEARCH) if settings.offered else ()
