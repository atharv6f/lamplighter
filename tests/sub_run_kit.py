"""A parent run that starts a reader of made-up pages, for the sub-run tests."""

import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field

from lamplighter.adapters import (
    MadeUpWorld,
    ScriptedReply,
    ScriptedTool,
    ScriptedTools,
    WorldTools,
)
from lamplighter.app.child_tools import ChildToolsMap, OpenedChild
from lamplighter.core import Deps, RunningSessions, RunSpec, run_turn
from lamplighter.core.approval_step import Waiting
from lamplighter.core.harness_texts import READER_SYSTEM
from lamplighter.core.hold_step import Holding
from lamplighter.core.run_ending import TurnEnd
from lamplighter.ports import (
    ChildStart,
    Clock,
    Event,
    Failure,
    JsonObject,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolProvider,
    ToolResult,
    ToolSpec,
)
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest, assistant_turns, check_request
from tests.question_kit import Joined
from tests.run_history import SESSION, SPEC, inbound

TASK = "Find the price of the made-up lamp on http://shop.invalid/lamp."
PAGE = "Lamp. Price: 42."
REPORT = "The lamp costs 42, read on http://shop.invalid/lamp."
ANSWER = "The lamp costs 42."
PARENT_SPEC = dataclasses.replace(
    SPEC, sub_runs=("read_pages",), max_sub_runs=4, sub_run_output_cap=20_000
)
OPEN_SPEC = ToolSpec(
    name="browser_open",
    description="Open a made-up page.",
    arguments_schema={
        "type": "object",
        "properties": {"url": {"type": "string"}},
        "required": ["url"],
    },
)


def reads(name: str, arguments: JsonObject, call_id: str = "call_r") -> ScriptedReply:
    return ScriptedReply(
        (ToolCallPart(id=call_id, name=name, arguments=arguments),), "tool_calls"
    )


def says(text: str) -> ScriptedReply:
    return ScriptedReply((TextPart(text),), "end")


PARENT_TURNS = (reads("read_pages", {"task": TASK}), says(ANSWER))
CHILD_TURNS = (reads("browser_open", {"url": "http://shop.invalid/lamp"}), says(REPORT))

POSTED: JsonObject = {"to": "shop", "text": "Is the made-up lamp in stock?"}
# A child that reads the page, then posts: its post is what it asks you for.
POSTING_CHILD_TURNS = (CHILD_TURNS[0], reads("post", POSTED, "call_p"), says(REPORT))


def is_child(request: ModelRequest) -> bool:
    return READER_SYSTEM in request.system


def by_run(
    parent: Sequence[ScriptedReply], child: Sequence[ScriptedReply]
) -> Callable[[ModelRequest], ScriptedReply]:
    """Answer the parent's and the child's requests each from its own script."""

    def choose(request: ModelRequest) -> ScriptedReply:
        check_request(request)
        turns = child if is_child(request) else parent
        return turns[min(assistant_turns(request), len(turns) - 1)]

    return choose


def page_tools(text: str = PAGE) -> ScriptedTools:
    async def open_page(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult(text=text, is_error=False, effect="none")

    tool = ScriptedTool(OPEN_SPEC, open_page, taints=True, outward=True, outside=True)
    return ScriptedTools([tool])


def posting_tools(world: MadeUpWorld, clock: Clock) -> Joined:
    """The page to read, and the made-up world's `post` beside it."""
    return Joined(WorldTools(world, clock), page_tools())


@dataclass
class Children:
    """Builds each child's page tools, and notes each open and close."""

    tools: ToolProvider = field(default_factory=page_tools)
    opened: list[ChildStart] = field(default_factory=list[ChildStart])
    closed: list[str] = field(default_factory=list[str])
    moves: list[str] = field(default_factory=list[str])
    after_open: Callable[[], Awaitable[None]] | None = None
    refuse: bool = False

    async def open_child(self, start: ChildStart) -> OpenedChild | Failure:
        if self.refuse:
            return Failure(
                kind="unavailable",
                effect="none",
                message="Docker is not running.",
                source="test",
            )
        self.opened.append(start)
        self.moves.append("open")
        if self.after_open is not None:
            await self.after_open()

        async def close() -> None:
            self.closed.append(start.child_session_id)
            self.moves.append("close")

        return OpenedChild(self.tools, close)

    @property
    def opened_after_close(self) -> bool:
        """Say whether the last thing done to the child's tools was to open them."""
        return self.moves[-1:] == ["open"]

    def map(self) -> ChildToolsMap:
        return ChildToolsMap(self.open_child)


def parent_loop(
    parent: Sequence[ScriptedReply] = PARENT_TURNS,
    child: Sequence[ScriptedReply] = CHILD_TURNS,
) -> Loop:
    return in_memory(ModelByRequest(by_run(parent, child)))


def deps_with(loop: Loop, children: Children) -> Deps:
    return dataclasses.replace(loop.deps, child_tools=children.map())


async def ask(loop: Loop, text: str = "How much is the lamp?") -> None:
    accepted = await loop.inbox.accept(inbound("m1", text))
    assert not isinstance(accepted, Failure), accepted


async def turn(
    deps: Deps, spec: RunSpec = PARENT_SPEC
) -> TurnEnd | Waiting | Holding | Failure | None:
    return await run_turn(SESSION, spec, deps)


def of_type(events: Sequence[Event], kind: str) -> list[Event]:
    return [event for event in events if event.type == kind]


def fresh(deps: Deps) -> Deps:
    """The same stores in a new process: nothing held in memory survives."""
    return dataclasses.replace(deps, running=RunningSessions())


@dataclass
class ChildLoop(Loop):
    """A loop whose deps build each child's tools, for the tests of the service."""

    children: Children = field(default_factory=Children)

    @property
    def deps(self) -> Deps:
        return dataclasses.replace(super().deps, child_tools=self.children.map())


def child_loop(loop: Loop, children: Children | None = None) -> ChildLoop:
    kept = {name.name: getattr(loop, name.name) for name in dataclasses.fields(loop)}
    return ChildLoop(**kept, children=children or Children())
