"""The capability `skill_adding`: a skill someone else wrote, looked at and then added.

A look reads the skill from a link or a file, takes it apart, and says what
is in it. Nothing in it is run and nothing is saved. What was read is held
in memory under the mark of its exact text, and only a mark adds one, so
what is added is what you were shown and never what the link gives later.
After a restart nothing is held, and you look again.

Expected failures, and what each becomes:
- a link or a file that gives no skill to add, one whose name you have
  already, and one that does not fit beside your others: `no_skill_there`,
  with why;
- a skill that asks for what no skill may: the look's own `refused`;
- a mark that is not held: `no_such`;
- a name or a draft that changed since the look: `changed_since_shown`.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from lamplighter.adapters.skill_folder import TOO_LARGE as SKILL_TOO_LARGE
from lamplighter.adapters.skill_folder import skill_in_file
from lamplighter.app.config_record import refused_config
from lamplighter.app.draft_in_use import VersionStores, version_now
from lamplighter.app.folder_writes import write_own_file
from lamplighter.app.link.act_runner import ActRow, Plan
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.deleted_skill import refused_as_deleted
from lamplighter.app.link.draft_act import DraftChange, draft_plan
from lamplighter.app.link.pieces import Pieces
from lamplighter.app.link.skills import loaded_draft, name_taken, skill_in_use
from lamplighter.app.outside_skill import OutsideSkill, UnsafePart, outside_skill
from lamplighter.app.own_files import SKILL_FILE, SKILLS
from lamplighter.app.skill_draft import skill_files, with_skill_files
from lamplighter.app.skill_history import SkillText, skill_rev
from lamplighter.core.link import marked
from lamplighter.ports import (
    Failure,
    SkillFolder,
    SkillSource,
    canonical_json,
    to_plain,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import FRAME_BYTES, Refusal, refusal

# A zip of a skill holds pictures and programs too, which are left out.
MOST_FILE_BYTES = 5_242_880
TOO_LARGE = "That file is too large to be a skill."
EMPTY = "That file is empty."
HAVE_IT = "You already have a skill named {name}."
LOOK_AGAIN = "That skill isn't held any more. Look at it again."
# The skills held after a look, the newest. You add one within minutes.
_MOST_HELD = 8
# Each line break and tab of a text is named beside it in an answer, so a short
# text of nothing else could make an answer over the frame. A skill that fits
# here also fits when the page of the added skill reads it.
_MOST_ANSWER_CHARS = FRAME_BYTES // 2


@dataclass(frozen=True, slots=True)
class LinkReader:
    """What reads a link, as `app/main.py` built it."""

    source: SkillSource


class FoundSkills:
    """The skills looked at lately, by the mark of each, and the files on their way."""

    def __init__(self, source: SkillSource) -> None:
        """Hold nothing yet. `source` reads a link."""
        self.source = source
        self.pieces = Pieces(2 * MOST_FILE_BYTES)
        # Oldest first.
        self._held: dict[str, OutsideSkill] = {}

    def hold(self, skill: OutsideSkill) -> None:
        """Hold the skill by its mark, and let the oldest go past the most."""
        mark = skill.mark()
        self._held.pop(mark, None)
        self._held[mark] = skill
        for old in list(self._held)[:-_MOST_HELD]:
            del self._held[old]

    def held(self, mark: str) -> OutsideSkill | None:
        """Give the skill with that mark, or None when it is not held."""
        return self._held.get(mark)


async def look_link(
    context: LinkContext, params: records.SkillLookLinkParams
) -> records.SkillLookLinkReturns | Refusal | Failure:
    """Read the skill at the link, and say what is in it."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = context.own.get(FoundSkills)
    looked = await _looked(context, await parts.source.read(params.link))
    if isinstance(looked, Refusal | Failure):
        return looked
    if isinstance(looked, records.RefusedSkill):
        return records.SkillLookLinkReturns(refused=looked, at_pos=at_pos)
    return records.SkillLookLinkReturns(skill=looked, at_pos=at_pos)


async def look_file(
    context: LinkContext, params: records.SkillLookFileParams
) -> records.SkillLookFileReturns | Refusal | Failure:
    """Take one piece of a file, and with the last say what skill is in it.

    A piece out of order is `bad_request`, and the client starts it over.
    """
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    if params.size == 0:
        return refusal("no_skill_there", EMPTY)
    if params.size > MOST_FILE_BYTES:
        return refusal("no_skill_there", TOO_LARGE)
    parts = context.own.get(FoundSkills)
    held = parts.pieces.add(params.upload, params.size, params.offset, params.base64)
    if isinstance(held, Refusal):
        return held
    received = len(held)
    if received < params.size:
        return records.SkillLookFileReturns(received=received, at_pos=at_pos)
    folder = await asyncio.to_thread(skill_in_file, params.name, bytes(held))
    looked = await _looked(context, folder)
    if isinstance(looked, Refusal | Failure):
        return looked
    if isinstance(looked, records.RefusedSkill):
        return records.SkillLookFileReturns(
            received=received, refused=looked, at_pos=at_pos
        )
    return records.SkillLookFileReturns(received=received, skill=looked, at_pos=at_pos)


