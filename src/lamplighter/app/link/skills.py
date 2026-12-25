"""The capability `skills`: your skills as records, each change in use at once.

A skill is a folder of your own folder, `skills/<name>/SKILL.md`, and it is
in use while the config in use holds it. Saving, going back and removing
each change your draft and put the whole draft in use, as every act on a
part of the version in use does (`draft_act.py`). A skill's earlier texts
are those the configs once in use held (`skill_history.py`), so removing a
skill or going back loses no text.

Expected failures, and what each becomes:
- a name, a one line or a text that breaks a rule for skills, or a text
  too long to load: `bad_skill`, with why;
- a skill that changed since you read it, a name taken already by a skill
  you did not open, a copy in your draft you have not seen, and a draft
  that does not load: `changed_since_shown`;
- a skill not in use, or an earlier text it never had: `no_such`.
Any other failure of a store is a fault.
"""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import replace
from typing import cast

from lamplighter.app.config_record import Draft, DraftReader, refused_config
from lamplighter.app.draft_in_use import VersionNow, VersionStores, version_now
from lamplighter.app.folder_writes import write_own_file
from lamplighter.app.link.act_runner import ActRow, Plan, Unchanged
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.draft_act import DraftChange, draft_plan
from lamplighter.app.own_files import SKILL_FILE, SKILLS, left_out_skill
from lamplighter.app.skill_header import (
    SkillFile,
    other_header_lines,
    read_skill_file,
    skill_file_text,
)
from lamplighter.app.skill_history import (
    SkillHistory,
    SkillText,
    read_skill_history,
    skill_rev,
    skill_texts,
)
from lamplighter.core.link import SkillUses, SkillUseTally, marked
from lamplighter.core.link.candidate_stage import candidate_stage
from lamplighter.ports import (
    CandidateBody,
    CandidateRow,
    ConfigStore,
    Failure,
    JsonObject,
    RolloutRow,
    RolloutState,
    canonical_json,
    owner_wire,
    rollout_state,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CandidateStage,
    CollectionName,
    MarkedText,
    Skill,
    SkillAuthor,
    SkillGetParams,
    SkillGetReturns,
    SkillGoBackParams,
    SkillGoBackReturns,
    SkillListParams,
    SkillListReturns,
    SkillRemoveParams,
    SkillRemoveReturns,
    SkillSaveParams,
    SkillSaveReturns,
    SkillState,
    SkillVersion,
    TextSource,
)

# The stages of a candidate in its rollout. A promoted one is listed from
# the config in use; a withdrawn or reverted one is listed no more.
_IN_ROLLOUT: frozenset[CandidateStage] = frozenset({"gate_passed", "shadow", "share"})
# The list's order: the ones that wait for you first.
_ORDER: Mapping[SkillState, int] = {
    "suggested": 0,
    "waiting": 1,
    "on_trial": 2,
    "in_use": 3,
    "left_out": 4,
}
_SOURCE: Mapping[SkillAuthor, TextSource] = {"you": "you", "lamplighter": "model"}


async def skill_list(
    context: LinkContext, params: SkillListParams
) -> SkillListReturns | Failure:
    """Give every skill: those that wait for you first, then in use, then left out."""
    del params
    # The place is read first: what is read after it is at least as new.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    skills = await _skills_now(context, version_stores(context), context.draft)
    if isinstance(skills, Failure):
        return skills
    return SkillListReturns(skills=skills, rev=skills_mark(skills), at_pos=at_pos)


