"""One skill's new text on its way into use, as a chat's tools make and change skills.

Both save as the Skills page does: the skill's file in your folder, then the
version that holds it, put in use.
"""

import dataclasses
from dataclasses import dataclass

from lamplighter.adapters.builtin_tools import LoadableSkill, body_text
from lamplighter.app.config_record import draft_now
from lamplighter.app.draft_in_use import VersionStores, put_in_use, version_now
from lamplighter.app.own_files import REFERENCES, SHARED_FILE, SKILL_FILE
from lamplighter.app.skill_draft import skill_files, write_skill_text
from lamplighter.app.skill_header import read_skill_file
from lamplighter.app.skill_history import skill_rev
from lamplighter.core import NO_CONFIG
from lamplighter.ports import Failure, FromChat, JsonObject, ToolResult

# The note on the row that puts the text in use.
REASON = "Asked for in a chat."
ON_TRIAL = (
    "Another change is being tried out right now, and this one would end that. The"
    " person can do it on the Skills page."
)
UNREADABLE = (
    "The person's settings have a problem, so no skill can be saved until it is"
    " fixed. They can see it on the Skills page."
)
MOVED = "The person's skills changed just now, so nothing was saved. Look again."


@dataclass(frozen=True, slots=True)
class Before:
    """What a skill's new text is worked out from.

    `active` is the id of the version in use, `record` that version, and
    `draft` what your settings and your folder hold now.
    """

    active: str
    record: JsonObject
    draft: JsonObject


@dataclass(frozen=True, slots=True)
class SkillWrite:
    """A skill's file as it is in the version in use, and as it would be.

    `before` is None for a new skill. `record` is the version in use with
    `after` in it. `chat` is saved with it, and `told` starts what the model
    is told.
    """

    name: str
    active: str
    before: str | None
    after: str
    record: JsonObject
    chat: FromChat | None
    told: str

    def revs(self) -> JsonObject:
        """Give the marks of both texts, which a yes is held to."""
        before = None if self.before is None else skill_rev(self.before)
        return {"before": before, "after": skill_rev(self.after)}


async def before_now(stores: VersionStores) -> Before | ToolResult | Failure:
    """Read what a new text is worked out from, or say why no skill can be saved."""
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    if now.state.active is None or now.active is None:
        return refused(NO_CONFIG)
    if now.state.rollout is not None:
        return refused(ON_TRIAL)
    if isinstance(now.draft, str):
        return refused(UNREADABLE)
    return Before(now.state.active, now.active, now.draft.record)


async def write_and_use(
    stores: VersionStores, write: SkillWrite
) -> ToolResult | Failure:
    """Write the skill's file and put it in use, or say why not.

    A kill between the two leaves the file written and out of use. The same
    call then finds the file as it wants it, and goes on.
    """
    failed = await write_skill_text(stores, write.name, write.before, write.after)
    if failed is not None:
        return failed
    draft = await draft_now(stores.settings)
    files = {} if isinstance(draft, str) else skill_files(draft.record, write.name)
    if files.get(SKILL_FILE) != write.after:
        return refused(MOVED)
    made = await put_in_use(stores, write.record, write.active, REASON, write.chat)
    if isinstance(made, Failure):
        # The record was checked, so a refusal is the ledger's: another version
        # was put in use since. Any other failure may have come after the row
        # was written, which the tool's `check` finds out.
        if made.kind == "invalid_input":
            return refused(MOVED)
        return dataclasses.replace(made, effect="unknown")
    return _told(write)


def _told(write: SkillWrite) -> ToolResult:
    # The whole text is given, so the run that asked can follow it at once.
    header = read_skill_file(write.after)
    if isinstance(header, str):
        raise ValueError(f"a stored skill's header does not read: {header}")
    references = tuple(
        (path.removeprefix(f"{REFERENCES}/"), text)
        for path, text in skill_files(write.record, write.name).items()
        if path not in (SKILL_FILE, SHARED_FILE)
    )
    shown = body_text(LoadableSkill(write.name, header.body, references))
    return ToolResult(
        f"{write.told}\n{shown}",
        is_error=False,
        effect="done",
        clean=not header.outside,
        others_skill=None if header.came_from is None else write.name,
    )


def from_chat(name: str, said: str, arguments: JsonObject) -> FromChat | None:
    """Give where the text was asked for, by the ids the harness put in the call."""
    session, run = arguments.get("from_chat"), arguments.get("from_run")
    if not isinstance(session, str) or not isinstance(run, str):
        return None
    return FromChat(name, session, run, " ".join(said.split()))


def text_in(arguments: JsonObject, key: str) -> str:
    """Give one of a call's texts. The schema's check has run, so it is there."""
    value = arguments.get(key)
    return value if isinstance(value, str) else ""


def refused(text: str) -> ToolResult:
    """Turn the call down, in words that hold nothing from outside."""
    return ToolResult(text, is_error=True, effect="none", clean=True)
