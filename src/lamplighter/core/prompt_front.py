"""The front of every prompt: the tools and the system texts, the same at every step.

The front is built once from the settings and your own folder. It holds
no date, no id and no count that grows, so the provider's cache of it
holds from one step to the next. Pure.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.harness_texts import AUTHORITY_ORDER, LOAD_SKILL_LINE
from lamplighter.ports import ToolSpec, to_plain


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


def front_digest(front: Front) -> str:
    """Give a hash of the front's tools and texts, saved on each request.

    A provider may sign a reply's reasoning with the front it was made
    under, so the builder sends that reasoning back only under the same one.
    """
    plain = json.dumps(
        to_plain(front), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()


def front_texts(
    system: str, instructions: str | None, skills: Sequence[SkillEntry]
) -> tuple[str, ...]:
    """Give the system texts: the system prompt, the order of authority, your
    standing instructions and the skills index, in that order.

    A text that would be empty is left out: instructions that are None or
    only spaces and line breaks, and the index when there is no skill.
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
    return tuple(texts)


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
