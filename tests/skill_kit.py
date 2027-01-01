"""The tools that make and change skills, on made-up stores, for their tests."""

import asyncio
import dataclasses
from collections.abc import Callable, Sequence
from pathlib import Path

from lamplighter.adapters.builtin_tools import BuiltinUndoer
from lamplighter.app.config_record import read_draft
from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.skill_history import (
    SkillHistory,
    read_skill_history,
    skill_texts,
)
from lamplighter.app.skill_tools import SkillTools
from lamplighter.core import Turned, run_turn
from lamplighter.core.policy import Rule
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    DeletedThing,
    Event,
    Failure,
    JsonObject,
    Plan,
    RolloutRow,
    ThingName,
    ToolCallPart,
    ToolResult,
    rollout_state,
    utc_text,
)
from tests.builtin_kit import work_folder
from tests.link.version_kit import rows_of, version_stores
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, typed
from tests.rollout_kit import override
from tests.run_history import SESSION, SPEC, inbound
from tests.stub_tools import StubTools
from tests.waiting_clock import JumpingPastThreadsClock

LETTERS = (
    "---\n"
    "name: letters\n"
    'description: "How to write a made-up letter."\n'
    "license: made-up\n"
    "---\n"
    "# Letters\n\n- Keep it to one page.\n- Sign with a name.\n"
)


class Deleted:
    """The things you deleted, by name. Satisfies DeletedStore."""

    def __init__(self) -> None:
        self.things: dict[ThingName, DeletedThing] = {}

    async def get(self, name: ThingName) -> DeletedThing | None | Failure:
        return self.things.get(name)

    async def kept(self) -> tuple[DeletedThing, ...] | Failure:
        return tuple(self.things.values())

    async def blobs_of(self, name: ThingName) -> frozenset[str] | Failure:
        del name
        return frozenset()


class SkillKit:
    """The tools on made-up stores, with two skills in your folder and in use."""

    def __init__(self, folder: Path, letters: str = LETTERS) -> None:
        self.stores = version_stores(folder)
        self.told = 0
        self.deleted = Deleted()
        self.tool = self.tool_on(self.stores, self._tell)
        self.write("letters", letters)
        self.write("read-first", LETTERS.replace("name: letters", "name: read-first"))
        self.use_draft()

    def tool_on(
        self, stores: VersionStores, told: Callable[[], None] = lambda: None
    ) -> SkillTools:
        """Give the tools on stores of a test's own."""
        return SkillTools(stores, self.deleted, told)

    def _tell(self) -> None:
        self.told += 1

    def file(self, name: str) -> Path:
        return self.stores.own_dir / "skills" / name / "SKILL.md"

    def write(self, name: str, text: str) -> None:
        self.file(name).parent.mkdir(parents=True, exist_ok=True)
        self.file(name).write_text(text)

    def use_draft(self) -> None:
        draft = read_draft(self.stores.settings)
        assert not isinstance(draft, str), draft
        self.use(draft.record)

    def use(self, record: JsonObject) -> str:
        config = asyncio.run(self.stores.configs.put(record))
        assert isinstance(config, str), config
        self.append(override(config, self.active()))
        return config

    def append(self, row: RolloutRow) -> None:
        assert asyncio.run(self.stores.rollout.append(row)) is None

    def active(self) -> str | None:
        return rollout_state(rows_of(self.stores)).active

    def record(self) -> JsonObject:
        found = asyncio.run(self.stores.configs.get(self.active() or ""))
        assert not isinstance(found, Failure), found
        return found

    def in_use(self, name: str = "letters") -> str:
        return skill_texts(self.record())[name]

    def history(self, name: str = "letters") -> SkillHistory:
        found = asyncio.run(
            read_skill_history(self.stores.configs, rows_of(self.stores))
        )
        assert not isinstance(found, Failure), found
        return found[name]

    def planned(self, tool: str, arguments: JsonObject) -> Plan | str:
        """Plan the call, and give the plan or the words that refuse it."""
        found = asyncio.run(self.tool.plan(tool, arguments))
        if isinstance(found, Plan):
            return found
        assert isinstance(found, ToolResult) and found.is_error, found
        assert found.effect == "none"
        return found.text

    def applied(
        self, tool: str, arguments: JsonObject, plan: Plan
    ) -> ToolResult | Failure:
        return asyncio.run(self.tool.apply(tool, arguments, plan))

    def done(self, tool: str, arguments: JsonObject) -> ToolResult:
        """Plan and apply the call, and give what the model is told."""
        plan = self.planned(tool, arguments)
        assert isinstance(plan, Plan), plan
        found = self.applied(tool, arguments, plan)
        assert isinstance(found, ToolResult) and found.effect == "done", found
        return found


# A chat with the rule that ships, under which what can be undone needs no yes, and
# one whose table asks about each such change.
_UNDONE = Rule("changes_with_an_undo", "allow", action_class="compensable")
WITH_UNDO = dataclasses.replace(SPEC, rules=(*SPEC.rules, _UNDONE))
_ASK = Rule("ask_first", "ask", action_class="compensable")
ASKS_FIRST = dataclasses.replace(SPEC, rules=(*SPEC.rules, _ASK))


def in_a_run(
    kit: SkillKit,
    call: ToolCallPart,
    answers: Sequence[str],
    outside: bool = False,
    spec: RunSpec = SPEC,
) -> tuple[Turned, tuple[Event, ...]]:
    """Make the call in a chat, give each answer, and give how it ended."""
    clock = JumpingPastThreadsClock()
    tools = JoinedTools(StubTools(clock), kit.tool)
    loop = in_memory(ModelByRequest(in_order(asks(call), DONE)), clock, tools)
    first = dataclasses.replace(inbound("m1", "Always first names."), outside=outside)
    work = kit.stores.settings.parent / "work"
    work.mkdir()
    deps = dataclasses.replace(
        loop.deps, undoer=BuiltinUndoer(work_folder(work), loop.blobs)
    )

    async def body() -> tuple[Turned, tuple[Event, ...]]:
        assert not isinstance(await loop.inbox.accept(first), Failure)
        ended = await run_turn(SESSION, spec, deps)
        for answer in answers:
            said = typed("m2", answer, utc_text(clock.now()))
            assert not isinstance(await loop.inbox.accept(said), Failure)
            ended = await run_turn(SESSION, spec, deps)
        return ended, await loop.events(SESSION)

    return asyncio.run(body())
