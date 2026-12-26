"""The process the replay kills: the loop on a real store, model and journaled world.

Run as `python -m tests.live.replay_child FOLDER REPORT KILL` from the
service clone, on the Mac. It builds the loop's parts as
`tests/live/test_loop.py` does, with the trial's hosted model and the
Keychain's key, and the made-up world of `replay_world.py`, whose four
tools are the only ones offered. It saves the
made-up requests one after another, each once the run before it has
ended, and carries the session on until it is idle. A process started
after a kill finds the requests already saved and carries on.

KILL is where the process sends `SIGKILL` to itself, the first time it
gets there:

- `stream:N`: as the N-th piece of the model's replies arrives.
- `model_response`: once an append that saves a model's reply returns.
- `tool`: once a change is in the world's journal, before the tool returns.
- `tool_result`: once an append that saves a tool's own result returns.
  A result the harness writes for a call, such as the one that says a
  call was cut off by the last kill, is not a tool's result and does not
  kill.
- `none`: never. This process carries the session on to the end.

Just before it dies, one line saying so goes to the report, with one
unbuffered `os.write`, as `tests/crash/child.py` writes its report. A
process that gets to the end says so with the reason each run ended, so
a run that failed, say on a key that was refused, is not taken for one
that finished.
"""

import asyncio
import dataclasses
import os
import signal
import sqlite3
import sys
from collections.abc import AsyncGenerator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import (
    FakeExecutor,
    FileBlobStore,
    KeychainSecrets,
    ScriptedChannel,
    SystemClock,
    SystemIds,
)
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.adapters.sqlite import (
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteInbox,
    SqliteOutbox,
    open_database,
)
from lamplighter.app.chat import Tooling, run_spec
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import build_models
from lamplighter.app.secrets import KEY_NAME
from lamplighter.core import (
    UPCASTERS,
    Deps,
    Observers,
    RunningSessions,
    RunSpec,
    Wake,
    drive,
    secret_shape,
)
from lamplighter.ports import (
    Clock,
    Event,
    EventLog,
    Failure,
    Inbound,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    NewEvent,
    Sender,
    SessionInfo,
    SessionState,
    ToolProvider,
    utc_text,
)
from tests.crash.child import Reporter
from tests.live.replay_world import JournaledTools
from tests.turn_parts_kit import same_parts

SESSION = "replay"
STORE = "store"
SETTINGS = REPO_ROOT / "trial.toml"
# Fifteen made-up requests, each needing two to four of the world's tools.
# Enough that the work outlasts every kill, as a real model may do a
# request in one or two replies, its calls side by side.
REQUESTS = (
    (
        "replay-1",
        "Use note to note the number 7. Then use put to set the text named "
        "shopping to: mint tea. Then say done.",
    ),
    (
        "replay-2",
        "Use put to set the text named meeting to: Tuesday at 10. Then use post "
        "to send 'The meeting is Tuesday at 10.' to team. Then say done.",
    ),
    (
        "replay-3",
        "Use note to note the number 3. Then use launch to launch kite. Then "
        "use post to send 'The kite is up.' to family. Then say done.",
    ),
    (
        "replay-4",
        "Use put to set the text named plants to: water the fern. Then use note "
        "to note the number 12. Then say done.",
    ),
    (
        "replay-5",
        "Use launch to launch balloon. Then use post to send 'The balloon is "
        "up.' to team. Then say done.",
    ),
    (
        "replay-6",
        "Use note to note the number 5. Then use put to set the text named "
        "books to: return two. Then use post to send 'Two books go back.' to "
        "family. Then say done.",
    ),
    (
        "replay-7",
        "Use put to set the text named bakery to: rye loaf. Then use launch to "
        "launch glider. Then say done.",
    ),
    (
        "replay-8",
        "Use note to note the number 21. Then use post to send 'Twenty one "
        "noted.' to team. Then say done.",
    ),
    (
        "replay-9",
        "Use launch to launch boat. Then use note to note the number 8. Then "
        "use put to set the text named harbour to: boat out. Then use post to "
        "send 'The boat is out.' to family. Then say done.",
    ),
    (
        "replay-10",
        "Use put to set the text named garden to: rake leaves. Then use post to "
        "send 'Leaves today.' to team. Then say done.",
    ),
    (
        "replay-11",
        "Use note to note the number 44. Then use launch to launch drone. Then "
        "say done.",
    ),
    (
        "replay-12",
        "Use put to set the text named dinner to: lentil soup. Then use note to "
        "note the number 2. Then use post to send 'Soup tonight.' to family. "
        "Then say done.",
    ),
    (
        "replay-13",
        "Use launch to launch lantern. Then use put to set the text named "
        "evening to: lantern lit. Then say done.",
    ),
    (
        "replay-14",
        "Use note to note the number 9. Then use post to send 'Nine noted.' to "
        "team. Then say done.",
    ),
    (
        "replay-15",
        "Use put to set the text named trip to: pack the tent. Then use launch "
        "to launch canoe. Then use post to send 'The canoe is out.' to family. "
        "Then say done.",
    ),
)
KINDS = ("model_response", "tool", "tool_result", "none")


