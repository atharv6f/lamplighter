"""What your settings page shows of your versions: the draft and the one in use.

The settings' mark hashes it with your own settings, so a client holding
the page hears it move when the draft's rules or instructions change, or
another version goes in use.
"""

import asyncio
from pathlib import Path
from typing import cast

from lamplighter.app.config_record import Draft, read_draft
from lamplighter.ports import Failure, RolloutLedger
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.rollout_state import rollout_state


async def versions_shown(settings: Path, rollout: RolloutLedger) -> JsonValue | Failure:
    """Give the draft's policy and instructions, and the id of the version in use.

    `settings` is the settings file, read with your own folder as your
    draft. A draft that does not load is shown as why, as the page shows it.
    """
    rows = await rollout.rows()
    if isinstance(rows, Failure):
        return rows
    # Reading the draft reads files: it runs beside the loop, not in it.
    draft = await asyncio.to_thread(_draft, settings)
    return {"draft": _draft_shown(draft), "in_use": rollout_state(rows).active}


def _draft(settings: Path) -> Draft | str:
    # A settings file moved or taken away while the service runs is shown
    # as a draft that does not load, as one that does not parse is.
    try:
        return read_draft(settings)
    except OSError as error:
        return f"The settings file does not read: {error.strerror}."


def _draft_shown(draft: Draft | str) -> JsonValue:
    if isinstance(draft, str):
        return {"problem": draft}
    tables = cast(JsonObject, draft.record["settings"])
    return {"policy": tables["policy"], "instructions": draft.record["instructions"]}
