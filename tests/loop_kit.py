"""Builds the loop's ports on fakes, so each test of the loop starts the same way."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field

from lamplighter.adapters import (
    CountingIds,
    ScriptedBreak,
    ScriptedReply,
    ScriptedTool,
    ScriptedTools,
)
from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryEffectLedger,
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryJobLedger,
    InMemoryMemoryStore,
    InMemoryOutbox,
)
from lamplighter.core import (
    ArtifactParts,
    Deps,
    Observers,
    ProofsNow,
    RunningSessions,
    no_key,
    secret_shape,
)
from lamplighter.core.keep_here import never_kept_here
from lamplighter.core.mode_in_force import auto_mode
from lamplighter.core.none_coming import none_coming
from lamplighter.core.out_of_use import none_out_of_use
from lamplighter.core.sign_in_wait import SignInState, never_awaited
from lamplighter.ports import (
    ChangesMade,
    Clock,
    Event,
    EventLog,
    Failure,
    HealthCheck,
    Inbox,
    InboxEntry,
    JsonObject,
    ModelClient,
    ModelRequest,
    NameFinder,
    Outbound,
    Outbox,
    PlaceNames,
    ToolProvider,
    ToolResult,
    ToolSpec,
)
from lamplighter.ports.owner_records import PermissionMode
from tests.model_by_request import Choose
from tests.run_history import MAX_RECORD_BYTES, MODEL_NAME, SESSION, stop
from tests.stub_tools import StubTools
from tests.waiting_clock import JumpingClock

MAX_BLOB_BYTES = 64 * 1024 * 1024


@dataclass
class Loop:
    """One set of ports, kept by their real types so a test can look inside."""

    log: EventLog
    inbox: Inbox
    outbox: Outbox
    model: ModelClient
    tools: ToolProvider
    ledger: InMemoryEffectLedger
    blobs: InMemoryBlobStore
    memory: InMemoryMemoryStore
    clock: Clock
    ids: CountingIds
    running: RunningSessions
    observers: Observers = Observers()
    out_of_use: Callable[[], Awaitable[frozenset[str] | Failure]] = none_out_of_use
    default_mode: Callable[[], PermissionMode] = auto_mode
    # The run ledger, which only a link's jobs read: the loop itself runs
    # no job.
    jobs: InMemoryJobLedger = field(default_factory=InMemoryJobLedger)
    keep_here: Callable[[], bool] = never_kept_here
    coming: Callable[[], frozenset[str]] = none_coming
    sign_in_state: Callable[[str, str], Awaitable[SignInState]] = never_awaited
    health: Mapping[str, HealthCheck] = field(default_factory=dict[str, HealthCheck])
    # What a strong yes is taken with: as a service with no key, until a
    # test anchors one.
    proofs: Callable[[], ProofsNow] = no_key
    name_finder: NameFinder | None = None
    artifacts: ArtifactParts | None = None
    changes_made: ChangesMade | None = None
    place_names: PlaceNames | None = None

    @property
    def deps(self) -> Deps:
        return Deps(
            log=self.log,
            inbox=self.inbox,
            outbox=self.outbox,
            models={MODEL_NAME: self.model},
            health=self.health,
            tools=self.tools,
            ledger=self.ledger,
            blobs=self.blobs,
            memory=self.memory,
            clock=self.clock,
            ids=self.ids,
            observers=self.observers,
            running=self.running,
            looks_secret=secret_shape,
            out_of_use=self.out_of_use,
            default_mode=self.default_mode,
            keep_here=self.keep_here,
            coming=self.coming,
            sign_in_state=self.sign_in_state,
            proofs=self.proofs,
            name_finder=self.name_finder,
            artifacts=self.artifacts,
            changes_made=self.changes_made,
            place_names=self.place_names,
        )

    async def events(self, session_id: str) -> tuple[Event, ...]:
        read = await self.log.read(session_id, 0)
        assert not isinstance(read, Failure), read
        return read

    async def pending(self) -> tuple[InboxEntry, ...]:
        rows = await self.inbox.pending()
        assert not isinstance(rows, Failure), rows
        return rows

    async def due(self) -> tuple[Outbound, ...]:
        rows = await self.outbox.due()
        assert not isinstance(rows, Failure), rows
        return rows


def in_memory(
    model: ModelClient,
    clock: Clock | None = None,
    tools: ToolProvider | None = None,
) -> Loop:
    """Give the loop's ports in memory, with the stub tools unless told otherwise."""
    clock = clock or JumpingClock()
    return Loop(
        log=InMemoryEventLog({}, MAX_RECORD_BYTES),
        inbox=InMemoryInbox(MAX_RECORD_BYTES),
        outbox=InMemoryOutbox(clock, MAX_RECORD_BYTES),
        model=model,
        tools=tools or StubTools(clock),
        ledger=InMemoryEffectLedger(clock, MAX_RECORD_BYTES),
        blobs=InMemoryBlobStore(MAX_BLOB_BYTES),
        memory=InMemoryMemoryStore(),
        clock=clock,
        ids=CountingIds(),
        running=RunningSessions(),
    )


def in_order(*turns: ScriptedReply | ScriptedBreak) -> Choose:
    """Play the turns one per call, whatever the request, for tests with no kill."""
    played = iter(turns)

    def choose(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
        del request
        return next(played)

    return choose


NOTE_SPEC = ToolSpec(
    name="note",
    description="Note a number.",
    arguments_schema={"type": "object", "properties": {"n": {"type": "integer"}}},
)
TICK_SPEC = ToolSpec(
    name="tick",
    description="Count one more.",
    arguments_schema={"type": "object", "properties": {}},
)


def note_tools(clock: Clock, seconds: float = 0.0) -> ScriptedTools:
    """Give `note`, whose result depends only on its argument, and `tick`, whose
    result is new each time. With `seconds`, `note` takes that long on the clock.
    """
    ticks = [0]

    async def note(arguments: JsonObject) -> ToolResult:
        if seconds:
            await clock.sleep(seconds)
        return ToolResult(
            text=f"Noted {arguments.get('n')}.", is_error=False, effect="none"
        )

    async def tick(arguments: JsonObject) -> ToolResult:
        del arguments
        ticks[0] += 1
        return ToolResult(text=f"Tick {ticks[0]}.", is_error=False, effect="none")

    return ScriptedTools([ScriptedTool(NOTE_SPEC, note), ScriptedTool(TICK_SPEC, tick)])


async def stop_now(loop: Loop, native_id: str, session_id: str = SESSION) -> None:
    """Save a stop and raise its flag, in the order the intake does."""
    accepted = await loop.inbox.accept(stop(native_id, session_id))
    assert not isinstance(accepted, Failure), accepted
    loop.running.ask_stop(session_id)
