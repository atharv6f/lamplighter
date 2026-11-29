"""A stored config shown as named files, so that two configs can be compared."""

import difflib
import json
from collections.abc import Mapping
from typing import cast

from lamplighter.app.own_files import INSTRUCTIONS, SKILLS, TOOLS
from lamplighter.ports import JsonObject


def config_files(record: JsonObject) -> dict[str, str]:
    """Give each part of a stored record as a file: its name and its text.

    Each behaviour table is `settings/<table>.json`, as JSON with two
    spaces of indent and sorted keys. The texts have the names your own
    folder gives them: AGENTS.md, `skills/<name>/<path>` and
    `tools/<tool>.md`. A record without AGENTS.md has no file of that name.
    """
    files: dict[str, str] = {}
    settings = cast(Mapping[str, object], record["settings"])
    for table, value in settings.items():
        text = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False)
        files[f"settings/{table}.json"] = text + "\n"
    instructions = record["instructions"]
    if isinstance(instructions, str):
        files[INSTRUCTIONS] = instructions
    skills = cast(Mapping[str, Mapping[str, Mapping[str, str]]], record["skills"])
    for name, skill in skills.items():
        for path, text in skill["files"].items():
            files[f"{SKILLS}/{name}/{path}"] = text
    descriptions = cast(Mapping[str, str], record["tool_descriptions"])
    for tool, text in descriptions.items():
        files[f"{TOOLS}/{tool}.md"] = text
    return dict(sorted(files.items()))


def changed_files(old: Mapping[str, str], new: Mapping[str, str]) -> list[str]:
    """Give, in order, the names of the files that differ or that one side lacks."""
    return sorted(name for name in {*old, *new} if old.get(name) != new.get(name))


def files_diff(
    old_name: str, old: Mapping[str, str], new_name: str, new: Mapping[str, str]
) -> str:
    """Give the unified diff of each changed file, each path after its side's name.

    A file that one side lacks is diffed against no lines, so its whole
    text shows as taken out or put in.
    """
    lines: list[str] = []
    for name in changed_files(old, new):
        lines.extend(
            difflib.unified_diff(
                _lines(old.get(name)),
                _lines(new.get(name)),
                fromfile=f"{old_name}/{name}",
                tofile=f"{new_name}/{name}",
            )
        )
    return "".join(lines)


def _lines(text: str | None) -> list[str]:
    if text is None:
        return []
    lines = text.splitlines(keepends=True)
    # A last line with no newline would run into the next diff's header.
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n\\ No newline at end of file\n"
    return lines
