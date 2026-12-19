"""The config a run takes, from the rollout's state and where the run came from."""

from dataclasses import dataclass
from typing import Literal

from lamplighter.core.share_draw import in_share
from lamplighter.ports import RolloutState

# A chat's run, from the terminal or Telegram; a job's; a shadow
# session's rehearsal of a job beside it; or a rehearsal you asked for.
type RunOrigin = Literal["chat", "job", "shadow", "rehearsal"]


@dataclass(frozen=True, slots=True)
class RunFrom:
    """Where a run came from.

    `occurrence_key` is the job occurrence's key, for a job's or a shadow
    session's run. `private` says the job is private. `first_config` is
    the config of the session's first run, or None for that first run.
    """

    origin: RunOrigin
    occurrence_key: str | None
    private: bool
    first_config: str | None


def config_for_run(state: RolloutState, run: RunFrom) -> str | None:
    """Give the config the run takes, or None when the run does not start.

    A chat's runs take the active config. A job's first run takes the
    candidate in share when the draw puts its occurrence in; its later
    runs, your replies and repairs, keep the first run's config while it
    is in use, so a promotion ends nothing. A shadow session's run takes
    the candidate only while the stage is shadow. A rehearsal you asked
    for takes the active config, as it shows what the job does now.
    """
    if run.origin == "shadow":
        rollout = state.rollout
        if rollout is not None and rollout.stage == "shadow":
            return rollout.candidate
        return None
    if run.origin in ("chat", "rehearsal") or state.active is None:
        return state.active
    if run.first_config is not None:
        kept = run.first_config not in state.out_of_use
        return run.first_config if kept else state.active
    return _first_job_run(state, run)


def _first_job_run(state: RolloutState, run: RunFrom) -> str | None:
    rollout = state.rollout
    # A rollout has a share only at the share stage.
    if (
        rollout is None
        or rollout.share_permille is None
        or run.private
        or run.occurrence_key is None
    ):
        return state.active
    drawn = in_share(rollout.candidate, run.occurrence_key, rollout.share_permille)
    return rollout.candidate if drawn else state.active
