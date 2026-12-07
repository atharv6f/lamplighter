"""The front of every prompt: the tools and the system texts, the same at every step.

The front is built from the settings and your own folder, and the line
after the facts from the tools each request is sent. It holds
no date and no count that grows, and no id but a coding run's copy's,
which stays the same for the run, so the provider's cache of it holds
from one step to the next. Pure.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.connector_grant import LOAD_TOOLS
from lamplighter.core.harness_texts import (
    ABOUT_LAMPLIGHTER,
    AUTHORITY_ORDER,
    LOAD_SKILL_LINE,
    TOOLS_THE_FACTS_NAME,
    not_in_this_session,
)
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import ToolSpec

# The texts of the front that come with the code and not with the settings.
# The config id hashes them, so a run is never carried on under other ones
# after an upgrade changes them. The line that names the tools a session
# lacks is made from the tool list, which the id hashes too, and from the
# last text here, which holds its wording and every name it can list.
FIXED_TEXTS = (
    AUTHORITY_ORDER,
    LOAD_SKILL_LINE,
    ABOUT_LAMPLIGHTER,
    not_in_this_session(TOOLS_THE_FACTS_NAME),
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


def told_what_it_lacks(front: Front, can_load: bool) -> Front:
    """Give the front with a line after the facts naming the tools they name
    that the front's tools lack.

    The line is made from the tools the request is sent, so a review, which
    has no memory, or a rehearsal, which cannot propose, is told so.
    `load_tools` is listed only while some set is not loaded yet, so it
    counts as there whenever the run `can_load` one, that is when it is
    granted a set it did not load from the start, and the line stays the
    same at every step. A front with no facts, as a sub-run's, or that
    lacks none of their tools, is given back as it is.
    """
    if ABOUT_LAMPLIGHTER not in front.system:
        return front
    there = {tool.name for tool in front.tools}
    if can_load:
        there.add(LOAD_TOOLS)
    lacking = [name for name in TOOLS_THE_FACTS_NAME if name not in there]
    if not lacking:
        return front
    at = front.system.index(ABOUT_LAMPLIGHTER) + 1
    told = (*front.system[:at], not_in_this_session(lacking), *front.system[at:])
    return Front(front.tools, told)


def can_load_a_set(spec: RunSpec) -> bool:
    """Say whether a run is granted a connector set it did not load from the start."""
    return any(each.name not in spec.preloaded_sets for each in spec.connector_sets)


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
