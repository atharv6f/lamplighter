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
from lamplighter.ports import Failure, JsonObject


def skill_files(record: JsonObject, name: str) -> dict[str, str]:
    """Give the skill's files by their path in its folder, none when it isn't there."""
    skill = _skills_of(record).get(name)
    return {} if skill is None else dict(cast(Mapping[str, str], skill["files"]))


def with_skill_text(record: JsonObject, name: str, text: str) -> JsonObject:
    """Give the record with the skill's SKILL.md as `text`, its other files kept."""
    return with_skill_files(
        record, name, {**skill_files(record, name), SKILL_FILE: text}
    )


def with_skill_files(
    record: JsonObject, name: str, files: Mapping[str, str]
) -> JsonObject:
    """Give the record with these as the skill's files, each by its path."""
    skill: JsonObject = {"files": dict(files)}
    return {**record, "skills": {**_skills_of(record), name: skill}}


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


def _skills_of(record: JsonObject) -> Mapping[str, JsonObject]:
    return cast(Mapping[str, JsonObject], record["skills"])
