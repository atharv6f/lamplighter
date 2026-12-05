"""Whether every run of the trial takes the config a settings file makes.

A run takes the config the store's rollout ledger has in use, never the
settings file the trial was installed with, and while a candidate is in
rollout some runs take the candidate instead. A session that installs
the trial on one file while another config is in use would test a
config it does not name, and on the wrong models: every run of the
local-model sessions ends with no model while the hosted one's config is
in use.
"""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.config_record import read_draft, refused_config
from lamplighter.app.main import rollout_ledger
from lamplighter.app.stored_configs import LEAST_PREFIX
from lamplighter.ports import Failure, RolloutState, config_record_id, rollout_state

# The fix of a failure that no line typed at the Mac mends.
NONE_KNOWN = "none known"


@dataclass(frozen=True, slots=True)
class NotInUse:
    """Why runs would not take the config a settings file makes, and the fix.

    `in_rollout` says the config is the one in use, and a candidate in
    rollout is why.
    """

    why: str
    fix: str
    in_rollout: bool = False


def in_use_wrong(store: Path, settings: Path) -> NotInUse | None:
    """Say why runs would not all take the config `settings` makes, or None.

    It only reads. The `config` commands first do the writes into your own
    folder that the last move still owes, so before any of them has run
    your folder can lag the config in use. Then this says they differ,
    and `config use`, which does those writes first, makes them agree.
    """
    rows = asyncio.run(rollout_ledger(str(store)).rows())
    if isinstance(rows, Failure):
        why = f"The trial's rollout ledger could not be read: {rows.message}"
        return NotInUse(why, NONE_KNOWN)
    draft = read_draft(settings)
    if isinstance(draft, str):
        return NotInUse(f"{settings.name} does not load: {draft}", NONE_KNOWN)
    refused = refused_config(draft.record)
    if refused is not None:
        why = f"{settings.name} makes a config that cannot be used: {refused.message}"
        return NotInUse(why, NONE_KNOWN)
    return _state_wrong(rollout_state(rows), settings, config_record_id(draft.record))


def _state_wrong(state: RolloutState, settings: Path, made: str) -> NotInUse | None:
    if state.active != made:
        in_use = "none" if state.active is None else state.active[:LEAST_PREFIX]
        why = (
            f"The config in use is {in_use}, not {made[:LEAST_PREFIX]},"
            f" the one {settings.name} makes."
        )
        return NotInUse(why, _typed(settings, "config use"))
    rollout = state.rollout
    if rollout is not None:
        # `config use` would find your draft already in use and end nothing.
        why = (
            f"The candidate {rollout.candidate[:LEAST_PREFIX]} is in rollout,"
            f" at {rollout.stage}, so some runs would take it."
        )
        withdraw = _typed(settings, "loop withdraw")
        return NotInUse(why, f"wait until it is promoted, or type: {withdraw}", True)
    return None


def _typed(settings: Path, command: str) -> str:
    # The settings file sits in the clone the line is run from.
    clone = settings.parent
    return f"cd {clone} && uv run lamplighter --config {settings} {command}"
