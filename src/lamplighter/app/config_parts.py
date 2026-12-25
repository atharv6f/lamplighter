"""The parts in which two versions of how Lamplighter behaves differ.

A part is one behaviour table of the settings, the instructions, one
skill or one tool's description. Each part that differs is given twice:
as the value the level of a change reads, and as the text you are shown.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast

from lamplighter.app.model_settings import read_model_behaviour
from lamplighter.app.own_files import SKILL_FILE
from lamplighter.core.link import Difference
from lamplighter.core.link.levels_draft import (
    INSTRUCTIONS,
    SKILL,
    TOOL_DESCRIPTION,
)
from lamplighter.ports import JsonObject, JsonValue, Surface

# A difference of a settings table is named by the table, as the stored
# record's file of it is named.
SETTINGS_FIELD = "settings/"
# The setting for how long a question waits, in the table of the rules.
_WAIT = "approval_minutes"
# Said by a challenge that puts a draft in use while a candidate is tried:
# putting a draft in use by hand ends its rollout.
ENDS_ROLLOUT = (
    "This ends the rollout of the candidate being tried, and puts it out of use."
)


@dataclass(frozen=True, slots=True)
class Part:
    """One part that differs: what it is, its value on each side, and its text.

    `field` names it as the level of a change does. `before` and `after`
    are its values, None on the side that lacks it. `before_text` and
    `after_text` are those values as you are shown them.
    """

    surface: Surface
    target: str
    field: str
    before: JsonValue
    after: JsonValue
    before_text: str | None
    after_text: str | None

    def difference(self) -> Difference:
        """Give the part as the level of a change reads it."""
        return Difference(self.field, self.before, self.after)


def parts_between(old: JsonObject | None, new: JsonObject) -> tuple[Part, ...]:
    """Give each part in which the stored record `new` differs from `old`.

    `old` is None before any version was put in use, so every part of
    `new` is new. The instructions come first, then the settings tables,
    the skills and the tool descriptions, each by name.
    """
    return (
        *_text_parts(
            "instructions", INSTRUCTIONS, _instructions(old), _instructions(new)
        ),
        *_settings_parts(old, new),
        *_text_parts("skill", SKILL, _skills(old), _skills(new)),
        *_text_parts("tool_description", TOOL_DESCRIPTION, _tools(old), _tools(new)),
    )


# The settings' tables in your words, for a line that says one changes.
# Each is plural, as "Your instructions" is. A table this list does not
# name is named as the settings file names it.
_TABLE_WORDS = {
    "policy": "Your rules",
    "models": "Your models",
    "routes": "Your routes for each kind of work",
    "run": "Your limits on a run",
    "tools": "Your tool settings",
    "checks": "Your check settings",
    "context": "Your settings for what a model reads",
    "memory": "Your memory settings",
    "sub_runs": "Your settings for helper runs",
    "browser": "Your browser settings",
    "service": "Your service settings",
    "traces": "Your trace settings",
    "loop": "Your settings for getting better",
    "store": "Your store settings",
}


def part_line(part: Part) -> str:
    """Say in one line what happens to one part that goes in use."""
    waits = _new_wait(part)
    if waits is not None:
        return waits
    what, plural = _part_name(part)
    if part.before is None:
        return f"{what} {'are' if plural else 'is'} new."
    if part.after is None:
        return f"{what} {'are' if plural else 'is'} removed."
    return f"{what} {'change' if plural else 'changes'}."


def _new_wait(part: Part) -> str | None:
    # How long a question waits stands in the table of the rules, and it is
    # no rule: a line about the rules alone would hide that it moves.
    if part.target != "policy" or part.surface != "settings":
        return None
    if not isinstance(part.before, dict) or not isinstance(part.after, dict):
        return None
    was, now = part.before.get(_WAIT), part.after.get(_WAIT)
    if not isinstance(was, int) or not isinstance(now, int) or was == now:
        return None
    line = f"A question waits {_time(now)} for your answer, instead of {_time(was)}."
    if part.before.get("rules") == part.after.get("rules"):
        return line
    return f"Your rules change. {line}"


def _time(minutes: int) -> str:
    # In the largest unit that says it whole: 4320 is "3 days".
    units = (("day", 24 * 60), ("hour", 60), ("minute", 1))
    unit, size = next(each for each in units if minutes % each[1] == 0)
    count = minutes // size
    return f"{count} {unit}" if count == 1 else f"{count} {unit}s"


def _part_name(part: Part) -> tuple[str, bool]:
    # The name, and whether it takes a plural verb.
    match part.surface:
        case "instructions":
            return "Your instructions", True
        case "skill":
            return f"The skill {part.target}", False
        case "tool_description":
            return f"The description of the tool {part.target}", False
        case "settings":
            words = _TABLE_WORDS.get(part.target)
            if words is None:
                return f"The settings table {part.target}", False
            return words, True


def models_on_this_mac(*records: JsonObject | None) -> list[JsonValue]:
    """Give the names of the models that run on this Mac in each record that has them.

    A name that is a model on this Mac in one record and a hosted one in
    another is not given. With a record whose models cannot be read, none
    is, so its routes are read as sending everything off this Mac.
    """
    here: set[str] = set()
    away: set[str] = set()
    for record in records:
        if record is None:
            continue
        settings = cast(Mapping[str, JsonValue], record["settings"])
        try:
            entries = read_model_behaviour(settings.get("models"))
        except ValueError:
            return []
        for entry in entries:
            (here if entry.profile.stays_on_mac else away).add(entry.name)
    names: list[JsonValue] = [*sorted(here - away)]
    return names


def _settings_parts(old: JsonObject | None, new: JsonObject) -> list[Part]:
    before = _settings(old)
    after = _settings(new)
    parts: list[Part] = []
    for table in sorted(before.keys() | after.keys()):
        was, now = before.get(table), after.get(table)
        if was == now:
            continue
        parts.append(
            Part(
                surface="settings",
                target=table,
                field=SETTINGS_FIELD + table,
                before=was,
                after=now,
                before_text=_table_text(was),
                after_text=_table_text(now),
            )
        )
    return parts


def _text_parts(
    surface: Surface,
    field: str,
    before: Mapping[str, str],
    after: Mapping[str, str],
) -> list[Part]:
    return [
        Part(
            surface=surface,
            target=name,
            field=field,
            before=before.get(name),
            after=after.get(name),
            before_text=before.get(name),
            after_text=after.get(name),
        )
        for name in sorted(before.keys() | after.keys())
        if before.get(name) != after.get(name)
    ]


def _settings(record: JsonObject | None) -> Mapping[str, JsonValue]:
    if record is None:
        return {}
    return cast(Mapping[str, JsonValue], record["settings"])


def _instructions(record: JsonObject | None) -> dict[str, str]:
    # Named by the file it is read from, as a stored record's files are.
    if record is None:
        return {}
    text = record["instructions"]
    return {"AGENTS.md": text} if isinstance(text, str) else {}


def _skills(record: JsonObject | None) -> dict[str, str]:
    if record is None:
        return {}
    skills = cast(Mapping[str, Mapping[str, Mapping[str, str]]], record["skills"])
    return {name: skill_text(skill["files"]) for name, skill in skills.items()}


def skill_text(files: Mapping[str, str]) -> str:
    """Give a skill's files as one text: SKILL.md, then each reference by name."""
    text = files[SKILL_FILE]
    for path in sorted(files):
        if path != SKILL_FILE:
            text += f"\n\n== {path} ==\n{files[path]}"
    return text


def _tools(record: JsonObject | None) -> dict[str, str]:
    if record is None:
        return {}
    return dict(cast(Mapping[str, str], record["tool_descriptions"]))


def _table_text(value: JsonValue) -> str | None:
    # As `lamplighter config show` writes a table, so both read the same.
    if value is None:
        return None
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
