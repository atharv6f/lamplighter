"""Your draft put in use by hand: stored, then named by an override row you approved.

The draft is the settings file's behaviour tables and your own folder.
It is stored first, then one `override` row makes it the config in use.
A kill between the two leaves a stored config that no row names, which
changes nothing. When another row made a config active since the rows
were read, the ledger refuses the override, and nothing is in use that
you did not see.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.config_record import Draft, DraftReader, draft_now, read_draft
from lamplighter.app.folder_writes import owed_writes
from lamplighter.ports import (
    Approval,
    Clock,
    ConfigStore,
    Failure,
    FromChat,
    IdSource,
    JsonObject,
    OverrideBody,
    OverrideRow,
    RolloutLedger,
    RolloutRow,
    RolloutState,
    canonical_json,
    config_record_id,
    rollout_state,
    utc_text,
)

SOURCE = "draft_in_use"


@dataclass(frozen=True)
class VersionStores:
    """Where the version in use and your draft are kept.

    `settings` is the settings file and `own_dir` your own folder, which
    together are your draft. `configs` holds every stored config, and
    `rollout` the rows that say which one is in use. `writes_done` names
    the row whose writes into your folder are done. `revision` is the
    code's revision, saved on each row. `finishes_owed` says a read first
    does the writes a promotion still owes your folder: the service does,
    and the reader, which writes nothing, reads them as they are saved.
    """

    settings: Path
    own_dir: Path
    writes_done: Path
    configs: ConfigStore
    rollout: RolloutLedger
    ids: IdSource
    clock: Clock
    revision: str
    finishes_owed: bool = True


@dataclass(frozen=True, slots=True)
class VersionNow:
    """The rows, what they add up to, the config in use, and your draft.

    `active` is None before any config was put in use. `draft` is a
    string, saying why, when the draft does not load.
    """

    rows: Sequence[RolloutRow]
    state: RolloutState
    active: JsonObject | None
    draft: Draft | str


async def finish_owed(stores: VersionStores) -> Failure | None:
    """Do the writes into your folder that the last row making a config active owes.

    A promotion owes the skills and tool descriptions it changed. Without
    them a promoted text would read as a hand edit of your draft, and an
    act that put the draft in use would put the old text back. A file that
    could not be written is the drive's failure.
    """
    rows = await stores.rollout.rows()
    if isinstance(rows, Failure):
        return rows
    writes = await owed_writes(
        rows, stores.configs, stores.own_dir, stores.writes_done, stores.ids
    )
    if isinstance(writes, Failure):
        return writes
    if writes.failed:
        return Failure(
            kind="unavailable",
            effect="none",
            message="; ".join(writes.failed),
            source=SOURCE,
        )
    return None


async def version_now(
    stores: VersionStores, read: DraftReader = draft_now
) -> VersionNow | Failure:
    """Read the rows, the config in use and your draft, after any owed writes.

    `read` reads the draft: from its files now, unless a caller shares
    one reading among its parts.
    """
    if stores.finishes_owed:
        owed = await finish_owed(stores)
        if owed is not None:
            return owed
    rows = await stores.rollout.rows()
    if isinstance(rows, Failure):
        return rows
    state = rollout_state(rows)
    active: JsonObject | None = None
    if state.active is not None:
        found = await stores.configs.get(state.active)
        if isinstance(found, Failure):
            return found
        active = found
    return VersionNow(rows, state, active, await read(stores.settings))


def draft_hash(draft: JsonObject, active: str | None) -> str:
    """Give the mark of your draft as you saw its difference from the config in use.

    It names both, since the difference changes when either does.
    """
    both = canonical_json([config_record_id(draft), active])
    return hashlib.sha256(both.encode("utf-8")).hexdigest()


async def put_in_use(
    stores: VersionStores,
    draft: JsonObject,
    previous: str | None,
    reason: str,
    from_chat: FromChat | None = None,
) -> str | Failure:
    """Store the draft and make it the config in use, approved by you.

    `previous` is the config in use as it was read, and `from_chat` the ask in
    a chat it came from, if one did. Gives the new config's
    id, the store's refusal of the draft, or the ledger's refusal when a
    config other than `previous` is in use now, each `invalid_input`.
    """
    config_id = await stores.configs.put(draft)
    if isinstance(config_id, Failure):
        return config_id
    row = OverrideRow(
        kind="override",
        row_id=stores.ids.new_id(),
        at=utc_text(stores.clock.now()),
        by="you",
        code_revision=stores.revision,
        body=OverrideBody(
            config=config_id,
            previous=previous,
            candidate=None,
            reason=reason,
            unmeasured=False,
            approved_by=Approval(kind="you", rule=None),
            from_chat=from_chat,
        ),
    )
    refused = await stores.rollout.append(row)
    if refused is not None:
        return refused
    return config_id


async def settings_in_use(stores: VersionStores, reason: str) -> str | Failure:
    """Put what the settings hold now in use, and give its id. Nothing if it is already.

    The draft is read as `config use` reads it. One that does not load is
    `needs_user`, and a store that refuses is as `put_in_use` gives it.
    """
    draft = read_draft(stores.settings)
    if isinstance(draft, str):
        return Failure(
            kind="needs_user",
            effect="none",
            message=f"Your settings do not load: {draft}",
            source=SOURCE,
        )
    rows = await stores.rollout.rows()
    if isinstance(rows, Failure):
        return rows
    active = rollout_state(rows).active
    config_id = config_record_id(draft.record)
    if config_id == active:
        return config_id
    return await put_in_use(stores, draft.record, active, reason)


async def settings_in_use_again(stores: VersionStores, reason: str) -> Failure | None:
    """Put what the settings hold now in use, where a config is in use already.

    The writes a promotion still owes your folder are done first. Without them the
    text it changed would go back to the old one.
    """
    owed = await finish_owed(stores)
    if owed is not None:
        return owed
    rows = await stores.rollout.rows()
    if isinstance(rows, Failure):
        return rows
    if rollout_state(rows).active is None:
        return None
    used = await settings_in_use(stores, reason)
    return used if isinstance(used, Failure) else None
