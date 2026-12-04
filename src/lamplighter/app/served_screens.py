"""The `[screen]` of the active config and of the candidate in rollout, as stored."""

from lamplighter.app.config import Place
from lamplighter.app.config_record import config_from_record
from lamplighter.core import ScreenSettings, Serving, field_line
from lamplighter.ports import (
    ConfigStore,
    Failure,
    RolloutLedger,
    rollout_state,
)

# One config's screen: None with no such config, or why it could not be read.
type ReadScreen = ScreenSettings | None | Failure
# The active config's screen, then the candidate's.
type Screens = tuple[ReadScreen, ReadScreen]


async def served_screens(
    rollout: RolloutLedger, configs: ConfigStore, place: Place
) -> Screens | Failure:
    """Give the screens of the active config and the candidate in rollout.

    A failure of the rollout ledger is given whole. Each config is read on
    its own, so one the store cannot give, or one that cannot run here,
    is a failure in its own place and leaves the other's screen readable.
    """
    rows = await rollout.rows()
    if isinstance(rows, Failure):
        return rows
    state = rollout_state(rows)
    candidate = None if state.rollout is None else state.rollout.candidate
    active = await _screen_of(state.active, configs, place)
    return active, await _screen_of(candidate, configs, place)


def agent_line(serving: Serving, screens: Screens) -> str | Failure:
    """Give the line of a screen agent, or why it cannot be worked out.

    The active agent's line needs only the active config, so a candidate
    that cannot be read never takes the active screen down. The
    candidate's needs both, since it leaves out what the active server
    serves: guessed without the active one, it could load a second copy
    of the same base and adapter.
    """
    active, candidate = screens
    if isinstance(active, Failure):
        return active
    if serving == "active":
        return field_line(serving, active, None)
    if isinstance(candidate, Failure):
        return candidate
    return field_line(serving, active, candidate)


async def _screen_of(
    config: str | None, configs: ConfigStore, place: Place
) -> ReadScreen:
    if config is None:
        return None
    record = await configs.get(config)
    if isinstance(record, Failure):
        return record
    try:
        return config_from_record(record, place).screen
    except ValueError as error:
        # A value, not a raise: a candidate that cannot run here must not
        # stop the service, which reads this at every tick.
        return Failure(
            kind="invalid_input",
            effect="none",
            message=f"The config {config} cannot run here: {error}",
            source="screen field",
        )
