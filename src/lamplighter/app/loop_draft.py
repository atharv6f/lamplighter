"""`loop try --draft`: your draft as a candidate of one change, then the gate."""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.app.active_config import NO_CONFIG
from lamplighter.app.config_files import changed_files, config_files
from lamplighter.app.config_record import read_draft
from lamplighter.app.loop_parts import LoopParts
from lamplighter.app.loop_try import SHOWN, try_candidate
from lamplighter.app.own_files import INSTRUCTIONS, SKILL_FILE, SKILLS, TOOLS
from lamplighter.ports import (
    CandidateBody,
    CandidateRow,
    Failure,
    JsonObject,
    Proposer,
    RolloutRow,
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


@dataclass(frozen=True, slots=True)
class _Drafted:
    # Your draft, with the one surface and target in which it differs
    # from the config in use, and the rows that were read.
    rows: Sequence[RolloutRow]
    record: JsonObject
    config_id: str
    active: str
    surface: Surface
    target: str
    replaces_sha256: str | None


async def try_draft(parts: LoopParts, failure_type: str, reason: str) -> int:
    """Store your draft as a candidate of the config in use, and try it.

    The draft must differ from the config in use in exactly one surface
    and target: one skill, one tool's description, your instructions, or
    one table of the settings. It must hold all your own folder does: a
    file the reading left out would read as a change. Its `candidate` row
    says you made it, with `failure_type` and `reason`. A draft that is a
    candidate of the config in use already is tried as it is. Nothing is
    stored when the row would be refused, or a candidate is in rollout;
    a candidate stored and then refused by a limit of `loop try` stays,
    to be tried later by its id.
    """
    if not reason.strip():
        return parts.refuse("Say why with --reason.")
    drafted = await _one_change(parts)
    if isinstance(drafted, str):
        return parts.refuse(drafted)
    shown = drafted.config_id[:SHOWN]
    earlier = next(
        (
            r
            for r in drafted.rows
            if isinstance(r, CandidateRow) and r.body.candidate == drafted.config_id
        ),
        None,
    )
    if earlier is not None and earlier.body.parent != drafted.active:
        return parts.refuse(
            f"Your draft was candidate {shown} of another config, and a config"
            " is a candidate once. Change it, or use lamplighter config use."
        )
    if earlier is not None:
        print(
            f"Your draft is candidate {shown}: its type and reason stand.",
            file=parts.out,
        )
        return await try_candidate(parts, drafted.config_id)
    rollout = rollout_state(drafted.rows).rollout
    if rollout is not None:
        return parts.refuse(
            f"Candidate {rollout.candidate[:SHOWN]} is in rollout. Withdraw it first."
        )
    return await _stored_and_tried(parts, drafted, failure_type, reason)


async def _one_change(parts: LoopParts) -> _Drafted | str:
    draft = read_draft(parts.settings_file)
    if isinstance(draft, str):
        return f"Your draft does not load: {draft}"
    if draft.left_out:
        lines = "\n".join(draft.left_out)
        return f"Your draft leaves out what your folder holds. Fix it first:\n{lines}"
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return rows.message
    active_id = rollout_state(rows).active
    if active_id is None:
        return NO_CONFIG
    active = await parts.configs.get(active_id)
    if isinstance(active, Failure):
        return active.message
    old = config_files(active)
    changes = changed_surfaces(old, config_files(draft.record))
    if len(changes) != 1:
        return (
            f"Your draft changes {len(changes)} things. Use lamplighter config"
            " use, or change one thing."
        )
    surface, target = changes.pop()
    return _Drafted(
        rows=rows,
        record=draft.record,
        config_id=config_record_id(draft.record),
        active=active_id,
        surface=surface,
        target=target,
        replaces_sha256=replaced_sha256(old, surface, target),
    )


async def _stored_and_tried(
    parts: LoopParts, drafted: _Drafted, failure_type: str, reason: str
) -> int:
    row = CandidateRow(
        kind="candidate",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="command",
        code_revision=parts.revision,
        body=CandidateBody(
            candidate=drafted.config_id,
            parent=drafted.active,
            surface=drafted.surface,
            target=drafted.target,
            replaces_sha256=drafted.replaces_sha256,
            failure_type=failure_type,
            cases=(),
            proposer=_BY_HAND,
            reason=reason,
            from_outside=False,
            unmeasured=False,
            check_note=None,
        ),
    )
    refused = refused_rollout_row(drafted.rows, row)
    if refused is not None:
        return parts.refuse(refused.message)
    stored = await parts.configs.put(drafted.record)
    if isinstance(stored, Failure):
        return parts.refuse(stored.message)
    failed = await parts.rollout.append(row)
    if failed is not None:
        return parts.refuse(failed.message)
    print(
        f"Your draft is candidate {drafted.config_id[:SHOWN]}, a change to the"
        f" {drafted.surface} {drafted.target}.",
        file=parts.out,
    )
    return await try_candidate(parts, drafted.config_id)


def replaced_sha256(
    old: Mapping[str, str], surface: Surface, target: str
) -> str | None:
    """Give the SHA-256 of the old config's text that a change replaces, or None.

    `old` is the config's files as `config_files` names them. None means
    the file is new.
    """
    text = old.get(main_file(surface, target))
    return None if text is None else hashlib.sha256(text.encode("utf-8")).hexdigest()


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
