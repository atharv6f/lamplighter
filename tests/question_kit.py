"""A loop whose tools read, read from outside, send off this Mac and change."""

import asyncio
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
from lamplighter.core import Turned, run_turn
from lamplighter.core.policy import Rule
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    Effect,
    Event,
    Failure,
    Inbound,
    JsonObject,
    Plan,
    TextPart,
    ToolCallPart,
    ToolEntry,
    ToolResult,
    ToolSpec,
    Usage,
)
from tests.kill_kit import MirroredLedger
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.waiting_clock import JumpingClock

USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
DONE = ScriptedReply((TextPart(text="Done."),), "end", USAGE)
_OBJECT: JsonObject = {"type": "object", "properties": {"q": {"type": "string"}}}
PAGE = ToolSpec("page", "Read a made-up page from outside.", _OBJECT)
SEND = ToolSpec("send", "Send a made-up query off this Mac.", _OBJECT)
# Every table here is the kits' table, which allows each class, with the
# rules a test adds in front.
ASK_PUT = Rule("ask_put", "ask", tool="put")
DENY_PUT = Rule("deny_put", "deny", tool="put")


def asks(*calls: ToolCallPart) -> ScriptedReply:
    return ScriptedReply(calls, "tool_calls", USAGE)


def put(name: str, text: str, call_id: str = "c1") -> ToolCallPart:
    return ToolCallPart(id=call_id, name="put", arguments={"name": name, "text": text})


def page(call_id: str = "p1") -> ToolCallPart:
    return ToolCallPart(id=call_id, name="page", arguments={"q": "news"})


def send(query: str, call_id: str = "s1") -> ToolCallPart:
    return ToolCallPart(id=call_id, name="send", arguments={"q": query})


def with_rules(*rules: Rule, spec: RunSpec = SPEC) -> RunSpec:
    """The spec with these rules in front of the kits' table."""
    return dataclasses.replace(spec, rules=(*rules, *spec.rules))


def typed(native_id: str, text: str, at: str) -> Inbound:
    """A message you typed, received at `at`."""
    return dataclasses.replace(inbound(native_id, text), sent_at=at, received_at=at)


class Joined:
    """The made-up world's tools, with `page` and `send` beside them. A ToolProvider."""

    def __init__(self, world: WorldTools, scripted: ScriptedTools) -> None:
        self.world = world
        self.scripted = scripted
        self._scripted = {entry.spec.name for entry in scripted.list_tools()}
        # A test's hooks: what happens as a read starts, and a target that
        # a test moves to show a call that changed after a yes.
        self.before_call: Callable[[], Awaitable[None]] | None = None
        self.moved_to: str | None = None
        # The names of outward tools whose calls a test says no one else sees.
        self.unseen: set[str] = set()
        # The names of tools a test says set up something that outlasts the
        # session, as a job does.
        self.standing: set[str] = set()
        # The names of tools a test says are planned before their question,
        # and what their plan answers in place of a plan, if it refuses.
        self.checked_first: set[str] = set()
        self.plan_refused: ToolResult | None = None

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return tuple(
            dataclasses.replace(
                entry,
                seen_by_others=entry.seen_by_others
                and entry.spec.name not in self.unseen,
                checked_first=entry.spec.name in self.checked_first,
                standing=entry.spec.name in self.standing,
            )
            for entry in (*self.world.list_tools(), *self.scripted.list_tools())
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        if self.moved_to is not None:
            return self.moved_to
        if name in self._scripted:
            return self.scripted.target(name, arguments)
        return self.world.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        if self.before_call is not None:
            await self.before_call()
        if name in self._scripted:
            return await self.scripted.call(name, arguments, confirmed)
        return await self.world.call(name, arguments, confirmed)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        if self.plan_refused is not None:
            return self.plan_refused
        return await self.world.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        return await self.world.apply(name, arguments, plan, confirmed)

    async def check(self, probe: JsonObject) -> bool | None:
        return await self.world.check(probe)


@dataclass
class Scene:
    """A loop on the joined tools, the world they change, and every query sent."""

    loop: Loop
    world: MadeUpWorld
    tools: Joined
    sent: list[str] = field(default_factory=list[str])
    rows: dict[int, Effect] = field(default_factory=dict[int, Effect])

    async def turn(self, spec: RunSpec = SPEC) -> Turned:
        return await run_turn(SESSION, spec, self.loop.deps)

    async def say(self, message: Inbound) -> None:
        accepted = await self.loop.inbox.accept(message)
        assert not isinstance(accepted, Failure), accepted

    async def events(self) -> tuple[Event, ...]:
        return await self.loop.events(SESSION)

    def close(self) -> None:
        self.tools.world.gone()


def scene_of(*replies: ScriptedReply, clock: JumpingClock | None = None) -> Scene:
    """A loop that plays the replies in order and then says it is done."""
    clock = clock or JumpingClock()
    world = MadeUpWorld(texts={})
    sent: list[str] = []

    async def read_page(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult("A made-up page.", is_error=False, effect="none")

    async def send_query(arguments: JsonObject) -> ToolResult:
        sent.append(str(arguments.get("q")))
        return ToolResult("Sent.", is_error=False, effect="none")

    scripted = ScriptedTools(
        [
            ScriptedTool(PAGE, read_page, taints=True, outside=True),
            ScriptedTool(SEND, send_query, taints=True, outward=True, outside=True),
        ]
    )
    tools = Joined(WorldTools(world, clock), scripted)
    played = in_order(*replies, DONE, DONE, DONE)
    loop = in_memory(ModelByRequest(played), clock, tools)
    rows: dict[int, Effect] = {}
    loop.ledger = MirroredLedger(loop.ledger, rows)  # type: ignore[assignment]
    return Scene(loop, world, tools, sent, rows)


def of_type(events: Sequence[Event], *kinds: str) -> list[Event]:
    return [event for event in events if event.type in kinds]


def results(events: Sequence[Event]) -> list[JsonObject]:
    return [event.payload for event in of_type(events, "tool_result")]


def acted(scene: Scene, body: Callable[[Scene], Awaitable[None]]) -> tuple[Event, ...]:
    """Run the body on the scene, and give the events. The tools end with it."""

    async def run() -> tuple[Event, ...]:
        try:
            await body(scene)
            return await scene.events()
        finally:
            scene.close()

    return asyncio.run(run())
