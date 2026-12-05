"""Whether the trial's store has in use the config a settings file makes.

A run takes the config the store's rollout ledger has in use, never the
settings file the trial was installed with. A session that installs the
trial on one file while the other's config is in use would test a config
it does not name, and on the wrong models: every run of the local-model
sessions ends with no model while the hosted one's config is in use.
"""

import asyncio
from pathlib import Path

from lamplighter.app.config_record import read_draft, refused_config
from lamplighter.app.main import rollout_ledger
from lamplighter.app.stored_configs import LEAST_PREFIX
from lamplighter.ports import Failure, config_record_id, rollout_state


def in_use_wrong(store: Path, settings: Path) -> str | None:
    """Give why the config in use is not the one `settings` makes, or None when it is.

    It only reads. The `config` commands first do the writes into your own
    folder that the last move still owes, so before any of them has run
    your folder can lag the config in use. Then this says they differ,
    and `config use`, which does those writes first, makes them agree.
    """
    rows = asyncio.run(rollout_ledger(str(store)).rows())
    if isinstance(rows, Failure):
        return f"The trial's rollout ledger could not be read: {rows.message}"
    active = rollout_state(rows).active
    draft = read_draft(settings)
    if isinstance(draft, str):
        return f"{settings.name} does not load: {draft}"
    refused = refused_config(draft.record)
    if refused is not None:
        return f"{settings.name} makes a config that cannot be used: {refused.message}"
    made = config_record_id(draft.record)
    if active == made:
        return None
    in_use = "none" if active is None else active[:LEAST_PREFIX]
    return (
        f"The config in use is {in_use}, not {made[:LEAST_PREFIX]},"
        f" the one {settings.name} makes."
    )


def config_use_line(clone: Path, settings: Path) -> str:
    """Give the line you type at the Mac to put the config `settings` makes in use."""
    return f"cd {clone} && uv run lamplighter --config {settings} config use"
