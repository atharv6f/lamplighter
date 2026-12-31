"""The `change_skill` tool: one line of a skill changed from a chat, after your yes.

It saves as the Skills page does: the skill's file in your folder, then the
version that holds it, put in use. The version is the one in use with that
line changed and nothing else, so an edit of yours that isn't in use yet
stays out of use.
"""

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.adapters.builtin_tools import LoadableSkill, body_text
from lamplighter.app.config_record import draft_now, refused_config
from lamplighter.app.draft_in_use import VersionStores, put_in_use, version_now
from lamplighter.app.job_tools_parts import skill_not_in_use
from lamplighter.app.own_files import SKILL_FILE
from lamplighter.app.skill_draft import (
    skill_files,
    with_skill_text,
    write_skill_text,
)
from lamplighter.app.skill_header import SkillFile, read_skill_file, with_outside_mark
from lamplighter.app.skill_history import skill_rev, skill_texts
from lamplighter.core import NO_CONFIG
from lamplighter.core.skill_lines import NotChanged, changed_body
from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
)

CHANGE_SKILL = "change_skill"
CHANGED = (
    "Changed the skill {name}. From the next message on, every chat and job that"
    " uses it works this way. Its text now:"
)
ON_TRIAL = (
    "Another change is being tried out right now, and this one would end that. The"
    " person can change the skill on the Skills page."
)
UNREADABLE = (
    "The person's settings have a problem, so no skill can be changed until it is"
    " fixed. They can see it on the Skills page."
)
EDITED_BY_HAND = (
    "The person has edited the file of that skill, and the edit is not in use yet, so"
    " nothing was changed. They can put it in use, or take it out, on the Skills page."
)
MOVED = "The skill was changed by someone else just now. Load it again."
# The note on the row that puts the change in use.
REASON = "Changed from a chat."
_PROBE_KIND = "skill_changed"
# The most characters of the old lines, and of the new: a question shows both.
_MOST_CHARS = 1_500
# The result holds the skill's whole text, as loading it does.
_OUTPUT_CAP = 50_000
_SPEC = ToolSpec(
    CHANGE_SKILL,
    "Change one of the person's skills from now on, when what they say is about all"
    " work of that kind and not only this piece. How such work is done belongs in its"
    " skill, not in memory. If they mean only this once, or it isn't clear, do it"
    " once and don't change the skill. If what they call the skill fits two in your"
    " list, ask which one and end your turn. Otherwise load the skill first, then"
    " change as little as you can: one line replaced, added or taken out. The person"
    " is asked for a yes. It can't change a skill's name or its line in your list:"
    " they do that on the Skills page.",
    {
        "type": "object",
        "properties": {
            "skill": {
                "type": "string",
                "description": "The skill's name, as in your list.",
            },
            "old": {
                "type": "string",
                "maxLength": _MOST_CHARS,
                "description": "The whole line to replace or take out, copied exactly"
                " from the loaded skill. An empty text adds `new` at the end.",
            },
            "new": {
                "type": "string",
                "maxLength": _MOST_CHARS,
                "description": "The whole new line, written as the skill's other lines"
                " are. An empty text takes the old line out.",
            },
        },
        # `old` too: a model that may leave it out does so where it means to
        # replace a line, and the skill then holds both.
        "required": ["skill", "old", "new"],
        "additionalProperties": False,
    },
)


@dataclass(frozen=True, slots=True)
class _Change:
    # The version in use, the skill's file in it, and both as they would be.
    active: str
    before: str
    after: str
    record: JsonObject

    def revs(self) -> JsonObject:
        return {"before": skill_rev(self.before), "after": skill_rev(self.after)}


