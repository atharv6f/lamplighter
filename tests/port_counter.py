"""Wraps every port the chat and the service use, so a test can act at any one call.

Each call is numbered from 1 across all ports. A hook runs just before the
call and just after it has taken effect. The kill tests raise there, and
the arrival sweeps make a message or a stop arrive there.
"""

from collections.abc import (
    AsyncGenerator,
    Awaitable,
    Callable,
    Collection,
    Mapping,
    Sequence,
)
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, cast

from lamplighter.ports import (
    Accepted,
    ActChange,
    Action,
    ActStore,
    Anchor,
    AnchoredKeys,
    Begun,
    BlobHandle,
    BlobStore,
    Capabilities,
    ChangeSet,
    Channel,
    Check,
    CheckRef,
    CheckVerdict,
    Command,
    Compensated,
    Compensator,
    ConfigStore,
    Conversations,
    CursorMark,
    DeliveryReceipt,
    Effect,
    EffectLedger,
    EffectResult,
    EnrolledKey,
    Entry,
    Event,
    EventLog,
    ExecResult,
    Executor,
    Failure,
    Finding,
    FindingStore,
    FolderRow,
    FolderStore,
    FoundInRun,
    FoundName,
    FoundText,
    Inbound,
    Inbox,
    InboxEntry,
    JobLedger,
    JobPut,
    JobResult,
    JobSkip,
    JobStore,
    JsonObject,
    KeyFile,
    MailMark,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    NewEvent,
    OccurrenceRow,
    OccurrenceState,
    OperationEnd,
    OperationRow,
    OperationStore,
    Outbound,
    Outbox,
    OutboxRow,
    Outcome,
    Plan,
    ProofCheck,
    PutBack,
    PutOffRow,
    PutOffStore,
    RolloutLedger,
    RolloutRow,
    RowsQuery,
    SavedAct,
    SavedFinding,
    SavedJob,
    SavedMailMark,
    SentRow,
    ServerQuestion,
    SessionInfo,
    SessionSearch,
    SessionState,
    Snapshot,
    Span,
    Standing,
    TestJob,
    TestReport,
    TestRules,
    TestRunner,
    ToolEntry,
    ToolProvider,
    ToolResult,
    TraceCursor,
    TracePlace,
    TraceSink,
    TreeEntry,
    Undoer,
    WakeAnswer,
    Workspace,
    WorkspaceHandle,
    WorkspaceInfo,
    WorkspaceRequest,
)
from lamplighter.ports.owner_records import KeyAnchor

type When = Literal["before", "after"]
type Hook = Callable[[int, When, str], Awaitable[None]]
# The hook of a call that does not wait, such as an executor's `kill_all`.
type HookAtOnce = Callable[[int, When, str], None]


async def no_hook(number: int, when: When, name: str) -> None:
    del number, when, name


def no_hook_at_once(number: int, when: When, name: str) -> None:
    del number, when, name


# The stores, whose every call may answer with a failure.
STORES = ("log.", "inbox.", "outbox.", "effects.", "blobs.", "conversations.")
STORE_FAILURE = Failure(
    kind="unavailable", effect="none", message="The drive is gone.", source="t"
)


@dataclass
class Counter:
    """Numbers every call and runs the hook around it.

    With `fail_at`, the store call of that number answers with a failure
    and does nothing, as a store that is gone for a moment would. So does
    each call that `fails` says yes to by its name, which only a store's is.
    """

    hook: Hook = no_hook
    hook_at_once: HookAtOnce = no_hook_at_once
    names: list[str] = field(default_factory=list[str])
    fail_at: int | None = None
    fails: Callable[[str], bool] = lambda name: False

    @property
    def calls(self) -> int:
        return len(self.names)

    async def around[T](self, name: str, call: Callable[[], Awaitable[T]]) -> T:
        self.names.append(name)
        number = len(self.names)
        await self.hook(number, "before", name)
        if (number == self.fail_at and name.startswith(STORES)) or self.fails(name):
            # Every store call returns its value or a Failure.
            return cast(T, STORE_FAILURE)
        result = await call()
        await self.hook(number, "after", name)
        return result

    def around_at_once[T](self, name: str, call: Callable[[], T]) -> T:
        """Count a call that does not wait, as `around` counts one that does."""
        self.names.append(name)
        number = len(self.names)
        self.hook_at_once(number, "before", name)
        result = call()
        self.hook_at_once(number, "after", name)
        return result


