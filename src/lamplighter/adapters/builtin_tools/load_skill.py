"""The load_skill tool: the instructions of one of your skills, or a reference of it.

It serves the text read from your own folder when the settings were read,
never the file on disk at the time of the call, so what the model reads
always matches the config id.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import JsonObject, ToolResult, ToolSpec

NAME = "load_skill"

SPEC = ToolSpec(
    name=NAME,
    description=(
        "Load the instructions of one of your skills, by its name from the list of"
        " available skills. With file, load one file from that skill's references"
        " folder instead, by the name its instructions give."
    ),
    arguments_schema={
        "type": "object",
        "properties": {"name": {"type": "string"}, "file": {"type": "string"}},
        "required": ["name"],
        "additionalProperties": False,
    },
)


@dataclass(frozen=True, slots=True)
class LoadableSkill:
    """One skill as the tool serves it: its name, its body and its references.

    `references` are pairs of a file name and its text, sorted by name.
    """

    name: str
    body: str
    references: tuple[tuple[str, str], ...]


def load_skill(skills: Sequence[LoadableSkill], arguments: JsonObject) -> ToolResult:
    """Give a skill's body, or one of its references, or an error result."""
    by_name = {skill.name: skill for skill in skills}
    name, file = arguments.get("name"), arguments.get("file")
    skill = by_name.get(name) if isinstance(name, str) else None
    if skill is None:
        known = ", ".join(sorted(by_name))
        return ToolResult(
            f"There is no skill named {name}. The skills are: {known}.", True, "none"
        )
    if file is None:
        return ToolResult(body_text(skill), False, "none")
    for reference, text in skill.references:
        if reference == file:
            return ToolResult(
                reference_text(skill.name, reference, text), False, "none"
            )
    return ToolResult(
        f"The skill {skill.name} has no reference named {file}. {_references(skill)}",
        True,
        "none",
    )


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