class SkillChanges:
    """The one tool that changes a skill in use. Satisfies ToolProvider."""

    def __init__(self, stores: VersionStores, changed: Callable[[], None]) -> None:
        """Change the skills in `stores`, and call `changed` after each change."""
        self._stores = stores
        self._changed = changed
        # The texts an apply is putting in use now, which `check` can't
        # answer for yet.
        self._applying: set[str] = set()

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a change with no undo, which stands.

        It taints for a skill with words written after outside text was read,
        since the result holds them. Every other result says it is clean.
        """
        return (
            ToolEntry(
                _SPEC,
                "irreversible",
                _OUTPUT_CAP,
                taints=True,
                outward=False,
                outside=False,
                seen_by_others=False,
                standing=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `skill:<name>`."""
        del name
        return f"skill:{arguments.get('skill')}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a change, which is planned and applied."""
        del arguments, confirmed
        return _refused(f"{name} is not a read.")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give the skill's text before and after, by their marks, or why it can't be.

        One press on the Skills page saves the same, so one is enough here.
        """
        change = await self._change(arguments)
        if not isinstance(change, _Change):
            return change
        return Plan(
            target=self.target(name, arguments),
            probe={
                "kind": _PROBE_KIND,
                "settings": str(self._stores.settings),
                "skill": str(arguments.get("skill")),
                **change.revs(),
            },
            # An undo in the chat can't put it back. You can, on the skill's page.
            undo={"kind": "skill_page", "v": 1},
            press_is_enough=True,
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Write the skill's file and put the change in use, or say why not.

        A kill between the two leaves the file changed and the change out of
        use. The same call then finds the file as it wants it, and goes on.
        """
        del name, confirmed
        probe = plan.probe or {}
        after = str(probe.get("after"))
        self._applying.add(after)
        try:
            change = await self._change(arguments)
            if not isinstance(change, _Change):
                return change
            if change.revs() != {key: probe.get(key) for key in ("before", "after")}:
                return _refused(MOVED)
            return await self._saved(str(arguments.get("skill")), change)
        finally:
            self._applying.discard(after)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's skill is in use as changed, or as it was.

        None for another tool's probe, while the change is on its way, and
        when the skill is neither: it was changed again since, or removed.
        """
        mine = probe.get("settings") == str(self._stores.settings)
        if probe.get("kind") != _PROBE_KIND or not mine:
            return None
        if probe.get("after") in self._applying:
            return None
        now = await version_now(self._stores)
        if isinstance(now, Failure) or now.active is None:
            return None
        text = skill_texts(now.active).get(str(probe.get("skill")))
        rev = None if text is None else skill_rev(text)
        if rev == probe.get("after"):
            return True
        return False if rev == probe.get("before") else None

    async def _change(self, arguments: JsonObject) -> _Change | ToolResult | Failure:
        name = str(arguments.get("skill"))
        now = await version_now(self._stores)
        if isinstance(now, Failure):
            return now
        active = now.state.active
        if active is None or now.active is None:
            return _refused(NO_CONFIG)
        in_use = skill_texts(now.active)
        # One you turned off is in no chat's list, so no chat changes it.
        on = [each for each, text in in_use.items() if _header(text).on]
        unknown = skill_not_in_use(name, on)
        if unknown is not None:
            return _refused(unknown)
        if now.state.rollout is not None:
            return _refused(ON_TRIAL)
        if isinstance(now.draft, str):
            return _refused(UNREADABLE)
        change = _changed_file(active, now.active, in_use[name], arguments)
        if not isinstance(change, _Change):
            return change
        # A copy edited by hand and never in use is nowhere else, so writing
        # over it would lose it. One that holds this change already was
        # written by a call a kill cut short.
        copy = skill_files(now.draft.record, name).get(SKILL_FILE)
        if copy not in (change.before, change.after):
            return _refused(EDITED_BY_HAND)
        return change

    async def _saved(self, name: str, change: _Change) -> ToolResult | Failure:
        stores = self._stores
        failed = await write_skill_text(stores, name, change.before, change.after)
        if failed is not None:
            return failed
        draft = await draft_now(stores.settings)
        files = {} if isinstance(draft, str) else skill_files(draft.record, name)
        if files.get(SKILL_FILE) != change.after:
            return _refused(MOVED)
        made = await put_in_use(stores, change.record, change.active, REASON)
        if isinstance(made, Failure):
            # The record was checked, so a refusal is the ledger's: another
            # version was put in use since. Any other failure may have come
            # after the row was written, which `check` finds out.
            if made.kind == "invalid_input":
                return _refused(MOVED)
            return dataclasses.replace(made, effect="unknown")
        self._changed()
        header = _header(change.after)
        references = tuple(
            (path, text)
            for path, text in skill_files(change.record, name).items()
            if path != SKILL_FILE
        )
        shown = body_text(LoadableSkill(name, header.body, references))
        return ToolResult(
            f"{CHANGED.format(name=name)}\n{shown}",
            is_error=False,
            effect="done",
            clean=not header.outside,
            others_skill=None if header.came_from is None else name,
        )


def _changed_file(
    active: str, record: JsonObject, before: str, arguments: JsonObject
) -> _Change | ToolResult:
    # The header is kept as it is, to the byte: the tool changes only what
    # comes after it.
    held = _header(before)
    old, new = str(arguments.get("old")), str(arguments.get("new"))
    body = changed_body(held.body, old, new)
    if isinstance(body, NotChanged):
        clean = not (body.quotes and held.outside)
        return dataclasses.replace(_refused(body.why), clean=clean)
    after = before.removesuffix(held.body) + body
    if arguments.get("outside") is True:
        after = with_outside_mark(after)
    changed = with_skill_text(record, str(arguments.get("skill")), after)
    problem = refused_config(changed)
    if problem is not None:
        return _refused(problem.message)
    return _Change(active, before, after, changed)


def _header(text: str) -> SkillFile:
    read = read_skill_file(text)
    if isinstance(read, str):
        # A stored config's skill passed the same reading when it was stored.
        raise ValueError(f"a stored skill's header does not read: {read}")
    return read


def _refused(text: str) -> ToolResult:
    return ToolResult(text, is_error=True, effect="none", clean=True)
