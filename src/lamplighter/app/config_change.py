"""One change a model proposes to a stored config, and the rules it must keep.

A change replaces the text of one file of one surface: a skill's
`SKILL.md`, or a tool's description. It is kept small, so that a change
that passes the bench is one a person can read in a minute, and so that
no change can reach a check, a held-out task or a rule of the loop: none
of those is a surface.
"""

import copy
import difflib
import hashlib
from collections.abc import Mapping, Set
from dataclasses import dataclass
from typing import Any, Literal, cast

from lamplighter.app.config_record import refused_config
from lamplighter.app.own_files import SKILL_FILE
from lamplighter.app.skill_header import SkillFile, name_problem, read_skill_file
from lamplighter.ports import Failure, JsonObject

type ChangedSurface = Literal["skill", "tool_description"]

# Most lines a change may add or take out, counted with no lines of context.
MOST_CHANGED_LINES = 40
MOST_SKILL_CHARS = 4_000
SOURCE = "config_change"


@dataclass(frozen=True, slots=True)
class Change:
    """The new text of one file of a config.

    `target` is the skill's name or the tool's name. `replaces_sha256` is
    the SHA-256 of the text it replaces, or None when the file is new.
    """

    surface: ChangedSurface
    target: str
    replaces_sha256: str | None
    new_text: str


def current_text(
    record: JsonObject, surface: ChangedSurface, target: str
) -> str | None:
    """Give the record's text of the file a change of this surface and target replaces.

    It is a skill's `SKILL.md` or a tool's description, or None when the
    record has none.
    """
    if surface == "skill":
        skills = cast(Mapping[str, Mapping[str, Mapping[str, str]]], record["skills"])
        skill = skills.get(target)
        return None if skill is None else skill["files"].get(SKILL_FILE)
    descriptions = cast(Mapping[str, str], record["tool_descriptions"])
    return descriptions.get(target)


def apply_change(
    parent: JsonObject, change: Change, tools: Set[str]
) -> JsonObject | Failure:
    """Give the parent record with the change made, or why it is refused.

    `tools` names the tools the code has, the only ones whose description
    may change. The first broken rule answers: the target, the hash of the
    text it replaces, a text that changes nothing, the size of a skill,
    the number of lines changed, and then every rule a stored config
    keeps, which takes in a skill's header and a description's length.
    """
    problem = (
        _target_problem(parent, change.surface, change.target, tools)
        or _parent_problem(parent, change)
        or _same_problem(parent, change)
        or _size_problem(parent, change)
    )
    if problem is not None:
        return _refused(problem)
    child = _with_change(parent, change)
    refused = refused_config(child)
    return child if refused is None else refused


def refused_target(
    parent: JsonObject, surface: ChangedSurface, target: str, tools: Set[str]
) -> Failure | None:
    """Say why no change of this surface may go to this target, or None if one may.

    It is the first rule `apply_change` checks. A command checks it before
    it pays for a model to write a change that could only be refused.
    """
    problem = _target_problem(parent, surface, target, tools)
    return None if problem is None else _refused(problem)


def _target_problem(
    parent: JsonObject, surface: ChangedSurface, target: str, tools: Set[str]
) -> str | None:
    if surface != "skill":
        known = target in tools
        return None if known else f"the code has no tool named {target!r}"
    bad_name = name_problem(target)
    if bad_name is not None:
        return f"the skill target: {bad_name}"
    skills = cast(Mapping[str, Mapping[str, Mapping[str, str]]], parent["skills"])
    files = skills.get(target, {}).get("files", {})
    held = read_skill_file(files.get(SKILL_FILE, ""))
    # The change is written by a model elsewhere, which may not read this one.
    if isinstance(held, SkillFile) and held.kept_here:
        return f"the skill {target} is kept on this Mac, so only you may change it"
    # The new skill is one SKILL.md, so a skill with references would lose
    # them: a change to more than one file, which only you may make.
    if set(files) - {SKILL_FILE}:
        return f"the skill {target} has reference files, so only you may change it"
    # The new text has a header of its own, so the mark of a skill someone else
    # wrote would go, and with it the asking of each chat that uses it.
    if isinstance(held, SkillFile) and held.came_from is not None:
        return f"someone else wrote the skill {target}, so only you may change it"
    return None


def _parent_problem(parent: JsonObject, change: Change) -> str | None:
    # A change made from another text would undo whatever changed since.
    text = current_text(parent, change.surface, change.target)
    found = None if text is None else _sha256(text)
    if found == change.replaces_sha256:
        return None
    if text is None:
        return f"the config has no {_file_of(change)} for the change to replace"
    if change.replaces_sha256 is None:
        return f"the config has {_file_of(change)} already, not a new file"
    return f"the change replaces another text of {_file_of(change)} than the config's"


def _same_problem(parent: JsonObject, change: Change) -> str | None:
    # The child would be the parent, under the same id.
    if current_text(parent, change.surface, change.target) == change.new_text:
        return f"the new text of {_file_of(change)} is the text it has"
    return None


def _size_problem(parent: JsonObject, change: Change) -> str | None:
    if change.surface == "skill" and len(change.new_text) > MOST_SKILL_CHARS:
        return (
            f"the skill is {len(change.new_text)} characters, over the most of"
            f" {MOST_SKILL_CHARS}"
        )
    old = current_text(parent, change.surface, change.target) or ""
    lines = _changed_lines(old, change.new_text)
    if lines > MOST_CHANGED_LINES:
        return (
            f"the change adds or takes out {lines} lines, over the most of"
            f" {MOST_CHANGED_LINES}"
        )
    return None


def _changed_lines(old: str, new: str) -> int:
    # Split at each newline only, so a line here is a line as a person
    # reads the file, and a changed line end or last newline counts too.
    diff = list(
        difflib.unified_diff(old.split("\n"), new.split("\n"), n=0, lineterm="")
    )
    # The first two lines name the two sides, and each part starts with
    # "@@". A skill's own header line `---` shows as `----` when it changes,
    # so a line is never told apart by how it starts but by where it is.
    return sum(1 for line in diff[2:] if line[:1] in ("+", "-"))


def _with_change(parent: JsonObject, change: Change) -> JsonObject:
    child = cast(dict[str, Any], copy.deepcopy(parent))
    if change.surface == "skill":
        child["skills"][change.target] = {"files": {SKILL_FILE: change.new_text}}
    else:
        child["tool_descriptions"][change.target] = change.new_text
    return cast(JsonObject, child)


def _file_of(change: Change) -> str:
    if change.surface == "skill":
        return f"skills/{change.target}/{SKILL_FILE}"
    return f"tools/{change.target}.md"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _refused(problem: str) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"The change is refused: {problem}.",
        source=SOURCE,
    )