async def skill_get(
    context: LinkContext, params: SkillGetParams
) -> SkillGetReturns | Refusal | Failure:
    """Give a skill's text as the config in use holds it, and its earlier texts."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    history = await read_skill_history(stores.configs, now.rows)
    if isinstance(history, Failure):
        return history
    held = history.get(params.name)
    if held is None or held.current is None:
        return refusal("no_such", f"No skill named {params.name} is in use.")
    uses = await _uses(context)
    if isinstance(uses, Failure):
        return uses
    current = held.current
    return SkillGetReturns(
        skill=_with_uses(_in_use(params.name, current), uses),
        text=_body(current),
        versions=tuple(
            SkillVersion(
                skill_rev=earlier.rev,
                saved_at=earlier.since,
                author=earlier.author,
                text=_body(earlier),
            )
            for earlier in held.earlier
        ),
        at_pos=at_pos,
    )


async def skill_save(
    context: LinkContext, params: SkillSaveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan writing the skill's SKILL.md in your folder, then the draft in use.

    A new name makes a new skill. An edit names the text you saw, and is
    refused when the skill in use, or your draft's copy of it, is another.
    """
    del client
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    draft = _loaded(now)
    if isinstance(draft, Refusal):
        return draft
    if "\n" in params.description or "\r" in params.description:
        return refusal("bad_skill", "The one line of a skill holds a line break.")
    in_use = _in_use_text(now, params.name)
    # An edit keeps the header's other keys, such as a license, which the
    # app does not show.
    other = (
        () if params.skill_rev is None or in_use is None else other_header_lines(in_use)
    )
    file = skill_file_text(params.name, params.description, params.text, other)
    # The checks of a stored config take in every rule of a skill's name,
    # header and length, so a name is never a path, and a saved skill is
    # never one the reading of your folder leaves out.
    after = _with_skill(draft.record, params.name, file)
    refused = refused_config(after)
    if refused is not None:
        return refusal("bad_skill", refused.message)
    old = _draft_text(draft, params.name)
    # A draft that holds this text already was written by this act before a
    # kill, or by your hand: either way it is the text you asked for.
    if old != file:
        stale = _stale_save(draft, params, in_use, old)
        if stale is not None:
            return stale
    saved = await _saved(stores, now, params.name, file)
    if isinstance(saved, Failure):
        return saved
    change = DraftChange(
        after=after,
        write=_write_skill(stores, params.name, old, file),
        result=SkillSaveReturns(skill=saved, at_pos=0),
        lines=(_line(f"Your skill {params.name} gets the text you wrote."),),
    )
    return draft_plan(context, now, draft, None, change)


