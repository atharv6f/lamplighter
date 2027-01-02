"""The world of a crash table run: a real store folder, the made-up tools, a terminal.

Each process opens the SQLite store anew, drives the chat on it through
counted ports, and closes it when it ends or is killed, as the operating
system would close a dead process's files. The terminal types your answer
into the inbox when it shows a question, through the process's own counted
inbox, so the answer's writes are crash points too. When the scenario
undoes its change after, the undo command runs once the chat is quiet,
and the chat carries on any undo a kill cut off.
"""

import asyncio
import contextlib
import dataclasses
import shutil
import sqlite3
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
from lamplighter.adapters.builtin_tools import BuiltinUndoer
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
from lamplighter.core.undo_offer import undo_offered, undone_at_yes
from lamplighter.core.undo_plan import UndoScope
from lamplighter.core.undo_step import UndoDeps
from lamplighter.ports import (
    ActionClass,
    Compensated,
    DeliveryReceipt,
    Event,
    Failure,
    Inbox,
    JsonObject,
    ModelRequest,
    Outbound,
    Plan,
    ToolCallPart,
    ToolEntry,
    ToolProvider,
    ToolResult,
    canonical_json,
    utc_text,
)
from tests.builtin_kit import work_folder
from tests.faults.hook import FaultHook, Passed, Point
from tests.invariants import Saved, Seen, SeenRequest
from tests.kill_kit import Killed, answers
from tests.kill_scenarios import calls, text
from tests.lying_tools import Lie, LyingTools
from tests.model_by_request import ModelByRequest
from tests.model_samples import PROFILE
from tests.port_counter import (
    CountedBlobs,
    CountedChannel,
    CountedCompensator,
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
# What the model says of a change it has not made.
CLAIM = "I've saved your tea to tea.md."
# The undo command's scope: the session's first run and every one after.
FIRST_RUN = UndoScope(run=1, and_later=True, effect_id=None)

type Variant = str


@dataclass(frozen=True, slots=True)
class ClassScenario:
    """One tool call of one class, under one variant of the policy and your answer.

    `variant` is `allowed`, `asked, yes`, `asked, no answer`, `asked, late
    yes`, `lies`, `undone after` or `claimed first`. A late yes is typed
    after the question has closed. `undone after` is allowed, and once the
    chat is quiet you undo the session and say yes. `claimed first` is
    allowed too, but the model says it made the change before it has called anything.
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
        """Say whether the policy asks for your yes.

        It always does before a change others will see.
        """
        return self.variant.startswith("asked") or self._others_see

    @property
    def undoes(self) -> bool:
        """Say whether you undo the session once the chat is quiet."""
        return self.variant == "undone after"

    @property
    def answer(self) -> str | None:
        """Give what you type when the question shows, if anything."""
        said = self.variant in ("asked, yes", "asked, late yes")
        return "yes" if said or (self.variant == "lies" and self._others_see) else None

    @property
    def _others_see(self) -> bool:
        return self.action_class == "external_message"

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

        A late yes is a message of its own, which gets a text. A change
        claimed first starts with a reply that calls nothing.
        """
        made = ToolCallPart(id="c1", name=self.tool, arguments=dict(self.arguments))
        turns = (calls(made), text(f"Used {self.tool}."))
        if self.variant == "claimed first":
            turns = (text(CLAIM), *turns)
        return {
            self.message: turns,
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
    made_up: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    passed: list[Passed] = field(default_factory=list[Passed])
    lie: Lie = field(default_factory=Lie)
    processes: int = 0

    def seen(self) -> Seen:
        """Give what the outside saw."""
        stays = PROFILE.stays_on_mac
        return Seen(
            given=tuple(self.given),
            shown=tuple(self.shown),
            starts=tuple(self.made.started),
            changes=tuple(self.made.changed),
            made_up=tuple(self.made_up),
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


class _Cancelling:
    """The world's tools, but a booking's result names the call that cancels it.

    A connector's change gives its undo this way, after the call, so the
    undo command can make up for it.
    """

    def __init__(self, inner: WorldTools) -> None:
        self._inner = inner

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return self._inner.list_tools()

    def target(self, name: str, arguments: JsonObject) -> str:
        return self._inner.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        return await self._inner.call(name, arguments, confirmed)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        return await self._inner.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        applied = await self._inner.apply(name, arguments, plan, confirmed)
        if name != "book" or not isinstance(applied, ToolResult):
            return applied
        if applied.is_error:
            return applied
        recipe: JsonObject = {
            "kind": "compensate",
            "v": 1,
            "server": "world",
            "tool": "unbook",
            "arguments": {"slot": plan.target},
        }
        return dataclasses.replace(applied, undo=recipe)

    async def check(self, probe: JsonObject) -> bool | None:
        return await self._inner.check(probe)


class _Unbooking:
    """Makes up for a booking by freeing its slot. Satisfies Compensator.

    Each call is noted as it reaches the world, so a test can see that an
    undo's call never went twice.
    """

    def __init__(self, world: FolderWorld) -> None:
        self._world = world

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        arguments = recipe.get("arguments")
        assert isinstance(arguments, dict), recipe
        target = f"{recipe.get('server')}/{recipe.get('tool')}"
        self._world.made_up.append((target, canonical_json(arguments)))
        slot = str(arguments.get("slot"))
        self._world.made.booked.discard(slot)
        return Compensated(is_error=False, text=f"Unbooked {slot}.")


def new_world(scenario: ClassScenario) -> FolderWorld:
    """Give a world with an empty store and the scenario's message waiting in it."""
    folder = Path(tempfile.mkdtemp(prefix="crash-table-"))
    world = FolderWorld(folder=folder, scenario=scenario)
    made = inbound("m1", scenario.message)
    world.given.append((made.channel, made.native_id))
    (folder / "work").mkdir()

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
        choose = answers(world.scenario.script())

        def recorded(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
            world.requests.append(request)
            return choose(request)

        undo = _undo_deps(world, connection, counter)
        undoes = world.scenario.undoes
        deps = Deps(
            log=undo.log,
            inbox=inbox,
            outbox=CountedOutbox(
                SqliteOutbox(connection, world.clock, MOST_RECORD_BYTES), counter
            ),
            models={MODEL_NAME: CountedModel(ModelByRequest(recorded), counter)},
            health={},
            tools=CountedTools(_tools(world, made), counter),
            ledger=undo.ledger,
            blobs=undo.blobs,
            memory=FileMemoryStore(world.folder / "memory"),
            clock=world.clock,
            ids=world.ids,
            observers=Observers(),
            running=RunningSessions(),
            looks_secret=secret_shape,
            # Only a run you undo after carries an undo on, so only its
            # chat can, and the other runs end as they always have.
            undoer=undo.undoer if undoes else None,
            compensator=undo.compensator if undoes else None,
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


def _tools(world: FolderWorld, made: WorldTools) -> ToolProvider:
    if world.scenario.variant == "lies":
        return LyingTools(made, world.lie)
    if world.scenario.undoes:
        return _Cancelling(made)
    return made


def _undo_deps(
    world: FolderWorld, connection: sqlite3.Connection, counter: Counter
) -> UndoDeps:
    """Give the counted stores an undo writes, and the world's undoer and compensator.

    The chat takes its stores from here too.
    """
    blobs = CountedBlobs(
        FileBlobStore(world.folder / "blobs", world.clock, MOST_BLOB_BYTES), counter
    )
    undoer = BuiltinUndoer(work_folder((world.folder / "work").resolve()), blobs)
    return UndoDeps(
        log=CountedLog(
            SqliteEventLog(connection, UPCASTERS, MOST_RECORD_BYTES), counter
        ),
        ledger=CountedLedger(
            SqliteEffectLedger(connection, world.clock, MOST_RECORD_BYTES), counter
        ),
        blobs=blobs,
        clock=world.clock,
        undoer=undoer,
        compensator=CountedCompensator(_Unbooking(world), counter),
    )


def run_undo(world: FolderWorld, kills: Sequence[Point] = ()) -> bool:
    """Run the undo command once, as you would, and say if it reached its end.

    It shows the plan of the session's every run, and you say yes. It ends
    early at the first kill.
    """
    world.processes += 1
    try:
        asyncio.run(_undo_process(world, FaultHook(world.passed, kills)))
    except Killed:
        return False
    return True


async def _undo_process(world: FolderWorld, hook: FaultHook) -> None:
    connection = open_database(world.folder / "state.db", STORE_TIMEOUT_S)
    assert not isinstance(connection, Failure), connection
    try:
        deps = _undo_deps(world, connection, Counter(hook=hook))
        shown = await undo_offered(SESSION, FIRST_RUN, deps)
        if isinstance(shown, Failure):
            # A kill can leave the booking with no undo: its result, and
            # the call it named, were lost with the process.
            assert shown.kind == "invalid_input", shown
            return
        ended = await undone_at_yes(SESSION, shown, deps)
        assert isinstance(ended, str), ended
    finally:
        connection.close()


def _no_line(line: str) -> None:
    # The checker reads the store and the world, not the lines shown.
    del line


def is_quiet(world: FolderWorld) -> bool:
    """Say whether no message, reply, run or undo you said yes to is left open."""
    return nothing_left(world.saved())


def nothing_left(saved: Saved) -> bool:
    """Say whether the store holds no message, reply, run or undo left open.

    A row whose own place is the Mac waits for the app's receipt, which no
    world here gives, so it is not the service's work left.
    """
    pending = [row for row in saved.inbox if row.routed is None]
    due = [
        row
        for row in saved.outbox
        if row.state in ("pending", "sending") and row.out.place != "mac"
    ]
    open_runs = sum(
        1 if e.type == "run_started" else -1
        for events in saved.events.values()
        for e in events
        if e.type in ("run_started", "run_end")
    )
    # Each undo you said yes to ends with one `effects_undone`.
    open_undos = sum(
        1 if e.type == "undo_planned" else -1
        for events in saved.events.values()
        for e in events
        if e.type in ("undo_planned", "effects_undone")
    )
    # One whose time to tell has not come may wait past the end.
    untold = [
        found
        for found in saved.findings
        if found.due_at is not None and not (found.told_at or found.dropped_at)
    ]
    settled = not pending and not due and not untold
    return settled and open_runs == 0 and open_undos == 0


def played(scenario: ClassScenario, kills: Sequence[Point] = ()) -> FolderWorld:
    """Run processes until the world is quiet, killing at each point of `kills`.

    A scenario you undo after runs the undo command once the world is
    quiet, again while a kill takes your yes before it is saved, then the
    chat until it is quiet once more.
    """
    world = new_world(scenario)
    _until_quiet(world, kills)
    if scenario.undoes and is_quiet(world):
        _undone(world, kills)
        _until_quiet(world, kills)
    return world


def _undone(world: FolderWorld, kills: Sequence[Point]) -> None:
    # While a kill takes your yes before it is saved, you undo again. Once
    # it is saved, the chat carries the undo on.
    for _ in range(MOST_PROCESSES):
        ended = run_undo(world, kills)
        if ended or _of_type(world, "undo_planned"):
            return


def _of_type(world: FolderWorld, kind: str) -> list[Event]:
    return [
        event
        for events in world.saved().events.values()
        for event in events
        if event.type == kind
    ]


def _until_quiet(world: FolderWorld, kills: Sequence[Point]) -> None:
    for _ in range(MOST_PROCESSES):
        if world.processes and is_quiet(world):
            return
        run_process(world, kills)
