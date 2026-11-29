"""`loop try --draft`: your draft as a candidate of one change, then the gate."""

import hashlib
from collections.abc import Mapping

from lamplighter.app.active_config import NO_CONFIG
from lamplighter.app.config_files import changed_files, config_files
from lamplighter.app.config_record import draft_record
from lamplighter.app.loop_parts import LoopParts
from lamplighter.app.loop_try import SHOWN, try_candidate
from lamplighter.app.own_files import INSTRUCTIONS, SKILL_FILE, SKILLS, TOOLS
from lamplighter.ports import (
    CandidateBody,
    CandidateRow,
    Failure,
    Proposer,
    Surface,
    config_record_id,
    refused_rollout_row,
    rollout_state,
    utc_text,
)

# The folder `config_files` gives each behaviour table under.
_SETTINGS = "settings"
# A change you make by hand calls no model.
_BY_HAND = Proposer(
    kind="you", model=None, input_tokens=0, output_tokens=0, micro_dollars=0
)


async def try_draft(parts: LoopParts, failure_type: str, reason: str) -> int:
    """Store your draft as a candidate of the config in use, and try it.

    The draft must differ from the config in use in exactly one surface
    and target: one skill, one tool's description, your instructions, or
    one table of the settings. Its `candidate` row says you made it, with
    `failure_type` and `reason`. A draft that is a candidate already is
    tried as it is, and nothing is written for it. Nothing is stored when
    the row would be refused.
    """
    draft = draft_record(parts.settings_file, parts.errors)
    if isinstance(draft, str):
        return parts.refuse(f"Your draft does not load: {draft}")
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    active_id = rollout_state(rows).active
    if active_id is None:
        return parts.refuse(NO_CONFIG)
    draft_id = config_record_id(draft)
    if any(isinstance(r, CandidateRow) and r.body.candidate == draft_id for r in rows):
        return await try_candidate(parts, draft_id)
    active = await parts.configs.get(active_id)
    if isinstance(active, Failure):
        return parts.refuse(active.message)
    old, new = config_files(active), config_files(draft)
    changes = changed_surfaces(old, new)
    if len(changes) != 1:
        return parts.refuse(
            f"Your draft changes {len(changes)} things. Use lamplighter config"
            " use, or change one thing."
        )
    surface, target = changes.pop()
    replaced = old.get(main_file(surface, target))
    row = CandidateRow(
        kind="candidate",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="command",
        code_revision=parts.revision,
        body=CandidateBody(
            candidate=draft_id,
            parent=active_id,
            surface=surface,
            target=target,
            replaces_sha256=None if replaced is None else _sha256(replaced),
            failure_type=failure_type,
            cases=(),
            proposer=_BY_HAND,
            reason=reason,
            from_outside=False,
            unmeasured=False,
            check_note=None,
        ),
    )
    refused = refused_rollout_row(rows, row)
    if refused is not None:
        return parts.refuse(refused.message)
    stored = await parts.configs.put(draft)
    if isinstance(stored, Failure):
        return parts.refuse(stored.message)
    failed = await parts.rollout.append(row)
    if failed is not None:
        return parts.refuse(failed.message)
    print(
        f"Your draft is candidate {draft_id[:SHOWN]}, a change to the"
        f" {surface} {target}.",
        file=parts.out,
    )
    return await try_candidate(parts, draft_id)


def changed_surfaces(
    old: Mapping[str, str], new: Mapping[str, str]
) -> set[tuple[Surface, str]]:
    """Give each surface and target whose files differ between two configs' files.

    The files are as `config_files` names them. Every file of one skill
    is that skill's.
    """
    return {_surface_of(name) for name in changed_files(old, new)}


def main_file(surface: Surface, target: str) -> str:
    """Give the file whose old text a change of this surface and target replaces.

    A skill's is its `SKILL.md`, even when only a reference file of it
    changed, since the skill is read from there.
    """
    match surface:
        case "skill":
            return f"{SKILLS}/{target}/{SKILL_FILE}"
        case "tool_description":
            return f"{TOOLS}/{target}.md"
        case "instructions":
            return INSTRUCTIONS
        case "settings":
            return f"{_SETTINGS}/{target}.json"


def _surface_of(name: str) -> tuple[Surface, str]:
    if name == INSTRUCTIONS:
        return "instructions", INSTRUCTIONS
    folder, _, rest = name.partition("/")
    if folder == SKILLS:
        return "skill", rest.split("/", 1)[0]
    if folder == TOOLS:
        return "tool_description", rest.removesuffix(".md")
    return "settings", rest.removesuffix(".json")


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
