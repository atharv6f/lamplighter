"""One skill's files in a stored config, and its SKILL.md in your own folder.

The Skills page and the tool that changes a skill from a chat both write a
skill this way.
"""

import asyncio
from collections.abc import Mapping
from typing import cast

from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.folder_writes import write_own_file
from lamplighter.app.own_files import SKILL_FILE, SKILLS
from lamplighter.ports import DeletedStore, Failure, JsonObject, thing_name


def skill_files(record: JsonObject, name: str) -> dict[str, str]:
    """Give the skill's files by their path in its folder, none when it isn't there."""
    skill = _skills_of(record).get(name)
    return {} if skill is None else dict(cast(Mapping[str, str], skill["files"]))


def with_skill_text(record: JsonObject, name: str, text: str) -> JsonObject:
    """Give the record with the skill's SKILL.md as `text`, its other files kept."""
    return with_skill_files(record, name, {SKILL_FILE: text})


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
    reading your draft again shows. A drive that fails is the failure.
    """
    path = f"{SKILLS}/{name}/{SKILL_FILE}"
    written = await asyncio.to_thread(
        write_own_file, stores.own_dir, path, old, new, stores.ids
    )
    return written if isinstance(written, Failure) else None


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


def _skills_of(record: JsonObject) -> Mapping[str, JsonObject]:
    return cast(Mapping[str, JsonObject], record["skills"])
