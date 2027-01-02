"""The `propose_skill` tool: a new skill written in a chat, and in use at once.

It is kept to the rules of a skill you write yourself. The shorter limits of
the self-improving loop are for a change that nobody reads before it is tried,
and here you see it in the chat, with an undo.
"""

from collections.abc import Mapping

from lamplighter.app.config_record import refused_config
from lamplighter.app.own_files import SKILL_FILE
from lamplighter.app.skill_draft import (
    is_kept,
    name_of_deleted,
    skill_files,
    with_skill_text,
)
from lamplighter.app.skill_header import (
    skill_file_text,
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
from lamplighter.ports import (
    DeletedStore,
    Failure,
    JsonObject,
    ToolResult,
    ToolSpec,
    thing_name,
)

PROPOSE_SKILL = "propose_skill"
MADE = (
    "Made the skill {name}. It is in use now, in this chat too, so don't load it"
    " here. Its text:"
)
# What a model elsewhere may not read yet is said, so the chat promises no more.
MADE_HERE = (
    "Made the skill {name}. It is in use now, in this chat too, so don't load it"
    " here. Only models on this Mac use it, until the person allows other models on"
    " the skill's page. Its text:"
)
TAKEN = (
    "A skill named {name} is in use already, so nothing was saved. change_skill"
    " changes that one. A new skill needs another name."
)
# Said where the chat may not know what the other skill is.
NAME_TAKEN = (
    "No new skill can be named {name}, so nothing was saved. Give it another name."
)
NOT_IN_USE_YET = (
    "The person has a skill named {name} in their folder that isn't in use, so"
    " nothing was saved. Give the new skill another name."
)
ONE_LINE = "The description is one line, with no tab or break."
NO_WORDS = "The skill has no instructions, so nothing was saved."
_SAID = "Made the skill"
# Far more than a good skill has. A longer one is refused as too large to load.
_MOST_CHARS = 40_000
SPEC = ToolSpec(
    PROPOSE_SKILL,
    "Make a new skill: its name, the one line that says when to use it, and its"
    " instructions. It is in use at once, and the person can undo it. If text from"
    " outside led to it, they are asked first."
    " Write the whole skill in one call.",
    {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "minLength": 1,
                "maxLength": 40,
                "description": "1 to 40 of a-z, 0-9 and -, with no - at the start or"
                " the end and no --. Not a skill you have already: change_skill"
                " changes that one.",
            },
            "description": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": "What the skill is for and when to use it, in one line.",
            },
            "body": {
                "type": "string",
                "minLength": 1,
                "maxLength": _MOST_CHARS,
                "description": "The skill's instructions, whole, in Markdown.",
            },
        },
        "required": ["name", "description", "body"],
        "additionalProperties": False,
    },
)


async def new_skill(
    deleted: DeletedStore, before: Before, arguments: JsonObject
) -> SkillWrite | ToolResult | Failure:
    """Give what making the skill writes, or why it can't be made."""
    name, description = text_in(arguments, "name"), text_in(arguments, "description")
    body = text_in(arguments, "body")
    if not description.isprintable():
        # The header holds it on one line, so a break or a tab in it would be
        # refused with words about YAML the call cannot act on.
        return refused(ONE_LINE)
    if not body.strip():
        return refused(NO_WORDS)
    kept_here = arguments.get("kept_here") is True
    held = skill_texts(before.record).get(name)
    if held is not None:
        known = kept_here or not is_kept(held)
        return refused((TAKEN if known else NAME_TAKEN).format(name=name))
    gone = await _gone(deleted, name, kept_here)
    if isinstance(gone, Failure):
        return gone
    if gone is not None:
        return refused(gone)
    text = skill_file_text(name, description, body)
    if arguments.get("outside") is True:
        text = with_outside_mark(text)
    if kept_here:
        text = with_kept_mark(text)
    if not _is_free(skill_files(before.draft, name), text):
        return refused(NOT_IN_USE_YET.format(name=name))
    record = with_skill_text(before.record, name, text)
    problem = refused_config(record)
    if problem is not None:
        return refused(problem.message)
    return SkillWrite(
        name=name,
        active=before.active,
        before=None,
        after=text,
        record=record,
        chat=from_chat(name, _SAID, arguments),
        told=(MADE_HERE if kept_here else MADE).format(name=name),
    )


async def _gone(
    deleted: DeletedStore, name: str, kept_here: bool
) -> str | None | Failure:
    # Why the name of a skill you deleted is not free. A chat another model reads is
    # not told of one that only a model on this Mac could read.
    why = await name_of_deleted(deleted, name)
    skill = thing_name("skill", name)
    if kept_here or skill is None or not isinstance(why, str):
        return why
    known = await deleted.get(skill)
    if isinstance(known, Failure):
        return known
    hidden = known is not None and known.kept_here
    return NAME_TAKEN.format(name=name) if hidden else why


def _is_free(copy: Mapping[str, str], text: str) -> bool:
    # A copy that is this very text was written by a call that a kill cut short
    # before it was in use, so the repeat goes on with it.
    return not copy or copy == {SKILL_FILE: text}
