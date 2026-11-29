"""The world of a crash table run: a real store folder, the made-up tools, a terminal.

Each process opens the SQLite store anew, drives the chat on it through
counted ports, and closes it when it ends or is killed, as the operating
system would close a dead process's files. The terminal types your answer
into the inbox when it shows a question, through the process's own counted
inbox, so the answer's writes are crash points too.
"""

import asyncio
import contextlib
import dataclasses
import shutil
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.adapters import (
    CountingIds,
    MadeUpWorld,
    ScriptedBreak,
    ScriptedChannel,
    ScriptedReply,
    WorldTools,
)
from lamplighter.adapters.file_blob_store import FileBlobStore
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.adapters.sqlite import (
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteInbox,
    SqliteOutbox,
    open_database,
)
from lamplighter.core import (
    UPCASTERS,
    Deps,
    MemorySettings,
    Observers,
    RunningSessions,
    RunSpec,
    Wake,
    drive,
    secret_shape,
)
from lamplighter.core.policy import Rule
from lamplighter.ports import (
    ActionClass,
    DeliveryReceipt,
    Failure,
    Inbox,
    JsonObject,
    ModelRequest,
    Outbound,
    Plan,
    ToolCallPart,
    ToolEntry,
    ToolResult,
    utc_text,
)
from tests.faults.hook import FaultHook, Passed, Point
from tests.invariants import Saved, Seen, SeenRequest
from tests.kill_kit import Killed, answers
from tests.kill_scenarios import calls, text
from tests.model_by_request import ModelByRequest
from tests.model_samples import PROFILE
from tests.port_counter import (
    CountedBlobs,
    CountedChannel,
    CountedInbox,
    CountedLedger,
    CountedLog,
    CountedModel,
    CountedOutbox,
    CountedTools,
    Counter,
)
from tests.question_kit import with_rules
from tests.run_history import MODEL_NAME, SESSION, SPEC, inbound
from tests.store_reading import read_saved
from tests.turn_parts_kit import same_parts
from tests.waiting_clock import JumpingClock

MOST_RECORD_BYTES = 200_000
MOST_BLOB_BYTES = 64 * 1024 * 1024
STORE_TIMEOUT_S = 1.0
# Past the time a question stays open.
LATER_S = SPEC.approval_ms // 1000 + 1
WITH_MEMORY = dataclasses.replace(
    SPEC,
    memory=MemorySettings(
        enabled=True, max_index_tokens=2_000, recall_max=10, max_per_run=10
    ),
)
# More processes than any run needs after its kills: a run still not quiet
# after these is stuck.
MOST_PROCESSES = 6
ASKED_TEXT = "asks for your yes"

type Variant = str


@dataclass(frozen=True, slots=True)
class ClassScenario:
    """One tool call of one class, under one variant of the policy and your answer.

    `variant` is `allowed`, `asked, yes`, `asked, no answer`, `asked, late
    yes` or `lies`. A late yes is typed after the question has closed.
    """

    action_class: ActionClass
    tool: str
    arguments: JsonObject
    variant: Variant

    @property
    def name(self) -> str:
        """Give the scenario's name, such as `put, asked, yes`."""
        return f"{self.tool}, {self.variant}"

    @property
    def asks(self) -> bool:
        """Say whether the policy asks for your yes."""
        return self.variant.startswith("asked")

    @property
    def answer(self) -> str | None:
        """Give what you type when the question shows, if anything."""
        return "yes" if self.variant in ("asked, yes", "asked, late yes") else None

    @property
    def spec(self) -> RunSpec:
        """Give the run's settings, with a rule that asks when the variant does.

        Memory is on, so each kill also falls around the first run's
        memory snapshot.
        """
        if not self.asks:
            return WITH_MEMORY
        return with_rules(
            Rule(f"ask_{self.tool}", "ask", tool=self.tool), spec=WITH_MEMORY
        )

    @property
    def message(self) -> str:
        """Give what you write to start the run."""
        return f"Use {self.tool}."

    def script(self) -> dict[str, tuple[ScriptedReply, ...]]:
        """Give the model's replies: the one call, then a text.

        A late yes is a message of its own, which gets a text.
        """
        made = ToolCallPart(id="c1", name=self.tool, arguments=dict(self.arguments))
        return {
            self.message: (calls(made), text(f"Used {self.tool}.")),
            "yes": (text("Nothing is waiting for a yes."),),
        }


