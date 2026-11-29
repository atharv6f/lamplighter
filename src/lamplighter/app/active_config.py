"""The config a run takes: the active one in the store, never your draft."""

from lamplighter.app.config import Config, Place
from lamplighter.app.config_record import config_from_record
from lamplighter.ports import ConfigStore, Failure, RolloutLedger, rollout_state

NO_CONFIG = "No config is in use. Type lamplighter config use at the Mac."


async def active_config(
    rollout: RolloutLedger, configs: ConfigStore, place: Place
) -> Config | Failure:
    """Give the active config, built to run where `place` says.

    `needs_user` with `NO_CONFIG` when no config was ever made active, and
    a failure of either store as it is. Raises ValueError as
    `config_from_record` does: a config that cannot run here is a mistake
    to fix before anything runs, as a settings file that does not load is.
    """
    rows = await rollout.rows()
    if isinstance(rows, Failure):
        return rows
    active = rollout_state(rows).active
    if active is None:
        return Failure(
            kind="needs_user", effect="none", message=NO_CONFIG, source="config"
        )
    record = await configs.get(active)
    if isinstance(record, Failure):
        return record
    return config_from_record(record, place)
