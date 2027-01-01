"""The tools that make and change a skill from a chat, on one yes for each ask."""

from collections.abc import Callable

from lamplighter.app import skill_changing, skill_making
from lamplighter.app.draft_in_use import VersionStores, version_now
from lamplighter.app.skill_changing import changed_skill
from lamplighter.app.skill_history import skill_rev, skill_texts
from lamplighter.app.skill_making import PROPOSE_SKILL, new_skill
from lamplighter.app.skill_writes import (
    MOVED,
    SkillWrite,
    before_now,
    refused,
    write_and_use,
)
from lamplighter.ports import (
    DeletedStore,
    Failure,
    JsonObject,
    OwnChange,
    Plan,
    ToolEntry,
    ToolResult,
    undo_of,
)

_PROBE_KIND = "skill_changed"
# A result holds the skill's whole text, as loading it does.
_OUTPUT_CAP = 50_000


class SkillTools:
    """`propose_skill` and `change_skill`. Satisfies ToolProvider."""

    def __init__(
        self, stores: VersionStores, deleted: DeletedStore, changed: Callable[[], None]
    ) -> None:
        """Write the skills in `stores`, and call `changed` after each.

        `deleted` knows the names of skills you deleted, which no other takes.
        """
        self._stores = stores
        self._deleted = deleted
        self._changed = changed
        # The texts an apply is putting in use now, which `check` can't
        # answer for yet.
        self._applying: set[str] = set()

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give both entries: changes that stand, each with an undo in the chat.

        They taint for a skill with words written after outside text was read,
        since the result holds them. Every other result says it is clean.
        """
        return tuple(
            ToolEntry(
                spec,
                "compensable",
                _OUTPUT_CAP,
                taints=True,
                outward=False,
                outside=False,
                seen_by_others=False,
                standing=True,
            )
            for spec in (skill_changing.SPEC, skill_making.SPEC)
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `skill:<name>`."""
        named = arguments.get("name" if name == PROPOSE_SKILL else "skill")
        return f"skill:{named}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: each tool is a change, which is planned and applied."""
        del arguments, confirmed
        return refused(f"{name} is not a read.")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give the skill's text before and after, by their marks, or why it can't be.

        One press on the Skills page saves the same, so one is enough here.
        """
        write = await self._write(name, arguments)
        if not isinstance(write, SkillWrite):
            return write
        return Plan(
            target=self.target(name, arguments),
            probe={
                "kind": _PROBE_KIND,
                "settings": str(self._stores.settings),
                "skill": write.name,
                **write.revs(),
            },
            undo=undo_of(
                OwnChange(
                    "skill",
                    write.name,
                    None if write.before is None else write.active,
                    skill_rev(write.after),
                )
            ),
            press_is_enough=True,
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Write the skill's file and put it in use, or say why not."""
        del confirmed
        probe = plan.probe or {}
        after = str(probe.get("after"))
        self._applying.add(after)
        try:
            write = await self._write(name, arguments)
            if not isinstance(write, SkillWrite):
                return write
            if write.revs() != {key: probe.get(key) for key in ("before", "after")}:
                return refused(MOVED)
            done = await write_and_use(self._stores, write)
        finally:
            self._applying.discard(after)
        if isinstance(done, ToolResult) and done.effect == "done":
            self._changed()
        return done

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's skill is in use as it would be, or as it was.

        None for another tool's probe, while the write is on its way, and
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

    async def _write(
        self, name: str, arguments: JsonObject
    ) -> SkillWrite | ToolResult | Failure:
        before = await before_now(self._stores)
        if isinstance(before, ToolResult | Failure):
            return before
        if name == PROPOSE_SKILL:
            return await new_skill(self._deleted, before, arguments)
        return changed_skill(before, arguments)
