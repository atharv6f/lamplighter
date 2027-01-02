"""The load_skill tool: the instructions of one of your skills, or a reference of it.

It serves the text read from your own folder when the settings were read,
never the file on disk at the time of the call, so what the model reads
always matches the config id.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from lamplighter.ports import JsonObject, JsonValue, ToolResult, ToolSpec

NAME = "load_skill"

SPEC = ToolSpec(
    name=NAME,
    description=(
        "Load the instructions of one of your skills, by its name from the list of"
        " available skills."
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "file": {
                "type": "string",
                "description": (
                    "A file of that skill's references folder to load instead, named as"
                    " its instructions give it."
                ),
            },
        },
        "required": ["name"],
        "additionalProperties": False,
    },
)


@dataclass(frozen=True, slots=True)
class LoadableSkill:
    """One skill as the tool serves it: its name, its body and its references.

    `references` are pairs of a file name and its text, sorted by name.
    `outside` says some of its words were written after a chat had read text
    from outside, so loading it marks the session that does. `by_others` says
    someone else wrote it, which marks the session too.
    """

    name: str
    body: str
    references: tuple[tuple[str, str], ...]
    outside: bool = False
    by_others: bool = False


def loaded_skill(skills: Sequence[LoadableSkill], arguments: JsonObject) -> ToolResult:
    """Give a skill's body, or one of its references, or an error result."""
    by_name = {skill.name: skill for skill in skills}
    name, file = arguments.get("name"), arguments.get("file")
    skill = by_name.get(name) if isinstance(name, str) else None
    if skill is None:
        return ToolResult(
            f"There is no skill named {name}. {_known(by_name)}",
            is_error=True,
            effect="none",
            clean=True,
        )
    text, found = _asked_for(skill, file)
    return ToolResult(
        text,
        is_error=not found,
        effect="none",
        clean=not (found and skill.outside),
        others_skill=skill.name if found and skill.by_others else None,
    )


def _known(names: Iterable[str]) -> str:
    listed = ", ".join(sorted(names))
    return f"The skills are: {listed}." if listed else "There are no skills yet."


def _asked_for(skill: LoadableSkill, file: JsonValue) -> tuple[str, bool]:
    # The text the call asked for, and whether the skill has it.
    if file is None:
        return body_text(skill), True
    for reference, text in skill.references:
        if reference == file:
            return reference_text(skill.name, reference, text), True
    missing = f"The skill {skill.name} has no reference named {file}."
    return f"{missing} {_references(skill)}", False


def body_text(skill: LoadableSkill) -> str:
    """Give the result of loading a skill: its body, wrapped, and its references."""
    return (
        f'<skill_content name="{skill.name}">\n{skill.body}\n</skill_content>\n'
        f"{_references(skill)}"
    )


def reference_text(skill_name: str, file: str, text: str) -> str:
    """Give the result of loading one reference of a skill, wrapped."""
    return (
        f'<skill_reference skill="{skill_name}" file="{file}">\n{text}\n'
        "</skill_reference>"
    )


def _references(skill: LoadableSkill) -> str:
    if not skill.references:
        return "This skill has no references."
    names = ", ".join(name for name, _ in skill.references)
    return f"Its references, loaded with file: {names}."
