"""The capability `configs`: the stored versions, your draft, and putting it in use.

A stored config is one version of how Lamplighter behaves. Your draft is
the settings file's behaviour tables and your own folder. Putting the
draft in use stores it and appends one override row you approved; the
next run that starts takes it, with no restart.

Expected failures, and what each becomes:
- a config id that names no stored config: `no_such`;
- a draft that does not load, or that the store of configs refuses:
  `bad_draft`, with why;
- another config put in use between the read and the override, which the
  rollout ledger refuses: `changed_since_shown`.
Any other failure of a store is a fault.
"""

from collections.abc import Mapping

from lamplighter.app.config_history import stored_configs
from lamplighter.app.config_parts import (
    ENDS_ROLLOUT,
    Part,
    models_on_this_mac,
    part_line,
    parts_between,
)
from lamplighter.app.config_record import Draft, refused_config
from lamplighter.app.draft_in_use import (
    VersionNow,
    VersionStores,
    draft_hash,
    put_in_use,
    version_now,
)
from lamplighter.app.link.act_runner import ActRow, Plan, Unchanged, Written
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.model_catalog import models_as_listed
from lamplighter.app.part_sources import PartSources, part_sources
from lamplighter.core.link import level_of, marked
from lamplighter.core.link.levels_draft import (
    AS_LISTED,
    DRAFT_ROW,
    HELD_CHANGES,
    ON_THIS_MAC,
)
from lamplighter.ports import Failure, JsonObject, config_record_id
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    ConfigDiffParams,
    ConfigDiffReturns,
    ConfigListParams,
    ConfigListReturns,
    ConfigPart,
    ConfigUseDraftParams,
    ConfigUseDraftReturns,
    MarkedText,
)

# The collections whose reads show your draft or the version in use.
VERSION_COLLECTIONS: tuple[CollectionName, ...] = (
    "settings",
    "skills",
    "models",
    "improvement",
)
# How a call names your draft in place of a config's id.
DRAFT = "draft"
# The note on the override row when you give none.
_DRAFT_REASON = "Your draft."


def version_stores(context: LinkContext) -> VersionStores:
    """Give where the version in use and your draft are kept."""
    return context.own.get(VersionStores)


async def config_list(
    context: LinkContext, params: ConfigListParams
) -> ConfigListReturns | Failure:
    """Give every stored config, and how your draft stands against the one in use."""
    del params
    # The place is read first: what is read after it is at least as new.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    ids = await stores.configs.ids()
    if isinstance(ids, Failure):
        return ids
    draft = now.draft
    listed = stored_configs(ids, now.rows, now.state)
    if isinstance(draft, str):
        return ConfigListReturns(
            configs=listed,
            draft_differs=True,
            draft_problem=marked(draft, "harness"),
            at_pos=at_pos,
        )
    refused = refused_config(draft.record)
    return ConfigListReturns(
        configs=listed,
        draft_differs=draft_id_differs(draft, now),
        draft_problem=None if refused is None else marked(refused.message, "harness"),
        draft_hash=draft_hash(draft.record, now.state.active),
        at_pos=at_pos,
    )


async def config_diff(
    context: LinkContext, params: ConfigDiffParams
) -> ConfigDiffReturns | Refusal | Failure:
    """Give each part in which `to` differs from `from`, with who wrote each text."""
    # The place is read first: what is read after it is at least as new.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = await parts_of_versions(context, params.from_, params.to)
    if isinstance(parts, Refusal | Failure):
        return parts
    return ConfigDiffReturns(parts=parts, at_pos=at_pos)


async def parts_of_versions(
    context: LinkContext, first: str, second: str
) -> tuple[ConfigPart, ...] | Refusal | Failure:
    """Give each part in which `second` differs from `first`: your draft or a stored id.

    A version that is not stored, or a draft that does not load, is refused
    with `no_such`.
    """
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    sides: list[JsonObject] = []
    for named in (first, second):
        side = await _version(stores, now, named)
        if isinstance(side, Refusal | Failure):
            return side
        sides.append(side)
    sources = await part_sources(now.rows, stores.configs)
    if isinstance(sources, Failure):
        return sources
    old, new = sides
    facts: JsonObject = {
        HELD_CHANGES: False,
        ON_THIS_MAC: models_on_this_mac(old, new),
        AS_LISTED: models_as_listed(new),
    }
    return tuple(_config_part(part, sources, facts) for part in parts_between(old, new))


