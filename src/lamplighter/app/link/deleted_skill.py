"""Keeping a skill you deleted, and putting it back in use.

A deleted skill's files stay in the last config in use that held it, so what
is kept is that config's id. Bringing the skill back writes its files into
your folder and puts your draft in use, as saving a skill does.
"""

import asyncio
from collections.abc import Mapping

from lamplighter.app.config_record import Draft
from lamplighter.app.draft_in_use import VersionNow, VersionStores, version_now
from lamplighter.app.folder_writes import write_own_file
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link.act_runner import Plan, Saved
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.draft_act import DraftChange, draft_plan
from lamplighter.app.own_files import SKILL_FILE, SKILLS
from lamplighter.app.skill_draft import skill_files, with_skill_files
from lamplighter.app.skill_history import puts_in_use, skill_texts
from lamplighter.core.link import marked
from lamplighter.ports import (
    ActChange,
    ByYou,
    DeletedThing,
    Failure,
    ThingName,
    thing_name,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import DeletedBringBackReturns


def skill_set_aside(context: LinkContext, name: str, config: str) -> ActChange:
    """Give the change that keeps a skill, whose files the config `config` holds."""
    at = utc_text(context.clock.now())
    # A skill is never private: every run may load it.
    thing = DeletedThing(
        ThingName("skill", name), name, False, at, kept={"config": config}
    )
    return ActChange(set_aside=(thing,))


async def skill_not_kept(
    context: LinkContext, stores: VersionStores, now: VersionNow, name: str
) -> ActChange | None | Failure:
    """Give the change that keeps a skill gone from use and not kept, or None.

    A kill between the removal of a skill's files and the save leaves such a
    skill, and the act's repeat keeps it with this. One deleted before may
    have been made again by hand since, and then it is kept anew.
    """
    skill = thing_name("skill", name)
    if skill is None:
        return None
    known = await context.own.get(KeptThings).store.get(skill)
    if isinstance(known, Failure):
        return known
    for put in reversed(puts_in_use(now.rows)):
        record = await stores.configs.get(put.config)
        if isinstance(record, Failure):
            return record
        if name in skill_texts(record):
            if known is not None and put.at <= known.at:
                return None
            return skill_set_aside(context, name, put.config)
    return None


async def refused_as_deleted(
    context: LinkContext, now: VersionNow, name: str
) -> Refusal | None | Failure:
    """Refuse a skill that isn't in use under the name of one you deleted.

    A name is a skill's id, and an id is never used for another thing.
    """
    skill = thing_name("skill", name)
    # One you made again by hand, in its folder, is in use and yours to change.
    in_use = now.active is not None and name in skill_texts(now.active)
    if skill is None or in_use:
        return None
    known = await context.own.get(KeptThings).store.get(skill)
    if known is None or isinstance(known, Failure):
        return known
    if known.emptied_at is None:
        return refusal(
            "bad_skill",
            f"You deleted a skill named {name}. Bring it back, or pick another name.",
        )
    return refusal("bad_skill", f"You had a skill named {name}. Pick another name.")


async def skills_in_use(context: LinkContext) -> frozenset[str] | Failure:
    """Give the name of each skill in use now."""
    stores = context.own.find(VersionStores)
    if stores is None:
        return frozenset()
    now = await version_now(stores, context.draft)
    if isinstance(now, Failure):
        return now
    return frozenset() if now.active is None else frozenset(skill_texts(now.active))


async def bring_back_skill(
    context: LinkContext, thing: DeletedThing, by: ByYou
) -> Plan | Refusal | Failure:
    """Plan writing a deleted skill's files into your folder, then your draft in use."""
    del by
    stores, name = version_stores(context), thing.name.id
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    if not isinstance(now.draft, Draft):
        return refusal(
            "changed_since_shown",
            f"Your draft does not load, so nothing changed: {now.draft} Look again.",
        )
    # The skill's own delete saved the config's id.
    record = await stores.configs.get(str(thing.kept["config"]))
    if isinstance(record, Failure):
        return record
    files = skill_files(record, name)
    there = skill_files(now.draft.record, name)
    if any(files.get(path) != text for path, text in there.items()):
        return refusal(
            "changed_since_shown",
            f"Your folder has another skill named {name}. Look again.",
        )

    async def write() -> Refusal | Failure | None:
        return await _write_files(stores, name, files)

    result = DeletedBringBackReturns(at_pos=0)
    change = DraftChange(
        after=with_skill_files(now.draft.record, name, files),
        write=write,
        result=Saved(ActChange(restore=(thing.name,)), result),
        lines=(marked(f"Your skill {name} goes back in use.", "harness"),),
    )
    return draft_plan(context, now, now.draft, None, change)


async def _write_files(
    stores: VersionStores, name: str, files: Mapping[str, str]
) -> Failure | None:
    # SKILL.md goes last, so a kill part way leaves no skill that loads
    # without the files it names. A file that is there already is left as it
    # is, and the draft is read again before it goes in use.
    for path in sorted(files, key=lambda path: path == SKILL_FILE):
        written = await asyncio.to_thread(
            write_own_file,
            stores.own_dir,
            f"{SKILLS}/{name}/{path}",
            None,
            files[path],
            stores.ids,
        )
        if isinstance(written, Failure):
            return written
    return None