async def skill_add(
    context: LinkContext, params: records.SkillAddParams, client: str
) -> Plan | Refusal | Failure:
    """Plan writing the files that were shown to your folder, then the draft in use."""
    del client
    skill = context.own.get(FoundSkills).held(params.found)
    if skill is None:
        return refusal("no_such", LOOK_AGAIN)
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    draft = loaded_draft(now)
    if isinstance(draft, Refusal):
        return draft
    files = dict(skill.files)
    copy = skill_files(draft.record, skill.name)
    # A copy in your draft that is a part of these very files was written by
    # this act before a kill, so the repeat goes on with it.
    begun = SKILL_FILE in copy and copy.items() <= files.items()
    if not begun:
        taken = name_taken(now, draft, skill.name)
        if taken is not None:
            return taken
    deleted = await refused_as_deleted(context, now, skill.name)
    if deleted is not None:
        return deleted
    after = with_skill_files(draft.record, skill.name, files)
    refused = refused_config(after)
    if refused is not None:
        return refusal("bad_skill", refused.message)
    text = files[SKILL_FILE]
    since = utc_text(stores.clock.now())
    added = SkillText(skill_rev(text), text, since, "you", False, False)
    change = DraftChange(
        after=after,
        write=_write_files(stores, skill.name, copy, files),
        result=records.SkillAddReturns(skill=skill_in_use(skill.name, added), at_pos=0),
        lines=(
            marked(f"The skill {skill.name}, which someone else wrote.", "harness"),
        ),
    )
    return draft_plan(context, now, draft, None, change)


async def _looked(
    context: LinkContext, found: SkillFolder | Failure
) -> records.FoundSkill | records.RefusedSkill | Refusal | Failure:
    if isinstance(found, Failure):
        return refusal("no_skill_there", found.message)
    skill = await asyncio.to_thread(outside_skill, found)
    if isinstance(skill, str):
        return refusal("no_skill_there", skill)
    if isinstance(skill, UnsafePart):
        return records.RefusedSkill(
            why=skill.why, file=_outside(skill.file), line=_outside(skill.line)
        )
    cannot = await _cannot_add(context, skill)
    if cannot is not None:
        return cannot
    record = _record(skill)
    if len(canonical_json(to_plain(record))) > _MOST_ANSWER_CHARS:
        return refusal("no_skill_there", SKILL_TOO_LARGE)
    context.own.get(FoundSkills).hold(skill)
    return record


async def _cannot_add(
    context: LinkContext, skill: OutsideSkill
) -> Refusal | Failure | None:
    # What would refuse the add is said at the look, before you read it all.
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    draft = loaded_draft(now)
    if isinstance(draft, Refusal):
        return draft
    if name_taken(now, draft, skill.name) is not None:
        return refusal("no_skill_there", HAVE_IT.format(name=skill.name))
    deleted = await refused_as_deleted(context, now, skill.name)
    if isinstance(deleted, Failure):
        return deleted
    if deleted is not None:
        return refusal("no_skill_there", deleted.message.text)
    files = dict(skill.files)
    refused = refused_config(with_skill_files(draft.record, skill.name, files))
    return None if refused is None else refusal("no_skill_there", refused.message)


def _record(skill: OutsideSkill) -> records.FoundSkill:
    by = skill.written_by
    return records.FoundSkill(
        found=skill.mark(),
        name=skill.name,
        description=_outside(skill.description),
        came_from=_outside(skill.came_from),
        written_by=None if by is None else _outside(by),
        text=_outside(skill.text),
        files=tuple(
            records.SkillFile(name=name, text=_outside(text))
            for name, text in skill.references()
        ),
        websites=tuple(_outside(site) for site in skill.websites),
        installs=tuple(
            records.SkillInstall(file=_outside(each.file), line=_outside(each.line))
            for each in skill.installs
        ),
        left_out=tuple(_outside(path) for path in skill.left_out),
    )


def _write_files(
    stores: VersionStores, name: str, old: Mapping[str, str], new: Mapping[str, str]
) -> Callable[[], Awaitable[Refusal | Failure | None]]:
    async def write() -> Refusal | Failure | None:
        # SKILL.md goes first, so a kill part way leaves a skill that loads,
        # which the repeat finds and writes the rest of.
        for path in sorted(new, key=lambda path: path != SKILL_FILE):
            written = await asyncio.to_thread(
                write_own_file,
                stores.own_dir,
                f"{SKILLS}/{name}/{path}",
                old.get(path),
                new[path],
                stores.ids,
            )
            if isinstance(written, Failure):
                return written
        return None

    return write


def _outside(text: str) -> records.MarkedText:
    return marked(text, "outside")


READS: Mapping[str, ReadHandler] = {
    "skill.look_link": look_link,
    "skill.look_file": look_file,
}

ACTS: Mapping[str, ActRow] = {"skill.add": ActRow(handler=skill_add)}
