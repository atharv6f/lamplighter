"""The capability `skills`: your skills as records, each change in use at once.

A skill is a folder of your own folder, `skills/<name>/SKILL.md`, and it is
in use while the config in use holds it. Saving, going back and removing
each change your draft and put the whole draft in use, as every act on a
part of the version in use does (`draft_act.py`). A skill's earlier texts
are those the configs once in use held (`skill_history.py`), so removing a
skill or going back loses no text. A skill you turn off keeps its text with
a mark in its header, so the switch goes with the version in use too. One you
remove is kept for 30 days, and only bringing it back puts it in use again.

Expected failures, and what each becomes:
- a name, a one line or a text that breaks a rule for skills, or a text
  too long to load: `bad_skill`, with why;
- a skill that changed since you read it, a name taken already by a skill
  you did not open, a copy in your draft you have not seen, and a draft
  that does not load: `changed_since_shown`;
- a skill that is not there, or an earlier text it never had: `no_such`.
Any other failure of a store is a fault.
"""

import hashlib
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.app.config_record import Draft, DraftReader, refused_config
from lamplighter.app.draft_in_use import VersionNow, VersionStores, version_now
from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.deleted_skill import (
    refused_as_deleted,
    skill_not_kept,
    skill_set_aside,
)
from lamplighter.app.link.draft_act import DraftChange, draft_plan
from lamplighter.app.outside_skill import websites_in
from lamplighter.app.own_files import (
    REFERENCES,
    SHARED_FILE,
    SKILL_FILE,
    left_out_skill,
)
from lamplighter.app.skill_draft import (
    remove_skill_files,
    skill_files,
    with_skill_text,
    without_skill,
    write_skill_text,
)
from lamplighter.app.skill_header import (
    SkillFile,
    let_out,
    other_header_lines,
    read_skill_file,
    skill_file_text,
    turned_off,
    turned_on,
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
    SkillFromChat,
    SkillGetParams,
    SkillGetReturns,
    SkillGoBackParams,
    SkillGoBackReturns,
    SkillLetOutParams,
    SkillLetOutReturns,
    SkillListParams,
    SkillListReturns,
    SkillRemoveParams,
    SkillRemoveReturns,
    SkillSaveParams,
    SkillSaveReturns,
    SkillState,
    SkillSwitchParams,
    SkillSwitchReturns,
    SkillVersion,
    TextSource,
)
from lamplighter.ports.owner_records import SkillFile as RecordFile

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
_SOURCE: Mapping[SkillAuthor, TextSource] = {
    "you": "you",
    "lamplighter": "model",
    "someone_else": "outside",
}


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
    assert now.active is not None  # It holds the skill's current text.
    files = _other_files(skill_files(now.active, params.name), _author(current))
    return SkillGetReturns(
        skill=_with_uses(skill_in_use(params.name, current), uses),
        text=_body(current),
        files=files,
        websites=_websites(current, files),
        from_chat=_from_chat(current),
        versions=tuple(
            SkillVersion(
                skill_rev=earlier.rev,
                saved_at=earlier.since,
                author=_author(earlier),
                from_chat=_from_chat(earlier),
                text=_body(earlier),
            )
            for earlier in _earlier(held)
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
    draft = loaded_draft(now)
    if isinstance(draft, Refusal):
        return draft
    if "\n" in params.description or "\r" in params.description:
        return refusal("bad_skill", "The one line of a skill holds a line break.")
    in_use = _in_use_text(now, params.name)
    deleted = await refused_as_deleted(context, now, params.name)
    if deleted is not None:
        return deleted
    # An edit keeps the header's other keys, such as a license, which the
    # app does not show.
    other = (
        () if params.skill_rev is None or in_use is None else other_header_lines(in_use)
    )
    file = skill_file_text(params.name, params.description, params.text, other)
    # The checks of a stored config take in every rule of a skill's name,
    # header and length, so a name is never a path, and a saved skill is
    # never one the reading of your folder leaves out.
    after = with_skill_text(draft.record, params.name, file)
    refused = refused_config(after)
    if refused is not None:
        return refusal("bad_skill", refused.message)
    old = _draft_text(draft, params.name)
    # A draft that holds this text already was written by this act before a
    # kill, or by your hand: either way it is the text you asked for.
    if old != file:
        stale = _stale_save(now, draft, params)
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
            SkillGoBackReturns(skill=skill_in_use(params.name, current), at_pos=0)
        )
    deleted = await refused_as_deleted(context, now, params.name)
    if deleted is not None:
        return deleted
    target = next((each for each in _earlier(held) if each.rev == params.to), None)
    if target is None:
        return refusal(
            "no_such", f"The skill {params.name} never had a text with that mark."
        )
    draft = loaded_draft(now)
    if isinstance(draft, Refusal):
        return draft
    return _go_back_plan(context, now, draft, params.name, current, target)


async def skill_switch(
    context: LinkContext, params: SkillSwitchParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan marking the skill as turned off, or taking the mark out.

    A skill that stands as asked already changes nothing.
    """
    del client
    found = await _skill_as_held(context, params.name)
    if not isinstance(found, _AsHeld):
        return found
    held = found.held
    if held.on == params.on:
        skill = skill_in_use(params.name, held)
        return Unchanged(SkillSwitchReturns(skill=skill, at_pos=0))
    skill = skill_in_use(params.name, replace(held, on=params.on))
    return _marked_plan(
        context,
        found,
        held.text if params.on else turned_off(held.text),
        SkillSwitchReturns(skill=skill, at_pos=0),
        f"Your skill {params.name} is turned {'on' if params.on else 'off'}.",
    )


async def skill_let_out(
    context: LinkContext, params: SkillLetOutParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan taking out the mark of a skill that only a model on this Mac may read.

    A skill that every model may read already changes nothing.
    """
    del client
    found = await _skill_as_held(context, params.name)
    if not isinstance(found, _AsHeld):
        return found
    held = found.held
    text = let_out(held.text)
    skill = skill_in_use(params.name, replace(held, text=text))
    result = SkillLetOutReturns(skill=skill, at_pos=0)
    if text == held.text:
        return Unchanged(result)
    return _marked_plan(
        context,
        found,
        text if held.on else turned_off(text),
        result,
        f"Every model may read your skill {params.name}.",
    )


@dataclass(frozen=True, slots=True)
class _AsHeld:
    # A skill in use, with what a change of one of its marks is made from.
    name: str
    now: VersionNow
    held: SkillText
    in_use: str


async def _skill_as_held(
    context: LinkContext, name: str
) -> _AsHeld | Refusal | Failure:
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    history = await read_skill_history(stores.configs, now.rows)
    if isinstance(history, Failure):
        return history
    held = history.get(name, SkillHistory(None, ())).current
    in_use = _in_use_text(now, name)
    if held is None or in_use is None:
        return refusal("no_such", f"No skill named {name} is in use.")
    return _AsHeld(name, now, held, in_use)


def _marked_plan(
    context: LinkContext,
    found: _AsHeld,
    new: str,
    result: SkillSwitchReturns | SkillLetOutReturns,
    said: str,
) -> Plan | Refusal:
    # The plan that puts the skill in use as `new`, its text with other marks.
    draft = loaded_draft(found.now)
    if isinstance(draft, Refusal):
        return draft
    old = _draft_text(draft, found.name)
    if old != new:
        unseen = _unseen_copy(draft, found.name, found.in_use, old)
        if unseen is not None:
            return unseen
    after = with_skill_text(draft.record, found.name, new)
    refused = refused_config(after)
    if refused is not None:
        # One turned on again may no longer fit beside the skills added since.
        return refusal("bad_skill", refused.message)
    stores = version_stores(context)
    change = DraftChange(
        after=after,
        write=_write_skill(stores, found.name, old, new),
        result=result,
        lines=(_line(said),),
    )
    return draft_plan(context, found.now, draft, None, change)


async def skill_remove(
    context: LinkContext, params: SkillRemoveParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan removing the skill's files from your folder, then the draft in use.

    A skill out of use already changes nothing. Its files stay with the
    configs that held them, and what is kept names the last one.
    """
    del client
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    result = SkillRemoveReturns(at_pos=0)
    active = now.state.active
    if (
        active is None
        or now.active is None
        or params.name not in skill_texts(now.active)
    ):
        keep = await skill_not_kept(context, stores, now, params.name)
        if isinstance(keep, Failure):
            return keep
        return (
            Unchanged(result) if keep is None else Plan(Saved(keep, result), state="")
        )
    draft = loaded_draft(now)
    if isinstance(draft, Refusal):
        return draft
    files = skill_files(draft.record, params.name)
    in_use = skill_files(now.active, params.name)
    if any(in_use.get(path) != text for path, text in files.items()):
        # A file of your draft's copy that is not the one in use is nowhere
        # else, so removing it would lose it. Files the copy lacks are the
        # ones a remove cut short by a kill took already.
        return _changed(
            f"Your draft's copy of the skill {params.name} differs from the one in"
            " use. Put your draft in use, or take the edit out, first."
        )
    after = without_skill(draft.record, params.name)
    change = DraftChange(
        after=after,
        write=_remove_skill(stores, params.name, files),
        result=Saved(skill_set_aside(context, params.name, active, now.active), result),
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
        _with_uses(skill_in_use(name, held.current), uses)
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
        chats=tally.chats_of(skill.name),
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
    header = _header(text)
    return Skill(
        name=body.target,
        description=marked(header.description, _SOURCE[author]),
        on=header.on,
        kept_here=header.kept_here,
        author=author,
        state=state,
        not_measured=body.unmeasured,
        read_outside=body.from_outside,
        candidate=body.candidate,
        skill_rev=skill_rev(text),
    )


def skill_in_use(name: str, held: SkillText) -> Skill:
    """Give the record of a skill that the config in use holds with this text."""
    header = _header(held.text)
    author = _author(held)
    return Skill(
        name=name,
        description=marked(header.description, _SOURCE[author]),
        author=author,
        on=held.on,
        kept_here=header.kept_here,
        came_from=_outside(header.came_from),
        written_by=_outside(header.written_by),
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
    text = turned_on(file)
    on = text == file
    if held is not None and held.current is not None and held.current.text == text:
        return skill_in_use(name, replace(held.current, on=on))
    since = utc_text(stores.clock.now())
    saved = SkillText(skill_rev(text), text, since, "you", False, False, on)
    return skill_in_use(name, saved)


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
                on=True,
                kept_here=False,
                state="left_out",
                not_measured=False,
                read_outside=False,
                problem=marked(reason, "harness"),
                skill_rev=hashlib.sha256(line.encode("utf-8")).hexdigest(),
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
    # A skill you turned off stays off, whichever text it holds.
    on = current is None or current.on
    text = target.text if on else turned_off(target.text)
    old = _draft_text(draft, name)
    if old != text:
        unseen = _unseen_copy(draft, name, _in_use_text(now, name), old)
        if unseen is not None:
            return unseen
    after = with_skill_text(draft.record, name, text)
    refused = refused_config(after)
    if refused is not None:
        return _changed(
            f"Your draft with the earlier text of {name} is refused: {refused.message}"
        )
    back = replace(target, since=utc_text(stores.clock.now()), on=on)
    change = DraftChange(
        after=after,
        write=_write_skill(stores, name, old, text),
        result=SkillGoBackReturns(skill=skill_in_use(name, back), at_pos=0),
        lines=(_line(f"Your skill {name} goes back to its text of {target.since}."),),
    )
    return draft_plan(context, now, draft, None, change)


def _stale_save(
    now: VersionNow, draft: Draft, params: SkillSaveParams
) -> Refusal | None:
    # Why the save is not of the skill you saw, or None when it is.
    if params.skill_rev is None:
        return name_taken(now, draft, params.name)
    in_use = _in_use_text(now, params.name)
    if in_use is None or skill_rev(turned_on(in_use)) != params.skill_rev:
        return _changed(f"The skill {params.name} changed since you looked.")
    return _unseen_copy(draft, params.name, in_use, _draft_text(draft, params.name))


def name_taken(now: VersionNow, draft: Draft, name: str) -> Refusal | None:
    """Say why no new skill may have the name, or None when it is free.

    Every way to make a new skill asks this one question.
    """
    if _in_use_text(now, name) is None and _draft_text(draft, name) is None:
        # Only a copy your draft leaves out can stand in the way.
        return _unseen_copy(draft, name, None, None)
    return _changed(f"A skill named {name} is there already. Open it to edit it.")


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


def loaded_draft(now: VersionNow) -> Draft | Refusal:
    """Give your draft, or why nothing can be saved while it does not load."""
    if isinstance(now.draft, str):
        return _changed(f"Your draft does not load, so nothing changed: {now.draft}")
    return now.draft


def _write_skill(
    stores: VersionStores, name: str, old: str | None, new: str
) -> Callable[[], Awaitable[Refusal | Failure | None]]:
    async def write() -> Refusal | Failure | None:
        # A file left as it was, because it changed since it was read, is
        # found when the draft is read again before it goes in use.
        return await write_skill_text(stores, name, old, new)

    return write


def _remove_skill(
    stores: VersionStores, name: str, files: Mapping[str, str]
) -> Callable[[], Awaitable[Refusal | Failure | None]]:
    async def write() -> Refusal | Failure | None:
        return await remove_skill_files(stores, name, files)

    return write


def _draft_text(draft: Draft, name: str) -> str | None:
    return skill_files(draft.record, name).get(SKILL_FILE)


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
    return marked(_header(held.text).body, _SOURCE[_author(held)])


def _from_chat(held: SkillText) -> SkillFromChat | None:
    if held.ask is None:
        return None
    said = tuple(marked(line, "model") for line in held.ask.said)
    return SkillFromChat(session=held.ask.session, said=said)


def _author(held: SkillText) -> SkillAuthor:
    # The history knows who put a text in use. The header knows of one that
    # someone else wrote, also after you edited it.
    return "someone_else" if _header(held.text).came_from else held.author


def _earlier(held: SkillHistory) -> tuple[SkillText, ...]:
    # A name can pass from a skill of yours, once deleted, to one that someone
    # else wrote, when you put its files in your folder by hand. Your old
    # text would take away the mark of who wrote it while their other files
    # stay, so it is no version of theirs.
    current = held.current
    if current is None or _author(current) != "someone_else":
        return held.earlier
    return tuple(each for each in held.earlier if _author(each) == "someone_else")


def _outside(text: str | None) -> MarkedText | None:
    return None if text is None else marked(text, "outside")


def _other_files(
    files: Mapping[str, str], author: SkillAuthor
) -> tuple[RecordFile, ...]:
    return tuple(
        RecordFile(
            name=path.removeprefix(f"{REFERENCES}/"), text=marked(text, _SOURCE[author])
        )
        for path, text in sorted(files.items())
        if path not in (SKILL_FILE, SHARED_FILE)
    )


def _websites(held: SkillText, files: Sequence[RecordFile]) -> tuple[MarkedText, ...]:
    if _author(held) != "someone_else":
        return ()
    texts = [_header(held.text).body, *(file.text.text for file in files)]
    return tuple(marked(site, "outside") for site in websites_in(texts))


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
    "skill.switch": ActRow(handler=skill_switch),
    "skill.let_out": ActRow(handler=skill_let_out),
    "skill.remove": ActRow(handler=skill_remove),
}

MARKS: Mapping[CollectionName, MarkOf] = {"skills": _skills_rev}
