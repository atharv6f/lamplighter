"""Where the stored configs are kept, and how a person names one of them."""

from pathlib import Path

from lamplighter.ports import ConfigStore, Failure

# The fewest characters of an id that may name a config, as the rows'
# messages show it.
LEAST_PREFIX = 8


def configs_folder(store_dir: str) -> Path:
    """Give the folder in the store's folder that holds a file per stored config."""
    return Path(store_dir) / "loop" / "configs"


async def stored_id(configs: ConfigStore, named: str) -> str | Failure:
    """Give the id of the one stored config that `named` names.

    `named` is a whole id, or a start of one of at least `LEAST_PREFIX`
    characters that only one stored config's id starts with.
    """
    ids = await configs.ids()
    if isinstance(ids, Failure):
        return ids
    found = [
        config_id
        for config_id in ids
        if len(named) >= LEAST_PREFIX and config_id.startswith(named)
    ]
    if len(found) == 1:
        return found[0]
    reason = "names more than one" if found else "names no"
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"{named[:64]!r} {reason} stored config. Give at least"
        f" {LEAST_PREFIX} characters of its id.",
        source="config",
    )