@dataclass(frozen=True, slots=True)
class Kill:
    """Where a process dies: its kind, and for a stream kill, after how many pieces."""

    kind: str
    pieces: int = 0


def kill_of(text: str) -> Kill:
    """Read KILL from the command line. Raises ValueError for one not known."""
    if text.startswith("stream:"):
        pieces = int(text.removeprefix("stream:"))
        if pieces < 1:
            raise ValueError("a stream kill is after 1 piece or more")
        return Kill("stream", pieces)
    if text not in KINDS:
        raise ValueError(f"no kill is called {text}")
    return Kill(text)


class Dying:
    """Writes the kill to the report, then sends `SIGKILL` to this process."""

    def __init__(self, report: Reporter, kill: Kill) -> None:
        self._report = report
        self._kill = kill

    def now(self) -> None:
        """Die here, saying where."""
        self._report.say(op="killed", kind=self._kill.kind, pieces=self._kill.pieces)
        os.kill(os.getpid(), signal.SIGKILL)


class StreamKill:
    """A model that dies as its N-th piece comes. Satisfies ModelClient."""

    def __init__(self, inner: ModelClient, pieces: int, dying: Dying) -> None:
        self._inner = inner
        self._left = pieces
        self._dying = dying

    @property
    def profile(self) -> ModelProfile:
        """The real model's profile."""
        return self._inner.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        """Pass the real model's events on, and die at the N-th."""
        async for event in self._inner.stream(request):
            self._left -= 1
            if self._left == 0:
                self._dying.now()
            yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        """Count as the real model does."""
        return await self._inner.count_tokens(request)


class SavedKill:
    """An event log that dies once a batch holding an event of `kind` is saved.

    Satisfies EventLog. The real append returns first, so the batch is
    committed when the process dies. Only an event the harness did not
    write counts: the next process's first save is often the harness's
    result for the call the last kill cut off, and dying there would
    never kill after a tool's own result.
    """

    def __init__(self, inner: EventLog, kind: str, dying: Dying) -> None:
        self._inner = inner
        self._kind = kind
        self._dying = dying

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        """Save the batch, then die when it holds the kind."""
        saved = await self._inner.append(session_id, events, expected_seq)
        if isinstance(saved, Failure):
            return saved
        if any(e.type == self._kind and "harness" not in e.payload for e in events):
            self._dying.now()
        return saved

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        """Read as the real log does."""
        return await self._inner.read(session_id, after_seq)

    async def sessions(
        self, state: SessionState | None
    ) -> tuple[SessionInfo, ...] | Failure:
        """List as the real log does."""
        return await self._inner.sessions(state)

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        """Tail as the real log does."""
        return await self._inner.tail(after_pos, limit)

    async def head(self) -> int | Failure:
        """Give the head as the real log does."""
        return await self._inner.head()

    async def session_of_run(self, run_id: str) -> str | None | Failure:
        """Give the run's session as the real log does."""
        return await self._inner.session_of_run(run_id)


@dataclass(frozen=True, slots=True)
class Brain:
    """The trial's settings, and the models a process asks, by their names there."""

    config: Config
    models: Mapping[str, ModelClient]


def request(native_id: str, text: str, clock: Clock) -> Inbound:
    """One of the made-up requests, as typed now."""
    now = utc_text(clock.now())
    return Inbound(
        channel="terminal",
        native_id=native_id,
        conversation=SESSION,
        sender=Sender(id="local", verified=True),
        kind="message",
        text=text,
        sent_at=now,
        received_at=now,
    )