async def skill_go_back(
    context: LinkContext, params: SkillGoBackParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan putting an earlier text of the skill back, then the draft in use.

    Only SKILL.md goes back: the skill's references stay as your draft
    holds them. A text in use already changes nothing.
    """
    del client
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    history = await read_skill_history(stores.configs, now.rows)
    if isinstance(history, Failure):
        return history
    held = history.get(params.name, SkillHistory(None, ()))
    current = held.current
    if current is not None and current.rev == params.to:
        return Unchanged(
            SkillGoBackReturns(skill=_in_use(params.name, current), at_pos=0)
        )
    target = next((each for each in held.earlier if each.rev == params.to), None)
    if target is None:
        return refusal(
            "no_such", f"The skill {params.name} never had a text with that mark."
        )
    draft = _loaded(now)
    if isinstance(draft, Refusal):
        return draft
    return _go_back_plan(context, now, draft, params.name, current, target)


async def skill_remove(
    context: LinkContext, params: SkillRemoveParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan removing the skill's files from your folder, then the draft in use.

    A skill out of use already changes nothing. Its texts stay with the
    configs that held them.
    """
    del client
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    if now.active is None or params.name not in skill_texts(now.active):
        return Unchanged(SkillRemoveReturns(at_pos=0))
    draft = _loaded(now)
    if isinstance(draft, Refusal):
        return draft
    files = _draft_files(draft, params.name)
    in_use = _files_of(_skills_of(now.active).get(params.name))
    if any(in_use.get(path) != text for path, text in files.items()):
        # A file of your draft's copy that is not the one in use is nowhere
        # else, so removing it would lose it. Files the copy lacks are the
        # ones a remove cut short by a kill took already.
        return _changed(
            f"Your draft's copy of the skill {params.name} differs from the one in"
            " use. Put your draft in use, or take the edit out, first."
        )
    after = _without_skill(draft.record, params.name)
    change = DraftChange(
        after=after,
        write=_remove_skill(stores, params.name, files),
        result=SkillRemoveReturns(at_pos=0),
        lines=(_line(f"Your skill {params.name} is removed from use."),),
    )
    return draft_plan(context, now, draft, None, change)


def skills_mark(skills: tuple[Skill, ...]) -> str:
    """Give the mark of the skills page: it changes whenever any record on it does."""
    wire = [owner_wire.to_wire(skill) for skill in skills]
    return hashlib.sha256(canonical_json(wire).encode("utf-8")).hexdigest()


async def _skills_now(
    context: LinkContext, stores: VersionStores, read: DraftReader
) -> tuple[Skill, ...] | Failure:
    now = await version_now(stores, read)
    if isinstance(now, Failure):
        return now
    history = await read_skill_history(stores.configs, now.rows)
    if isinstance(history, Failure):
        return history
    offered = await _offered(stores.configs, now.rows)
    if isinstance(offered, Failure):
        return offered
    uses = await _uses(context)
    if isinstance(uses, Failure):
        return uses
    in_use = [
        _with_uses(_in_use(name, held.current), uses)
        for name, held in history.items()
        if held.current is not None
    ]
    every = [*offered, *in_use, *_left_out(now.draft)]
    return tuple(sorted(every, key=lambda skill: (_ORDER[skill.state], skill.name)))


async def _uses(context: LinkContext) -> SkillUseTally | Failure | None:
    # None on a link built with no part that counts them, as a test's is.
    kept = context.own.find(SkillUses)
    return None if kept is None else await kept.caught_up()


def _with_uses(skill: Skill, tally: SkillUseTally | None) -> Skill:
    if tally is None:
        return skill
    uses = tally.uses_of(skill.name)
    return replace(
        skill,
        loaded=len(uses),
        asked=sum(use.asked for use in uses),
        last_used=uses[0] if uses else None,
    )


async def _offered(
    configs: ConfigStore, rows: Sequence[RolloutRow]
) -> list[Skill] | Failure:
    # Each skill a candidate offers that has not gone in use or ended.
    in_rollout = rollout_state(rows)
    found: list[Skill] = []
    for row in rows:
        if not isinstance(row, CandidateRow) or row.body.surface != "skill":
            continue
        state = _offered_state(rows, in_rollout, row.body)
        if state is None:
            continue
        record = await configs.get(row.body.candidate)
        if isinstance(record, Failure):
            return record
        text = skill_texts(record)[row.body.target]
        found.append(_offered_skill(row.body, state, text))
    return found


def _offered_state(
    rows: Sequence[RolloutRow], state: RolloutState, body: CandidateBody
) -> SkillState | None:
    # A suggestion made from another config than the one in use can be
    # neither tried nor put in use, so it is offered no more. One in its
    # rollout is on trial, and waits for you once its share report is in
    # and within limits.
    stage = candidate_stage(rows, body.candidate)
    if stage is None:
        return None
    if stage.stage == "suggested":
        return "suggested" if body.parent == state.active else None
    if stage.stage not in _IN_ROLLOUT:
        return None
    rollout = state.rollout
    if (
        rollout is not None
        and rollout.candidate == body.candidate
        and rollout.share_report is not None
        and rollout.share_report.body.why is None
    ):
        return "waiting"
    return "on_trial"


def _offered_skill(body: CandidateBody, state: SkillState, text: str) -> Skill:
    author: SkillAuthor = "you" if body.proposer.kind == "you" else "lamplighter"
    return Skill(
        name=body.target,
        description=marked(_header(text).description, _SOURCE[author]),
        author=author,
        state=state,
        not_measured=body.unmeasured,
        read_outside=body.from_outside,
        candidate=body.candidate,
        skill_rev=skill_rev(text),
    )


def _in_use(name: str, held: SkillText) -> Skill:
    header = _header(held.text)
    return Skill(
        name=name,
        description=marked(header.description, _SOURCE[held.author]),
        author=held.author,
        state="in_use",
        not_measured=held.unmeasured,
        read_outside=held.from_outside or header.outside,
        in_use_since=held.since,
        skill_rev=held.rev,
    )


async def _saved(
    stores: VersionStores, now: VersionNow, name: str, file: str
) -> Skill | Failure:
    # The skill as the save leaves it. A text in use already, as after a
    # kill past the override, is as its history says; a new one is yours
    # from now.
    history = await read_skill_history(stores.configs, now.rows)
    if isinstance(history, Failure):
        return history
    held = history.get(name)
    if held is not None and held.current is not None and held.current.text == file:
        return _in_use(name, held.current)
    since = utc_text(stores.clock.now())
    return _in_use(name, SkillText(skill_rev(file), file, since, "you", False, False))


def _in_use_text(now: VersionNow, name: str) -> str | None:
    return None if now.active is None else skill_texts(now.active).get(name)


def _left_out(draft: Draft | str) -> list[Skill]:
    # The skills of your draft that break a rule, each with why. A draft
    # that does not load lists none: why it does not is on the configs page.
    if isinstance(draft, str):
        return []
    found: list[Skill] = []
    for line in draft.left_out:
        read = left_out_skill(line)
        if read is None:
            continue
        folder, reason = read
        found.append(
            Skill(
                name=folder,
                description=marked("", "you"),
                author="you",
                state="left_out",
                not_measured=False,
                read_outside=False,
                problem=marked(reason, "harness"),
                skill_rev=skill_rev(line),
            )
        )
    return found


def _go_back_plan(
    context: LinkContext,
    now: VersionNow,
    draft: Draft,
    name: str,
    current: SkillText | None,
    target: SkillText,
) -> Plan | Refusal:
    stores = version_stores(context)
    old = _draft_text(draft, name)
    if old != target.text:
        unseen = _unseen_copy(draft, name, current and current.text, old)
        if unseen is not None:
            return unseen
    after = _with_skill(draft.record, name, target.text)
    refused = refused_config(after)
    if refused is not None:
        return _changed(
            f"Your draft with the earlier text of {name} is refused: {refused.message}"
        )
    back = SkillText(
        target.rev,
        target.text,
        utc_text(stores.clock.now()),
        target.author,
        target.unmeasured,
        target.from_outside,
    )
    change = DraftChange(
        after=after,
        write=_write_skill(stores, name, old, target.text),
        result=SkillGoBackReturns(skill=_in_use(name, back), at_pos=0),
        lines=(_line(f"Your skill {name} goes back to its text of {target.since}."),),
    )
    return draft_plan(context, now, draft, None, change)


def _stale_save(
    draft: Draft, params: SkillSaveParams, in_use: str | None, old: str | None
) -> Refusal | None:
    # Why the save is not of the skill you saw, or None when it is.
    if params.skill_rev is None:
        if in_use is None and old is None:
            # Only a copy your draft leaves out can stand in the way.
            return _unseen_copy(draft, params.name, None, None)
        return _changed(
            f"A skill named {params.name} is there already. Open it to edit it."
        )
    if in_use is None or skill_rev(in_use) != params.skill_rev:
        return _changed(f"The skill {params.name} changed since you looked.")
    return _unseen_copy(draft, params.name, in_use, old)


def _unseen_copy(
    draft: Draft, name: str, in_use: str | None, old: str | None
) -> Refusal | None:
    # Your draft's copy of the skill is written over only where it is the
    # text in use, or there is none: a copy edited by hand and never in use
    # is nowhere else, so writing over it would lose it.
    if _is_left_out(draft, name):
        return _changed(
            f"Your draft's copy of the skill {name} is left out. Mend it or take it"
            " out of your folder first."
        )
    if old is None or old == in_use:
        return None
    return _changed(
        f"Your draft's copy of the skill {name} differs from the one in use. Put"
        " your draft in use, or take the edit out, first."
    )


def _loaded(now: VersionNow) -> Draft | Refusal:
    if isinstance(now.draft, str):
        return _changed(f"Your draft does not load, so nothing changed: {now.draft}")
    return now.draft


def _write_skill(
    stores: VersionStores, name: str, old: str | None, new: str
) -> Callable[[], Awaitable[Refusal | Failure | None]]:
    async def write() -> Refusal | Failure | None:
        written = await asyncio.to_thread(
            write_own_file,
            stores.own_dir,
            f"{SKILLS}/{name}/{SKILL_FILE}",
            old,
            new,
            stores.ids,
        )
        # A file left as it was, because it changed since it was read, is
        # found when the draft is read again before it goes in use.
        return written if isinstance(written, Failure) else None

    return write


def _remove_skill(
    stores: VersionStores, name: str, files: Mapping[str, str]
) -> Callable[[], Awaitable[Refusal | Failure | None]]:
    async def write() -> Refusal | Failure | None:
        # SKILL.md goes last, so a kill part way leaves a skill that still
        # loads, which the repeat finds and removes the rest of.
        for path in sorted(files, key=lambda path: path == SKILL_FILE):
            written = await asyncio.to_thread(
                write_own_file,
                stores.own_dir,
                f"{SKILLS}/{name}/{path}",
                files[path],
                None,
                stores.ids,
            )
            if isinstance(written, Failure):
                return written
        return None

    return write


def _with_skill(record: JsonObject, name: str, file: str) -> JsonObject:
    # The skill's SKILL.md changed, and its other files as your draft holds them.
    skills = dict(_skills_of(record))
    files = {**_files_of(skills.get(name)), SKILL_FILE: file}
    skills[name] = {"files": files}
    return {**record, "skills": skills}


def _without_skill(record: JsonObject, name: str) -> JsonObject:
    skills = {key: value for key, value in _skills_of(record).items() if key != name}
    return {**record, "skills": skills}


def _draft_files(draft: Draft, name: str) -> dict[str, str]:
    return _files_of(_skills_of(draft.record).get(name))


def _draft_text(draft: Draft, name: str) -> str | None:
    return _draft_files(draft, name).get(SKILL_FILE)


def _skills_of(record: JsonObject) -> Mapping[str, JsonObject]:
    return cast(Mapping[str, JsonObject], record["skills"])


def _files_of(skill: JsonObject | None) -> dict[str, str]:
    if skill is None:
        return {}
    return dict(cast(Mapping[str, str], skill["files"]))


def _is_left_out(draft: Draft, name: str) -> bool:
    return any(
        (read := left_out_skill(line)) is not None and read[0] == name
        for line in draft.left_out
    )


def _header(text: str) -> SkillFile:
    read = read_skill_file(text)
    if isinstance(read, str):
        # A stored config's skill passed the same reading when it was
        # stored, so a header it cannot read is a bug.
        raise ValueError(f"a stored skill's header does not read: {read}")
    return read


def _body(held: SkillText) -> MarkedText:
    return marked(_header(held.text).body, _SOURCE[held.author])


def _line(text: str) -> MarkedText:
    return marked(text, "harness")


def _changed(why: str) -> Refusal:
    return refusal("changed_since_shown", f"{why} Look again.")


async def _skills_rev(context: LinkContext) -> str | Failure:
    stores = context.own.find(VersionStores)
    if stores is None:
        return skills_mark(())
    skills = await _skills_now(context, stores, context.draft)
    if isinstance(skills, Failure):
        return skills
    return skills_mark(skills)


READS: Mapping[str, ReadHandler] = {
    "skill.list": skill_list,
    "skill.get": skill_get,
}

ACTS: Mapping[str, ActRow] = {
    "skill.save": ActRow(handler=skill_save),
    "skill.go_back": ActRow(handler=skill_go_back),
    "skill.remove": ActRow(handler=skill_remove),
}

MARKS: Mapping[CollectionName, MarkOf] = {"skills": _skills_rev}