async def config_use_draft(
    context: LinkContext, params: ConfigUseDraftParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan putting your draft in use, as you saw its difference from the one in use.

    The challenge lists every part that goes in use, and says when it ends
    the rollout of a candidate. A draft that is the config in use already
    changes nothing.
    """
    del client
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    draft = _usable(now.draft)
    if isinstance(draft, Refusal):
        return draft
    active = now.state.active
    if not draft_id_differs(draft, now):
        # The draft is the config in use, so nothing is stored. A repeat
        # after a kill that came after the override finds it so too.
        return Unchanged(ConfigUseDraftReturns(active=_in_use(active), at_pos=0))
    parts = parts_between(now.active, draft.record)
    reason = params.reason or _DRAFT_REASON

    async def write() -> ConfigUseDraftReturns | Refusal | Failure:
        made = await put_in_use(stores, draft.record, active, reason)
        if isinstance(made, Failure):
            return _refused_put(made)
        # A client holding a page of the version in use hears it moved.
        context.signals.collections_changed(VERSION_COLLECTIONS)
        return ConfigUseDraftReturns(active=made, at_pos=0)

    return Plan(
        way=Written(write),
        state=draft_hash(draft.record, active),
        shown=params.draft_hash,
        statement=_statement(parts, now),
        differences=tuple(part.difference() for part in parts),
    )


def draft_id_differs(draft: Draft, now: VersionNow) -> bool:
    """Say whether your draft is another config than the one in use."""
    return config_record_id(draft.record) != now.state.active


async def _version(
    stores: VersionStores, now: VersionNow, named: str
) -> JsonObject | Refusal | Failure:
    # The record a call names: your draft, or a stored config by its id.
    if named == DRAFT:
        if isinstance(now.draft, str):
            return refusal("no_such", f"Your draft does not load: {now.draft}")
        return now.draft.record
    ids = await stores.configs.ids()
    if isinstance(ids, Failure):
        return ids
    if named not in ids:
        return refusal("no_such", "No stored config has that id.")
    return await stores.configs.get(named)


def _config_part(part: Part, sources: PartSources, facts: JsonObject) -> ConfigPart:
    found = level_of(DRAFT_ROW, (part.difference(),), facts)
    return ConfigPart(
        surface=part.surface,
        target=part.target,
        before=_text(part, part.before_text, sources),
        after=_text(part, part.after_text, sources),
        loosens=found.level != "none",
    )


def _text(part: Part, text: str | None, sources: PartSources) -> MarkedText | None:
    if text is None:
        return None
    return marked(text, sources.source(part.surface, part.target, text))


def _usable(draft: Draft | str) -> Draft | Refusal:
    if isinstance(draft, str):
        return refusal("bad_draft", f"Your draft does not load: {draft}")
    refused = refused_config(draft.record)
    if refused is not None:
        return refusal("bad_draft", refused.message)
    return draft


def _refused_put(failure: Failure) -> Refusal | Failure:
    # The store refuses a draft its checks do not take, and the ledger an
    # override of a config no longer in use. Both are `invalid_input`; the
    # draft was checked already, so the second is the one met here.
    if failure.kind != "invalid_input":
        return failure
    return refusal(
        "changed_since_shown",
        "Another config was put in use since you looked. Look again.",
    )


def _in_use(active: str | None) -> str:
    # A draft with no part to change is the config in use, so one is.
    assert active is not None
    return active


def _statement(parts: tuple[Part, ...], now: VersionNow) -> tuple[MarkedText, ...]:
    lines = [marked(part_line(part), "harness") for part in parts]
    if now.state.rollout is not None:
        # Putting a draft in use by hand ends a rollout, so the yes knows it.
        lines.append(marked(ENDS_ROLLOUT, "harness"))
    return tuple(lines)


READS: Mapping[str, ReadHandler] = {
    "config.list": config_list,
    "config.diff": config_diff,
}

ACTS: Mapping[str, ActRow] = {"config.use_draft": ActRow(handler=config_use_draft)}
