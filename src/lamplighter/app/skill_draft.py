"""One skill's files in a stored config, and its SKILL.md in your own folder.

The Skills page and the tool that changes a skill from a chat both write a
skill this way.
"""

import asyncio
from collections.abc import Mapping
from typing import cast

from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.folder_writes import put_own_file, write_own_file
from lamplighter.app.own_files import SHARED_FILE, SKILL_FILE, SKILLS
from lamplighter.app.skill_header import SkillFile, read_skill_file, turned_on
from lamplighter.ports import DeletedStore, Failure, JsonObject, thing_name


def is_kept(text: str) -> bool:
    """Say whether a SKILL.md is one that only a model on this Mac may read."""
    read = read_skill_file(text)
    return isinstance(read, SkillFile) and read.kept_here


async def remove_skill_files(
    stores: VersionStores, name: str, files: Mapping[str, str]
) -> Failure | None:
    """Take the skill's files out of your folder, each where it still holds its text.

    SKILL.md goes last, so a kill part way leaves a skill that still loads, which a
    repeat finds and removes the rest of.
    """
    for path in sorted(files, key=lambda path: path == SKILL_FILE):
        written = await asyncio.to_thread(
            write_own_file,
            stores.own_dir,
            f"{SKILLS}/{name}/{path}",
            files[path],
            None,
            stores.ids,
        )
        if isinstance(written, Failure):
            return written
    return None


async def name_of_deleted(deleted: DeletedStore, name: str) -> str | None | Failure:
    """Say why the name can't be a new skill's: a skill you deleted had it.

    A name is a skill's id, and an id is never used for another thing.
    """
    skill = thing_name("skill", name)
    known = None if skill is None else await deleted.get(skill)
    if known is None or isinstance(known, Failure):
        return known
    if known.emptied_at is None:
        return f"You deleted a skill named {name}. Bring it back, or pick another name."
    return f"You had a skill named {name}. Pick another name."


def open_skills(record: JsonObject) -> frozenset[str]:
    """Give the name of each skill of which every model may read some text."""
    return frozenset(
        name
        for name in _skills_of(record)
        if SHARED_FILE in (files := skill_files(record, name))
        or not is_kept(files[SKILL_FILE])
    )


def skill_files(record: JsonObject, name: str) -> dict[str, str]:
    """Give the skill's files by their path in its folder, none when it isn't there."""
    skill = _skills_of(record).get(name)
    return {} if skill is None else dict(cast(Mapping[str, str], skill["files"]))


def with_skill_text(record: JsonObject, name: str, text: str) -> JsonObject:
    """Give the record with the skill's SKILL.md as `text`, its other files kept.

    A text kept on this Mac that takes the place of one every model may read has
    that one beside it, so the chats and the jobs that used it go on with it.
    """
    files = skill_files(record, name)
    old = files.get(SKILL_FILE)
    shared = files.pop(SHARED_FILE, None)
    if is_kept(text):
        shared = shared if old is None or is_kept(old) else turned_on(old)
        if shared is not None:
            files[SHARED_FILE] = shared
    files[SKILL_FILE] = text
    return {**record, "skills": {**_skills_of(record), name: {"files": files}}}


def with_skill_files(
    record: JsonObject, name: str, changed: Mapping[str, str]
) -> JsonObject:
    """Give the record with these files of the skill changed, its others kept."""
    files = {**skill_files(record, name), **changed}
    return {**record, "skills": {**_skills_of(record), name: {"files": files}}}


def without_skill(record: JsonObject, name: str) -> JsonObject:
    """Give the record with no skill of that name."""
    skills = {key: value for key, value in _skills_of(record).items() if key != name}
    return {**record, "skills": skills}


async def write_skill_text(
    stores: VersionStores, name: str, old: str | None, new: str
) -> Failure | None:
    """Write the skill's SKILL.md in your folder, where it still holds `old`.

    A file that changed since it was read is left as it is, which only
    reading your draft again shows. A drive that fails is the failure. The text
    for every model beside it is written as `with_skill_text` has it.
    """
    was_kept = old is not None and is_kept(old)
    if is_kept(new) and not was_kept:
        # First, so a kill between the two leaves a skill that is as it was.
        shared = None if old is None else turned_on(old)
        failed = await _write_shared(stores, name, shared)
        if failed is not None:
            return failed
    path = f"{SKILLS}/{name}/{SKILL_FILE}"
    written = await asyncio.to_thread(
        write_own_file, stores.own_dir, path, old, new, stores.ids
    )
    if isinstance(written, Failure):
        return written
    return await _write_shared(stores, name, None) if not is_kept(new) else None


async def _write_shared(
    stores: VersionStores, name: str, text: str | None
) -> Failure | None:
    path = f"{SKILLS}/{name}/{SHARED_FILE}"
    return await asyncio.to_thread(put_own_file, stores.own_dir, path, text, stores.ids)


def _skills_of(record: JsonObject) -> Mapping[str, JsonObject]:
    return cast(Mapping[str, JsonObject], record["skills"])