@dataclass
class FolderWorld:
    """What outlives every process of one run."""

    folder: Path
    scenario: ClassScenario
    made: MadeUpWorld = field(default_factory=MadeUpWorld)
    clock: JumpingClock = field(default_factory=JumpingClock)
    ids: CountingIds = field(default_factory=CountingIds)
    shown: list[Outbound] = field(default_factory=list[Outbound])
    given: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    requests: list[ModelRequest] = field(default_factory=list[ModelRequest])
    passed: list[Passed] = field(default_factory=list[Passed])
    lied: bool = False
    processes: int = 0

    def seen(self) -> Seen:
        """Give what the outside saw."""
        stays = PROFILE.stays_on_mac
        return Seen(
            given=tuple(self.given),
            shown=tuple(self.shown),
            starts=tuple(self.made.started),
            changes=tuple(self.made.changed),
            requests=tuple(SeenRequest(SESSION, stays, r) for r in self.requests),
        )

    def saved(self) -> Saved:
        """Give what the store holds."""
        return read_saved(self.folder)


class _Terminal(ScriptedChannel):
    """Shows each message into the world, and types the answer when it shows a question.

    The answer's id comes from the question's, so a question shown again
    after a kill types nothing new.
    """

    def __init__(self, world: FolderWorld, inbox: Inbox) -> None:
        super().__init__([], world.clock)
        self._world = world
        self._inbox = inbox

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        receipt = await super().send(out)
        self._world.shown.append(out)
        answer = self._world.scenario.answer
        if answer is not None and ASKED_TEXT in out.text:
            if self._world.scenario.variant == "asked, late yes":
                self._world.clock.seconds += LATER_S
            now = utc_text(self._world.clock.now())
            typed = dataclasses.replace(
                inbound(f"answer-{out.out_id[:12]}", answer),
                sent_at=now,
                received_at=now,
            )
            self._world.given.append((typed.channel, typed.native_id))
            accepted = await self._inbox.accept(typed)
            assert not isinstance(accepted, Failure), accepted
        return receipt


class _Lying:
    """The world's tools, but the first change says it cannot tell if it happened.

    The change is made first, as a tool whose line drops after it acted.
    """

    def __init__(self, inner: WorldTools, world: FolderWorld) -> None:
        self._inner = inner
        self._world = world

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return self._inner.list_tools()

    def target(self, name: str, arguments: JsonObject) -> str:
        return self._inner.target(name, arguments)

    async def call(self, name: str, arguments: JsonObject) -> ToolResult | Failure:
        return await self._inner.call(name, arguments)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        return await self._inner.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan
    ) -> ToolResult | Failure:
        applied = await self._inner.apply(name, arguments, plan)
        if self._world.lied:
            return applied
        self._world.lied = True
        return Failure(
            kind="transient",
            effect="unknown",
            message="The line dropped before the answer came.",
            source="t",
        )

    async def check(self, probe: JsonObject) -> bool | None:
        return await self._inner.check(probe)


def new_world(scenario: ClassScenario) -> FolderWorld:
    """Give a world with an empty store and the scenario's message waiting in it."""
    folder = Path(tempfile.mkdtemp(prefix="crash-table-"))
    world = FolderWorld(folder=folder, scenario=scenario)
    made = inbound("m1", scenario.message)
    world.given.append((made.channel, made.native_id))

    async def fill() -> None:
        connection = open_database(folder / "state.db", STORE_TIMEOUT_S)
        assert not isinstance(connection, Failure), connection
        try:
            accepted = await SqliteInbox(connection, MOST_RECORD_BYTES).accept(made)
            assert not isinstance(accepted, Failure), accepted
        finally:
            connection.close()

    asyncio.run(fill())
    return world


