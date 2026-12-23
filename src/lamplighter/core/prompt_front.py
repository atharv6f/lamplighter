"""The front of every prompt: the tools and the system texts, the same at every step.

The front is built once from the settings and your own folder, and the
name of the model that answers is added to it. It holds no date and no
count that grows, and no id but a coding run's copy's, which stays the
same for the run, so the provider's cache of it holds from one step to the
next. Pure.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.harness_texts import (
    ABOUT_LAMPLIGHTER,
    AUTHORITY_ORDER,
    LOAD_SKILL_LINE,
    MODEL_AT_A_PROVIDER,
    MODEL_ON_THIS_MAC,
    WHICH_MODEL,
)
from lamplighter.core.route_table import NamedModel
from lamplighter.ports import ToolSpec

# The texts of the front that come with the code and not with the settings.
# The config id hashes them, so a run is never carried on under other ones
# after an upgrade changes them.
FIXED_TEXTS = (
    AUTHORITY_ORDER,
    LOAD_SKILL_LINE,
    ABOUT_LAMPLIGHTER,
    MODEL_ON_THIS_MAC,
    MODEL_AT_A_PROVIDER,
    WHICH_MODEL,
)


@dataclass(frozen=True, slots=True)
class SkillEntry:
    """One skill in the index: its name and its description, from its header."""

    name: str
    description: str


@dataclass(frozen=True, slots=True)
class Front:
    """The tools, sorted by name, and the system texts in their order."""

    tools: tuple[ToolSpec, ...]
    system: tuple[str, ...]


def front_texts(
    system: str, instructions: str | None, skills: Sequence[SkillEntry]
) -> tuple[str, ...]:
    """Give the system texts: the system prompt, the order of authority, your
    standing instructions, the skills index and the facts about Lamplighter,
    in that order.

    A text that would be empty is left out: instructions that are None or
    only spaces and line breaks, and the index when there is no skill.
    The facts come after your files, since yours are about the work and the
    facts are only for reference, and they stay the same for every run of a
    code revision, so a session's memory index can still be put last.
    The texts are put in as they are, and nothing in them is escaped,
    because the model reads them and no parser does.
    """
    texts = [system, AUTHORITY_ORDER]
    if instructions is not None and instructions.strip():
        texts.append(
            f"<standing_instructions>\n{instructions}\n</standing_instructions>"
        )
    if skills:
        texts.append(skills_index(skills))
    texts.append(ABOUT_LAMPLIGHTER)
    return tuple(texts)


def model_text(model: NamedModel) -> str:
    """Give the system text that tells `model` its own name, and where it runs.

    It goes in when a request is built, since only then is it known which
    model answers: a chat may have its own, Private changes it, and a backup
    may take over. A provider keeps each model's cache apart, so a front that
    differs from one model to the next costs no cache that a switch would
    not have lost.
    """
    where = MODEL_ON_THIS_MAC if model.profile.stays_on_mac else MODEL_AT_A_PROVIDER
    name = model.label or model.profile.model
    return f"{where.format(name=name)} {WHICH_MODEL}"


def skills_index(skills: Sequence[SkillEntry]) -> str:
    """Give the index of the skills, one line each, sorted by name."""
    lines = [
        f"<skill><name>{skill.name}</name><description>{skill.description}"
        "</description></skill>"
        for skill in sorted(skills, key=lambda skill: skill.name)
    ]
    return "\n".join(
        ["<available_skills>", *lines, "</available_skills>", LOAD_SKILL_LINE]
    )
