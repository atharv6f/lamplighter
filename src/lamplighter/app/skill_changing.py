"""The `change_skill` tool: lines of a skill changed from a chat, after your yes.

All that one ask changes goes in one call, so it is one question and one
version. The version is the one in use with those lines changed and nothing
else, so an edit of yours that isn't in use yet stays out of use.
"""

import dataclasses
from collections.abc import Mapping, Sequence
from typing import cast

from lamplighter.app.config_record import refused_config
from lamplighter.app.job_tools_parts import skill_not_in_use
from lamplighter.app.own_files import SKILL_FILE
from lamplighter.app.skill_draft import open_skills, skill_files, with_skill_text
from lamplighter.app.skill_header import (
    SkillFile,
    read_skill_file,
    with_kept_mark,
    with_outside_mark,
)
from lamplighter.app.skill_history import skill_texts
from lamplighter.app.skill_writes import (
    Before,
    SkillWrite,
    from_chat,
    refused,
    text_in,
)
from lamplighter.core.skill_lines import NotChanged, changed_body
from lamplighter.ports import JsonObject, ToolResult, ToolSpec

CHANGE_SKILL = "change_skill"
CHANGED = (
    "Changed the skill {name}. From the next message on, every chat and job that"
    " uses it works this way. Its text now:"
)
CHANGED_HERE = (
    "Changed the skill {name}. From the next message on, every chat and job on a model"
    " on this Mac that uses it works this way. Those on other models do so once the"
    " person allows it on the skill's page. Its text now:"
)
EDITED_BY_HAND = (
    "The person has edited the file of that skill, and the edit is not in use yet, so"
    " nothing was changed. They can put it in use, or take it out, on the Skills page."
)
# Said to a model that was given an earlier text of the skill, and isn't told so.
ONLY_BY_HAND = (
    "That skill can't be changed from this chat, so nothing was saved. The person can"
    " change it on the Skills page."
)
# The most characters of the old lines, and of the new, in one change.
_MOST_OLD, _MOST_NEW = 4_000, 20_000
_MOST_CHANGES = 40
SPEC = ToolSpec(
    CHANGE_SKILL,
    "Change one of the person's skills from now on, when what they say is about all"
    " work of that kind and not only this piece. How such work is done belongs in its"
    " skill, not in memory. If they mean only this once, or it isn't clear, do it"
    " once and don't change the skill. If what they call the skill fits two in your"
    " list, ask which one and end your turn, also when one seems likelier. Otherwise"
    " load the skill first, then change as little as you can: lines replaced, added"
    " or taken out. Give all that they asked for in one call. The person can undo"
    " it. It can't change a skill's name or its line in your list: they do that on"
    " the Skills page.",
    {
        "type": "object",
        "properties": {
            "skill": {
                "type": "string",
                "description": "The skill's name, as in your list.",
            },
            "changes": {
                "type": "array",
                "minItems": 1,
                "maxItems": _MOST_CHANGES,
                "description": "The changes, made one after another.",
                "items": {
                    "type": "object",
                    "properties": {
                        "old": {
                            "type": "string",
                            "maxLength": _MOST_OLD,
                            "description": "The whole line to replace or take out,"
                            " copied exactly from the loaded skill. An empty text"
                            " adds `new` at the end.",
                        },
                        "new": {
                            "type": "string",
                            "maxLength": _MOST_NEW,
                            "description": "The whole new line, or lines, written as"
                            " the skill's others are. An empty text takes the old"
                            " line out.",
                        },
                    },
                    # `old` too: a model that may leave it out does so where it
                    # means to replace a line, and the skill then holds both.
                    "required": ["old", "new"],
                    "additionalProperties": False,
                },
            },
            "what_changed": {
                "type": "string",
                "minLength": 1,
                "maxLength": 100,
                "description": "What the changes do together, in a few words that"
                " start with a verb in the past, such as: Added the closing line."
                " The person finds this version by it later.",
            },
        },
        "required": ["skill", "changes", "what_changed"],
        "additionalProperties": False,
    },
)


def changed_skill(before: Before, arguments: JsonObject) -> SkillWrite | ToolResult:
    """Give what the changes write, or why they can't be made."""
    name = text_in(arguments, "skill")
    in_use = skill_texts(before.record)
    # One you turned off is in no chat's list, so no chat changes it.
    on = {each: text for each, text in in_use.items() if _header(text).on}
    kept_here = arguments.get("kept_here") is True
    if not kept_here:
        # A chat that another model reads is never told of what is kept here.
        for_any = open_skills(before.record)
        on = {each: text for each, text in on.items() if each in for_any}
    unknown = skill_not_in_use(name, on)
    if unknown is not None:
        return refused(unknown)
    if not kept_here and _header(in_use[name]).kept_here:
        return refused(ONLY_BY_HAND)
    after = _changed_file(in_use[name], arguments)
    if isinstance(after, ToolResult):
        return after
    record = with_skill_text(before.record, name, after)
    problem = refused_config(record)
    if problem is not None:
        return refused(problem.message)
    # A copy edited by hand and never in use is nowhere else, so writing over
    # it would lose it. One that holds this change already was written by a
    # call a kill cut short.
    copy = skill_files(before.draft, name).get(SKILL_FILE)
    if copy not in (in_use[name], after):
        return refused(EDITED_BY_HAND)
    return SkillWrite(
        name=name,
        active=before.active,
        before=in_use[name],
        after=after,
        record=record,
        chat=from_chat(name, text_in(arguments, "what_changed"), arguments),
        told=(CHANGED_HERE if kept_here else CHANGED).format(name=name),
    )


def _changed_file(text: str, arguments: JsonObject) -> str | ToolResult:
    # The header is kept as it is, to the byte: the tool changes only what
    # comes after it.
    held = _header(text)
    body = _changed_body(held, _changes(arguments))
    if isinstance(body, ToolResult):
        return body
    after = text.removesuffix(held.body) + body
    if arguments.get("outside") is True:
        after = with_outside_mark(after)
    return with_kept_mark(after) if arguments.get("kept_here") is True else after


def _changed_body(
    held: SkillFile, changes: Sequence[Mapping[str, str]]
) -> str | ToolResult:
    # Nothing is asked until every change fits, and all that don't are named at
    # once, so the model needs one more try and not one for each.
    body, wrong = held.body, list[tuple[int, NotChanged]]()
    for number, change in enumerate(changes, start=1):
        done = changed_body(body, change["old"], change["new"])
        if isinstance(done, NotChanged):
            wrong.append((number, done))
        else:
            body = done
    if not wrong:
        return body
    quotes = any(each.quotes for _, each in wrong)
    alone = len(changes) == 1
    why = "\n".join(
        each.why if alone else f"Change {number}: {each.why}" for number, each in wrong
    )
    if not alone:
        why += f"\n{OTHERS_FIT}"
    return dataclasses.replace(refused(why), clean=not (quotes and held.outside))


OTHERS_FIT = "The other changes fit. Give all of them again, with these put right."


def _changes(arguments: JsonObject) -> Sequence[Mapping[str, str]]:
    # The schema's check has run, so each holds both texts.
    return cast(Sequence[Mapping[str, str]], arguments["changes"])


def _header(text: str) -> SkillFile:
    read = read_skill_file(text)
    if isinstance(read, str):
        # A stored config's skill passed the same reading when it was stored.
        raise ValueError(f"a stored skill's header does not read: {read}")
    return read