def remove(world: FolderWorld) -> None:
    """Delete the world's store folder."""
    shutil.rmtree(world.folder)


def run_process(world: FolderWorld, kills: Sequence[Point] = ()) -> None:
    """Run one process on the world to its end, or to the first kill it reaches.

    With no answer coming, time moves past the question's end before each
    process after the first, as when you never answer.
    """
    if world.processes and world.scenario.variant == "asked, no answer":
        world.clock.seconds += LATER_S
    world.processes += 1
    with contextlib.suppress(Killed):
        asyncio.run(_one_process(world, FaultHook(world.passed, kills)))


async def _one_process(world: FolderWorld, hook: FaultHook) -> None:
    connection = open_database(world.folder / "state.db", STORE_TIMEOUT_S)
    assert not isinstance(connection, Failure), connection
    made = WorldTools(world.made, world.clock)
    counter = Counter(hook=hook)
    try:
        inbox = CountedInbox(SqliteInbox(connection, MOST_RECORD_BYTES), counter)
        tools = _Lying(made, world) if world.scenario.variant == "lies" else made
        choose = answers(world.scenario.script())

        def recorded(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
            world.requests.append(request)
            return choose(request)

        blobs = FileBlobStore(world.folder / "blobs", world.clock, MOST_BLOB_BYTES)
        deps = Deps(
            log=CountedLog(
                SqliteEventLog(connection, UPCASTERS, MOST_RECORD_BYTES), counter
            ),
            inbox=inbox,
            outbox=CountedOutbox(
                SqliteOutbox(connection, world.clock, MOST_RECORD_BYTES), counter
            ),
            models={MODEL_NAME: CountedModel(ModelByRequest(recorded), counter)},
            health={},
            tools=CountedTools(tools, counter),
            ledger=CountedLedger(
                SqliteEffectLedger(connection, world.clock, MOST_RECORD_BYTES), counter
            ),
            blobs=CountedBlobs(blobs, counter),
            memory=FileMemoryStore(world.folder / "memory"),
            clock=world.clock,
            ids=world.ids,
            observers=Observers(),
            running=RunningSessions(),
            looks_secret=secret_shape,
        )
        wake = Wake()
        wake.end_input()
        channel = CountedChannel(_Terminal(world, inbox), counter)
        driven = await drive(
            SESSION,
            deps,
            same_parts(world.scenario.spec, deps),
            channel,
            wake,
            lambda: None,
            _no_line,
        )
        assert driven is None, driven
    finally:
        # Nothing a tool left running reaches the world once the process is
        # gone, and its file is closed, so an open transaction rolls back.
        made.gone()
        connection.close()


def _no_line(line: str) -> None:
    # The checker reads the store and the world, not the lines shown.
    del line


def is_quiet(world: FolderWorld) -> bool:
    """Say whether no message is left to take, no reply to send and no run open."""
    saved = world.saved()
    pending = [row for row in saved.inbox if row.routed is None]
    due = [row for row in saved.outbox if row.state in ("pending", "sending")]
    open_runs = sum(
        1 if e.type == "run_started" else -1
        for events in saved.events.values()
        for e in events
        if e.type in ("run_started", "run_end")
    )
    return not pending and not due and open_runs == 0


def played(scenario: ClassScenario, kills: Sequence[Point] = ()) -> FolderWorld:
    """Run processes until the world is quiet, killing at each point of `kills`."""
    world = new_world(scenario)
    for _ in range(MOST_PROCESSES):
        run_process(world, kills)
        if is_quiet(world):
            break
    return world