class CountedLog:
    def __init__(self, inner: EventLog, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        name = "log.append " + ",".join(event.type for event in events)
        return await self.counter.around(
            name, lambda: self.inner.append(session_id, events, expected_seq)
        )

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        return await self.counter.around(
            "log.read", lambda: self.inner.read(session_id, after_seq)
        )

    async def sessions(
        self, state: SessionState | None
    ) -> tuple[SessionInfo, ...] | Failure:
        return await self.counter.around(
            "log.sessions", lambda: self.inner.sessions(state)
        )

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        return await self.counter.around(
            "log.tail", lambda: self.inner.tail(after_pos, limit)
        )

    async def head(self) -> int | Failure:
        return await self.counter.around("log.head", self.inner.head)

    async def session_of_run(self, run_id: str) -> str | None | Failure:
        return await self.counter.around(
            "log.session_of_run", lambda: self.inner.session_of_run(run_id)
        )


class CountedInbox:
    def __init__(self, inner: Inbox, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def accept(self, inbound: Inbound) -> Accepted | Failure:
        return await self.counter.around(
            f"inbox.accept {inbound.native_id}", lambda: self.inner.accept(inbound)
        )

    async def pending(self) -> tuple[InboxEntry, ...] | Failure:
        return await self.counter.around("inbox.pending", self.inner.pending)

    async def mark_routed(
        self, inbox_id: int, session_id: str, seq: int
    ) -> None | Failure:
        return await self.counter.around(
            "inbox.mark_routed",
            lambda: self.inner.mark_routed(inbox_id, session_id, seq),
        )

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        return await self.counter.around(
            "inbox.session_of", lambda: self.inner.session_of(channel, native_id)
        )


class CountedConversations:
    def __init__(self, inner: Conversations, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def current(self, channel: str, conversation: str) -> str | None | Failure:
        return await self.counter.around(
            "conversations.current",
            lambda: self.inner.current(channel, conversation),
        )

    async def set_current(
        self, channel: str, conversation: str, session_id: str
    ) -> None | Failure:
        return await self.counter.around(
            "conversations.set_current",
            lambda: self.inner.set_current(channel, conversation, session_id),
        )


class CountedOutbox:
    def __init__(self, inner: Outbox, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def enqueue(self, out: Outbound) -> None | Failure:
        return await self.counter.around(
            "outbox.enqueue", lambda: self.inner.enqueue(out)
        )

    async def due(self) -> tuple[Outbound, ...] | Failure:
        return await self.counter.around("outbox.due", self.inner.due)

    async def start_send(self, out_id: str) -> None | Failure:
        return await self.counter.around(
            "outbox.start_send", lambda: self.inner.start_send(out_id)
        )

    async def mark_sent(self, out_id: str, receipt: DeliveryReceipt) -> None | Failure:
        return await self.counter.around(
            "outbox.mark_sent", lambda: self.inner.mark_sent(out_id, receipt)
        )

    async def mark_failed(self, out_id: str, failure: Failure) -> None | Failure:
        return await self.counter.around(
            "outbox.mark_failed", lambda: self.inner.mark_failed(out_id, failure)
        )

    async def give_up(self, out_id: str, reason: str) -> None | Failure:
        return await self.counter.around(
            "outbox.give_up", lambda: self.inner.give_up(out_id, reason)
        )

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        return await self.counter.around(
            "outbox.session_of", lambda: self.inner.session_of(channel, native_id)
        )

    async def session_of_approval(self, approval_id: str) -> str | None | Failure:
        return await self.counter.around(
            "outbox.session_of_approval",
            lambda: self.inner.session_of_approval(approval_id),
        )

    async def rows_of(self, session_id: str) -> tuple[OutboxRow, ...] | Failure:
        return await self.counter.around(
            "outbox.rows_of", lambda: self.inner.rows_of(session_id)
        )

    async def row(self, out_id: str) -> OutboxRow | None | Failure:
        return await self.counter.around("outbox.row", lambda: self.inner.row(out_id))

    async def sent_between(self, start: str, end: str) -> tuple[SentRow, ...] | Failure:
        return await self.counter.around(
            "outbox.sent_between", lambda: self.inner.sent_between(start, end)
        )


class CountedModel:
    """Counts one call per stream: before its first event, after its last."""

    def __init__(self, inner: ModelClient, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    @property
    def profile(self) -> ModelProfile:
        return self.inner.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        self.counter.names.append("model.stream")
        number = self.counter.calls
        await self.counter.hook(number, "before", "model.stream")
        async for event in self.inner.stream(request):
            yield event
        await self.counter.hook(number, "after", "model.stream")

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self.inner.count_tokens(request)


class CountedTools:
    def __init__(self, inner: ToolProvider, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return self.inner.list_tools()

    def target(self, name: str, arguments: JsonObject) -> str:
        return self.inner.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        return await self.counter.around(
            f"tools.call {name}", lambda: self.inner.call(name, arguments, confirmed)
        )

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        return await self.counter.around(
            f"tools.plan {name}", lambda: self.inner.plan(name, arguments)
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        return await self.counter.around(
            f"tools.apply {name}",
            lambda: self.inner.apply(name, arguments, plan, confirmed),
        )

    async def check(self, probe: JsonObject) -> bool | None:
        return await self.counter.around("tools.check", lambda: self.inner.check(probe))


class CountedChannel:
    """Counts `ack`, `send` and `show_progress`. What arrives is not a call the
    process makes."""

    def __init__(self, inner: Channel, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    def receive(self) -> AsyncGenerator[Inbound]:
        return self.inner.receive()

    async def ack(self, native_id: str) -> None:
        await self.counter.around("channel.ack", lambda: self.inner.ack(native_id))

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        return await self.counter.around("channel.send", lambda: self.inner.send(out))

    @property
    def capabilities(self) -> Capabilities:
        return self.inner.capabilities

    async def show_progress(self, run_id: str, text: str) -> None:
        await self.counter.around(
            "channel.show_progress", lambda: self.inner.show_progress(run_id, text)
        )


class CountedLedger:
    def __init__(self, inner: EffectLedger, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def begin(
        self, action: Action, probe: JsonObject | None, undo: JsonObject | None
    ) -> Begun | Failure:
        return await self.counter.around(
            "effects.begin", lambda: self.inner.begin(action, probe, undo)
        )

    async def finish(self, effect_id: int, result: EffectResult) -> None | Failure:
        return await self.counter.around(
            f"effects.finish {result.outcome}",
            lambda: self.inner.finish(effect_id, result),
        )

    async def resolve(self, effect_id: int, outcome: Outcome) -> None | Failure:
        return await self.counter.around(
            "effects.resolve", lambda: self.inner.resolve(effect_id, outcome)
        )

    async def mark_undone(self, effect_id: int, by: int) -> None | Failure:
        return await self.counter.around(
            "effects.mark_undone", lambda: self.inner.mark_undone(effect_id, by)
        )

    async def unresolved(self) -> tuple[Effect, ...] | Failure:
        return await self.counter.around("effects.unresolved", self.inner.unresolved)

    async def effects_of(self, session_id: str) -> tuple[Effect, ...] | Failure:
        return await self.counter.around(
            "effects.effects_of", lambda: self.inner.effects_of(session_id)
        )

    async def effect(self, effect_id: int) -> Effect | None | Failure:
        return await self.counter.around(
            "effects.effect", lambda: self.inner.effect(effect_id)
        )

    async def went_out(
        self, before: int | None, limit: int
    ) -> tuple[Effect, ...] | Failure:
        return await self.counter.around(
            "effects.went_out", lambda: self.inner.went_out(before, limit)
        )


class CountedBlobs:
    def __init__(self, inner: BlobStore, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
        return await self.counter.around(
            "blobs.put", lambda: self.inner.put(data, media_type)
        )

    async def get(self, handle: BlobHandle) -> bytes | Failure:
        return await self.counter.around("blobs.get", lambda: self.inner.get(handle))

    async def exists(self, handle: BlobHandle) -> bool | Failure:
        return await self.counter.around(
            "blobs.exists", lambda: self.inner.exists(handle)
        )

    async def held_as(self, sha256: str) -> BlobHandle | None | Failure:
        return await self.counter.around(
            "blobs.held_as", lambda: self.inner.held_as(sha256)
        )

    async def renew(self, handle: BlobHandle) -> bool | Failure:
        return await self.counter.around(
            "blobs.renew", lambda: self.inner.renew(handle)
        )


class CountedCompensator:
    def __init__(self, inner: Compensator, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        return await self.counter.around(
            f"compensator.compensate {recipe.get('tool')}",
            lambda: self.inner.compensate(recipe),
        )


class CountedUndoer:
    def __init__(self, inner: Undoer, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def changes(self, effect: Effect) -> ChangeSet | Failure:
        return await self.counter.around(
            "undo.changes", lambda: self.inner.changes(effect)
        )

    async def now(self) -> dict[str, Entry] | Failure:
        return await self.counter.around("undo.now", self.inner.now)

    async def entry_of(self, path: str) -> Entry | None:
        return await self.counter.around(
            "undo.entry_of", lambda: self.inner.entry_of(path)
        )

    async def put_back(
        self, path: str, after: Entry | None, before: Entry | None
    ) -> PutBack | Failure:
        return await self.counter.around(
            "undo.put_back", lambda: self.inner.put_back(path, after, before)
        )


class CountedExecutor:
    def __init__(self, inner: Executor, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def run(self, command: Command) -> ExecResult | Failure:
        return await self.counter.around(
            "executor.run", lambda: self.inner.run(command)
        )

    def wall(self) -> JsonObject:
        return self.inner.wall()

    def kill_all(self) -> None:
        self.counter.around_at_once("executor.kill_all", self.inner.kill_all)


class CountedSink:
    def __init__(self, inner: TraceSink, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    @property
    def leaves_this_mac(self) -> bool:
        return self.inner.leaves_this_mac

    async def export(self, spans: Sequence[Span], place: TracePlace) -> Failure | None:
        return await self.counter.around(
            "trace.export", lambda: self.inner.export(spans, place)
        )

    async def clear_other_places(
        self, trace_ids: Sequence[str], place: TracePlace
    ) -> Failure | None:
        return await self.counter.around(
            "trace.clear_other_places",
            lambda: self.inner.clear_other_places(trace_ids, place),
        )

    async def forget(self, chat_id: str) -> Failure | None:
        return await self.counter.around(
            "trace.forget", lambda: self.inner.forget(chat_id)
        )


class CountedCursor:
    def __init__(self, inner: TraceCursor, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def read(self) -> CursorMark | Failure:
        return await self.counter.around("cursor.read", self.inner.read)

    async def move(self, seen: CursorMark, to: int) -> bool | Failure:
        return await self.counter.around(
            "cursor.move", lambda: self.inner.move(seen, to)
        )

    async def reset(self) -> Failure | None:
        return await self.counter.around("cursor.reset", self.inner.reset)


class CountedJobs:
    def __init__(self, inner: JobLedger, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def horizons(self) -> Mapping[str, str] | Failure:
        return await self.counter.around("jobs.horizons", self.inner.horizons)

    async def newest_due(self) -> Mapping[str, str] | Failure:
        return await self.counter.around("jobs.newest_due", self.inner.newest_due)

    async def record_tick(
        self,
        rows: Sequence[OccurrenceRow],
        horizons: Mapping[str, str],
        removed: Sequence[str],
        marks: Sequence[SavedMailMark] = (),
    ) -> None | Failure:
        # A tick with no job in force writes nothing, so a kill on either
        # side of it leaves what a kill after the write before it leaves.
        # It is counted as a read, or every quiet tick would be two more kills.
        idle = not rows and not horizons and not removed and not marks
        return await self.counter.around(
            "jobs.idle_tick" if idle else "jobs.record_tick",
            lambda: self.inner.record_tick(rows, horizons, removed, marks),
        )

    async def mail_marks(self) -> Mapping[tuple[str, str], MailMark] | Failure:
        return await self.counter.around("jobs.mail_marks", self.inner.mail_marks)

    async def unsettled(self) -> tuple[OccurrenceRow, ...] | Failure:
        return await self.counter.around("jobs.unsettled", self.inner.unsettled)

    async def move(
        self, key: str, state: OccurrenceState, reason: str | None, at: str
    ) -> None | Failure:
        return await self.counter.around(
            f"jobs.move {state}", lambda: self.inner.move(key, state, reason, at)
        )

    async def rows(self, since: str, limit: int) -> tuple[OccurrenceRow, ...] | Failure:
        return await self.counter.around(
            "jobs.rows", lambda: self.inner.rows(since, limit)
        )

    async def page(self, query: RowsQuery) -> tuple[OccurrenceRow, ...] | Failure:
        return await self.counter.around("jobs.page", lambda: self.inner.page(query))

    async def count(self) -> int | Failure:
        return await self.counter.around("jobs.count", self.inner.count)

    async def due_between(
        self, start: str, end: str
    ) -> tuple[OccurrenceRow, ...] | Failure:
        return await self.counter.around(
            "jobs.due_between", lambda: self.inner.due_between(start, end)
        )

    async def ended_between(
        self, start: str, end: str
    ) -> tuple[OccurrenceRow, ...] | Failure:
        return await self.counter.around(
            "jobs.ended_between", lambda: self.inner.ended_between(start, end)
        )

    async def of_session(self, session_id: str) -> OccurrenceRow | None | Failure:
        return await self.counter.around(
            "jobs.of_session", lambda: self.inner.of_session(session_id)
        )

    async def newest_ok(self, job_id: str) -> OccurrenceRow | None | Failure:
        return await self.counter.around(
            "jobs.newest_ok", lambda: self.inner.newest_ok(job_id)
        )

    async def skips(self) -> tuple[JobSkip, ...] | Failure:
        return await self.counter.around("jobs.skips", self.inner.skips)


class CountedJobStore:
    def __init__(self, inner: JobStore, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def all(self) -> tuple[SavedJob, ...] | Failure:
        return await self.counter.around("saved_jobs.all", self.inner.all)

    async def put(self, put: JobPut, at: str) -> None | Failure:
        return await self.counter.around(
            "saved_jobs.put", lambda: self.inner.put(put, at)
        )

    async def stand(self, job_id: str, standing: Standing) -> None | Failure:
        return await self.counter.around(
            "saved_jobs.stand", lambda: self.inner.stand(job_id, standing)
        )

    async def keep_here(self, job_id: str, claimed_at: str) -> None | Failure:
        return await self.counter.around(
            "saved_jobs.keep_here", lambda: self.inner.keep_here(job_id, claimed_at)
        )

    async def used_ids(self) -> frozenset[str] | Failure:
        return await self.counter.around("saved_jobs.used_ids", self.inner.used_ids)


class CountedFindingStore:
    def __init__(self, inner: FindingStore, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def save(self, findings: Sequence[Finding]) -> None | Failure:
        return await self.counter.around(
            "findings.save", lambda: self.inner.save(findings)
        )

    async def waiting(self) -> tuple[SavedFinding, ...] | Failure:
        return await self.counter.around("findings.waiting", self.inner.waiting)

    async def of_job(
        self, job_id: str, limit: int
    ) -> tuple[SavedFinding, ...] | Failure:
        return await self.counter.around(
            "findings.of_job", lambda: self.inner.of_job(job_id, limit)
        )

    async def make_due(
        self, ids: Collection[str], at: str, counted: bool
    ) -> None | Failure:
        return await self.counter.around(
            "findings.make_due", lambda: self.inner.make_due(ids, at, counted)
        )

    async def mark_told(self, ids: Collection[str], at: str) -> None | Failure:
        return await self.counter.around(
            "findings.mark_told", lambda: self.inner.mark_told(ids, at)
        )

    async def drop(self, ids: Collection[str], at: str) -> None | Failure:
        return await self.counter.around(
            "findings.drop", lambda: self.inner.drop(ids, at)
        )


class CountedCheck:
    # Both are reads, so no kill is planned at one. They are counted so a
    # process that has died dies at one too, before the check runs.
    def __init__(self, inner: Check, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def run(self, ref: CheckRef, result: JobResult) -> CheckVerdict:
        return await self.counter.around(
            "check.run", lambda: self.inner.run(ref, result)
        )

    async def wake(self, ref: CheckRef, job_id: str, due_at: str) -> WakeAnswer:
        return await self.counter.around(
            "check.wake", lambda: self.inner.wake(ref, job_id, due_at)
        )


class CountedWorkspace:
    # The reads are counted too, so a process that has died dies at one
    # before what follows it.
    def __init__(self, inner: Workspace, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def create(
        self, workspace_id: str, request: WorkspaceRequest, now: str
    ) -> WorkspaceHandle | Failure:
        return await self.counter.around(
            "workspace.create", lambda: self.inner.create(workspace_id, request, now)
        )

    async def diff(self, workspace_id: str, now: str) -> Snapshot | Failure:
        return await self.counter.around(
            "workspace.diff", lambda: self.inner.diff(workspace_id, now)
        )

    async def newest(self, workspace_id: str) -> Snapshot | None | Failure:
        return await self.counter.around(
            "workspace.newest", lambda: self.inner.newest(workspace_id)
        )

    async def base_entries(self, workspace_id: str) -> tuple[TreeEntry, ...] | Failure:
        return await self.counter.around(
            "workspace.base_entries", lambda: self.inner.base_entries(workspace_id)
        )

    async def export(
        self, workspace_id: str, commit: str, dest: str, rules: TestRules
    ) -> None | Failure:
        return await self.counter.around(
            "workspace.export",
            lambda: self.inner.export(workspace_id, commit, dest, rules),
        )

    async def discard(self, workspace_id: str) -> None | Failure:
        return await self.counter.around(
            "workspace.discard", lambda: self.inner.discard(workspace_id)
        )

    async def mark_tainted(self, workspace_id: str) -> None | Failure:
        return await self.counter.around(
            "workspace.mark_tainted", lambda: self.inner.mark_tainted(workspace_id)
        )

    async def mark_kept_here(self, workspace_id: str, at: str) -> None | Failure:
        return await self.counter.around(
            "workspace.mark_kept_here",
            lambda: self.inner.mark_kept_here(workspace_id, at),
        )

    async def send_out(
        self, workspace_id: str, said_at: str
    ) -> WorkspaceHandle | Failure:
        return await self.counter.around(
            "workspace.send_out", lambda: self.inner.send_out(workspace_id, said_at)
        )

    async def workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        return await self.counter.around("workspace.workspaces", self.inner.workspaces)

    async def end_processes(self, workspace_id: str) -> None | Failure:
        return await self.counter.around(
            "workspace.end_processes", lambda: self.inner.end_processes(workspace_id)
        )


class CountedTestRunner:
    def __init__(self, inner: TestRunner, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def run(self, job: TestJob) -> TestReport:
        return await self.counter.around("test_runner.run", lambda: self.inner.run(job))


class CountedActs:
    def __init__(self, inner: ActStore, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def save(self, act: SavedAct | None, change: ActChange) -> int | Failure:
        return await self.counter.around(
            "acts.save", lambda: self.inner.save(act, change)
        )

    async def note(self, act: SavedAct) -> int | Failure:
        return await self.counter.around("acts.note", lambda: self.inner.note(act))

    async def find(self, request_id: str) -> SavedAct | None | Failure:
        return await self.counter.around(
            "acts.find", lambda: self.inner.find(request_id)
        )

    async def drop_before(self, at: str) -> int | Failure:
        return await self.counter.around(
            "acts.drop_before", lambda: self.inner.drop_before(at)
        )


class CountedOperations:
    def __init__(self, inner: OperationStore, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def get(self, operation_id: str) -> OperationRow | None | Failure:
        return await self.counter.around(
            "operations.get", lambda: self.inner.get(operation_id)
        )

    async def all(self) -> tuple[OperationRow, ...] | Failure:
        return await self.counter.around("operations.all", self.inner.all)

    async def progress(
        self, operation_id: str, done: int | None, of: int | None, line: str | None
    ) -> None | Failure:
        return await self.counter.around(
            "operations.progress",
            lambda: self.inner.progress(operation_id, done, of, line),
        )

    async def end(self, operation_id: str, ending: OperationEnd) -> None | Failure:
        return await self.counter.around(
            "operations.end", lambda: self.inner.end(operation_id, ending)
        )

    async def fail_running(self, at: str) -> int | Failure:
        return await self.counter.around(
            "operations.fail_running", lambda: self.inner.fail_running(at)
        )

    async def drop_ended_before(self, at: str) -> int | Failure:
        return await self.counter.around(
            "operations.drop_ended_before", lambda: self.inner.drop_ended_before(at)
        )


class CountedFolders:
    # A read, counted so a process that has died dies at it too.
    def __init__(self, inner: FolderStore, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def all(self) -> tuple[FolderRow, ...] | Failure:
        return await self.counter.around("folders.all", self.inner.all)

    async def filed(self) -> Mapping[str, str] | Failure:
        return await self.counter.around("folders.filed", self.inner.filed)


class CountedPutOff:
    # A read, counted so a process that has died dies at it too.
    def __init__(self, inner: PutOffStore, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def after(self, now: str) -> tuple[PutOffRow, ...] | Failure:
        return await self.counter.around("put_off.after", lambda: self.inner.after(now))


class CountedSessionSearch:
    # A read, counted so a process that has died dies at it too.
    def __init__(self, inner: SessionSearch, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def names(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundName, ...] | Failure:
        return await self.counter.around(
            "search.names", lambda: self.inner.names(words, limit)
        )

    async def texts(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        return await self.counter.around(
            "search.texts", lambda: self.inner.texts(words, limit)
        )

    async def open_texts(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        return await self.counter.around(
            "search.open_texts", lambda: self.inner.open_texts(words, limit)
        )

    async def chats(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        return await self.counter.around(
            "search.chats", lambda: self.inner.chats(words, limit)
        )

    async def runs(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundInRun, ...] | Failure:
        return await self.counter.around(
            "search.runs", lambda: self.inner.runs(words, limit)
        )


class CountedProofs:
    # The check does not wait, so it is counted as a call that does not.
    def __init__(self, inner: ProofCheck, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    def signed(self, public_key: str, signature: str, text: str) -> bool:
        return self.counter.around_at_once(
            "proofs.signed", lambda: self.inner.signed(public_key, signature, text)
        )


class CountedAnchor:
    def __init__(self, inner: Anchor, counter: Counter) -> None:
        self.inner, self.counter = inner, counter
        self.kind: KeyAnchor = inner.kind

    async def read(self) -> AnchoredKeys:
        return await self.counter.around("anchor.read", self.inner.read)


class CountedKeyFile:
    def __init__(self, inner: KeyFile, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def read(self) -> tuple[EnrolledKey, ...] | Failure:
        return await self.counter.around("keys.read", self.inner.read)

    async def write(self, keys: tuple[EnrolledKey, ...]) -> Failure | None:
        return await self.counter.around("keys.write", lambda: self.inner.write(keys))


class CountedConfigs:
    def __init__(self, inner: ConfigStore, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def put(self, record: JsonObject) -> str | Failure:
        return await self.counter.around("config.put", lambda: self.inner.put(record))

    async def get(self, config_id: str) -> JsonObject | Failure:
        return await self.counter.around(
            "config.get", lambda: self.inner.get(config_id)
        )

    async def ids(self) -> Sequence[str] | Failure:
        return await self.counter.around("config.ids", self.inner.ids)

    async def remove_cut_writes(self, before: datetime) -> int | Failure:
        return await self.counter.around(
            "config.remove_cut_writes", lambda: self.inner.remove_cut_writes(before)
        )


class CountedRollout:
    def __init__(self, inner: RolloutLedger, counter: Counter) -> None:
        self.inner, self.counter = inner, counter

    async def append(self, row: RolloutRow) -> Failure | None:
        return await self.counter.around(
            "rollout.append", lambda: self.inner.append(row)
        )

    async def rows(self) -> Sequence[RolloutRow] | Failure:
        return await self.counter.around("rollout.rows", self.inner.rows)