async def carry_on(
    folder: Path, kill: Kill, report: Reporter, brain: Brain, clock: Clock
) -> None:
    """Save each request in turn and carry the session on, until it is idle."""
    store = folder / STORE
    store.mkdir(mode=0o700, exist_ok=True)
    connection = open_database(store / "state.db", 5.0)
    if isinstance(connection, Failure):
        raise SystemExit(f"The store could not be opened: {connection.message}")
    dying = Dying(report, kill)
    tools = JournaledTools(
        folder, clock, dying.now if kill.kind == "tool" else _no_kill
    )
    spec = hosted(brain.config, tools)
    try:
        deps = _deps(store, connection, kill, dying, brain, tools, clock)
        for native_id, text in REQUESTS:
            saved = await deps.inbox.accept(request(native_id, text, clock))
            if isinstance(saved, Failure):
                raise SystemExit(f"The request could not be saved: {saved.message}")
            await _until_idle(deps, spec)
        ends = await _ends(deps.log)
    finally:
        connection.close()
    report.say(op="idle", ends=ends)


def _no_kill() -> None:
    pass


async def _until_idle(deps: Deps, spec: RunSpec) -> None:
    # No one types: the session runs what is saved, then the drive ends.
    wake = Wake()
    wake.end_input()
    ended = await drive(
        SESSION,
        deps,
        same_parts(spec, deps),
        ScriptedChannel([], deps.clock),
        wake,
        lambda: None,
        lambda _line: None,
    )
    if ended is not None:
        raise SystemExit(f"The session failed: {ended.message}")


async def _ends(log: EventLog) -> list[str]:
    # The reason each run of the session ended, in order.
    events = await log.read(SESSION, 0)
    if isinstance(events, Failure):
        raise SystemExit(f"The session could not be read: {events.message}")
    return [str(e.payload.get("reason")) for e in events if e.type == "run_end"]


def _deps(
    store: Path,
    connection: sqlite3.Connection,
    kill: Kill,
    dying: Dying,
    brain: Brain,
    tools: ToolProvider,
    clock: Clock,
) -> Deps:
    # The parts of `tests/live/test_loop.py`, each kill planted in its own.
    limits = brain.config.store
    limit = limits.max_record_bytes
    log: EventLog = SqliteEventLog(connection, UPCASTERS, limit)
    if kill.kind in ("model_response", "tool_result"):
        log = SavedKill(log, kill.kind, dying)
    models = dict(brain.models)
    if kill.kind == "stream":
        models = {name: StreamKill(m, kill.pieces, dying) for name, m in models.items()}
    return Deps(
        log=log,
        inbox=SqliteInbox(connection, limit),
        outbox=SqliteOutbox(connection, clock, limit),
        models=models,
        health={},
        tools=tools,
        ledger=SqliteEffectLedger(connection, clock, limit),
        blobs=FileBlobStore(store / "blobs", clock, limits.max_blob_bytes),
        memory=FileMemoryStore(store / "memory"),
        clock=clock,
        ids=SystemIds(),
        observers=Observers(),
        running=RunningSessions(),
        looks_secret=secret_shape,
    )


def hosted(config: Config, tools: ToolProvider) -> RunSpec:
    """The trial's spec on these tools, as a trial: code answers each question yes.

    Memory and sub-runs are turned off before the spec is built, so the
    model is offered these tools alone and the config id says so. A
    sub-run would also run commands, and the replay runs none.
    """
    alone = dataclasses.replace(
        config,
        memory=dataclasses.replace(config.memory, enabled=False),
        sub_runs=dataclasses.replace(config.sub_runs, offered=False),
    )
    executor = FakeExecutor(Path(alone.tools.work_dir), _no_command)
    spec = run_spec(alone, Tooling(tools, executor), code_revision(REPO_ROOT), False)
    return dataclasses.replace(spec, kind="trial")


def _no_command(_: object) -> Failure:
    raise AssertionError("the replay's tools run no command")


def main() -> None:
    """Carry the session on with the trial's hosted model, until killed or idle."""
    folder, report_path, kill_text = sys.argv[1:4]
    kill = kill_of(kill_text)
    config = load_config(SETTINGS)
    key = KeychainSecrets().get(KEY_NAME)
    if isinstance(key, Failure):
        raise SystemExit(f"The key could not be read: {key.kind}")
    clock = SystemClock()
    brain = Brain(config, build_models(config, key, clock).clients)
    report = Reporter(Path(report_path))
    asyncio.run(carry_on(Path(folder), kill, report, brain, clock))


if __name__ == "__main__":
    main()
