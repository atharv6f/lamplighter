"""The world of a service table run: a store folder, Telegram, the made-up tools, you.

Each process runs the whole service, `run_service`, on an event loop and a
clock of its own, and its clock starts where the last process's stopped.
Every port the service is built with is counted, and the hook kills the
process at a planned write: the loop stops, and every task of the process
is ended where it waits, so nothing it held in memory reaches the next
process. The store's connection is closed, as the operating system would
close it, and the store's lock must then be free, as it is after a kill.
You are part of the world: your message waits on Telegram before the
first process, and you type your answer to a question when the scenario
says you do.
"""

import asyncio
import dataclasses
import os
import shutil
import signal
import sqlite3
import tempfile
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from lamplighter.adapters import (
    CountingIds,
    MadeUpWorld,
    ScriptedBreak,
    ScriptedReply,
    WorldTools,
)
from lamplighter.adapters.file_trace_cursor import FileTraceCursor
from lamplighter.adapters.in_memory import InMemoryTraceSink
from lamplighter.adapters.socket_terminal import SOCKET_FILE, SocketTerminals
from lamplighter.adapters.sqlite import SqliteConversations, open_database
from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.app.config import Config
from lamplighter.app.main import stores_on
from lamplighter.app.owner import Owner, write_owner, zone_of
from lamplighter.app.service import ServiceParts, ServiceStores, run_service
from lamplighter.app.single_instance import lock_store
from lamplighter.core.policy import PolicySettings, Rule
from lamplighter.ports import (
    Failure,
    ModelRequest,
    Outbound,
    Secret,
    session_id_for,
)
from tests.crash_table.world import ASKED_TEXT, ClassScenario, nothing_left
from tests.fake_bot_api import OWNER_ID, MadeUpToken
from tests.faults.hook import FaultHook, Passed, Point
from tests.invariants import Saved, Seen, SeenRequest
from tests.kill_kit import Killed, answers
from tests.lying_tools import Lie, LyingTools
from tests.model_by_request import ModelByRequest, model_set
from tests.model_samples import PROFILE
from tests.port_counter import (
    CountedBlobs,
    CountedConversations,
    CountedCursor,
    CountedInbox,
    CountedLedger,
    CountedLog,
    CountedModel,
    CountedOutbox,
    CountedSink,
    CountedTools,
    Counter,
)
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import PID, REVISION, ZONE, service_config
from tests.service_table.counted_telegram import CountedTelegram, sending
from tests.sim_bot_api import SimBotApi, Update
from tests.store_reading import read_saved
from tests.tooling_kit import tooling_for
from tests.waiting_clock import JumpingClock

STORE_TIMEOUT_S = 5.0
APPROVAL_MINUTES = 30
# Past the time a question stays open.
LATER_S = APPROVAL_MINUTES * 60 + 1
# How often, on the clock, the world looks whether all is done, and how
# long a process may take before it is stopped politely all the same.
LOOK_S = 60.0
DEADLINE_S = 3 * 3600.0
# The time from one process's end to the next start. Safe mode trips at
# three starts within ten minutes, and a process killed in its first ten
# minutes leaves its start in the count, so starts this far apart test a
# restart, not safe mode.
RESTART_S = 11 * 60.0
# More processes than any run needs after its kills.
MOST_PROCESSES = 6
# More waits than any task of a killed process has left to end.
MOST_ENDS = 1_000
CURSOR_TARGET = "made-up-phoenix"


@dataclass
class ServiceWorld:
    """What outlives every process of one run.

    `clock` is the running process's clock, or the last one's once it
    has ended: each process's clock starts where the last one's stopped.
    `answered` says you have typed your answer to the question.
    """

    root: Path
    config: Config
    scenario: ClassScenario
    api: SimBotApi = field(default_factory=SimBotApi)
    made: MadeUpWorld = field(default_factory=MadeUpWorld)
    sink: InMemoryTraceSink = field(default_factory=InMemoryTraceSink)
    ids: CountingIds = field(default_factory=CountingIds)
    lie: Lie = field(default_factory=Lie)
    clock: JumpingClock = field(default_factory=JumpingClock)
    shown: list[Outbound] = field(default_factory=list[Outbound])
    requests: list[ModelRequest] = field(default_factory=list[ModelRequest])
    passed: list[Passed] = field(default_factory=list[Passed])
    answered: bool = False
    processes: int = 0

    @property
    def store(self) -> Path:
        """Give the store's folder."""
        return Path(self.config.store.dir)

    @property
    def session(self) -> str:
        """Give the session your first message starts."""
        return session_id_for("telegram", native_id(self.api.updates[0]))

    def now(self) -> datetime:
        """Give the time of day on the world's clock."""
        return self.clock.now()

    def seen(self) -> Seen:
        """Give what the outside saw."""
        stays = PROFILE.stays_on_mac
        return Seen(
            given=tuple(("telegram", native_id(u)) for u in self.api.updates),
            shown=tuple(self.shown),
            starts=tuple(self.made.started),
            changes=tuple(self.made.changed),
            requests=tuple(SeenRequest(self.session, stays, r) for r in self.requests),
        )

    def saved(self) -> Saved:
        """Give what the store holds."""
        return read_saved(self.store)


def native_id(update: Update) -> str:
    """Give the id the service gives an update, as Telegram's adapter makes it."""
    message = update.body["message"]
    return f"m:{message['chat']['id']}:{message['message_id']}"


def is_done(world: ServiceWorld) -> bool:
    """Say whether every update is taken and nothing is left to do with it."""
    saved = world.saved()
    taken = {row.inbound.native_id for row in saved.inbox}
    given = {native_id(update) for update in world.api.updates}
    return given <= taken and nothing_left(saved)


def new_world(scenario: ClassScenario) -> ServiceWorld:
    """Give a world with an empty store, paired with you, and your message waiting.

    The folder is in /tmp, since the socket's path must be short.
    """
    root = Path(os.path.realpath(tempfile.mkdtemp(prefix="ll", dir="/tmp")))
    config = service_config(root)
    config = dataclasses.replace(config, policy=_policy(scenario))
    world = ServiceWorld(root=root, config=config, scenario=scenario)
    world.store.mkdir(mode=0o700, parents=True)
    assert write_owner(world.store, Owner(OWNER_ID, ZONE)) is None
    world.api.on_sent = lambda body: _taken(world, body)
    world.api.message(scenario.message, world.now())
    return world


def _policy(scenario: ClassScenario) -> PolicySettings:
    # One rule, for the scenario's tool alone: it asks when the scenario does.
    verdict = "ask" if scenario.asks else "allow"
    rule = Rule(f"{verdict}_{scenario.tool}", verdict, tool=scenario.tool)
    return PolicySettings(approval_minutes=APPROVAL_MINUTES, rules=(rule,))


def _taken(world: ServiceWorld, body: dict[str, Any]) -> None:
    # Telegram has taken a message: you see it, and answer it if it asks.
    row = sending()
    if row is not None:
        world.shown.append(row)
    _answer(world, body)


def _answer(world: ServiceWorld, body: dict[str, Any]) -> None:
    # You type your answer the first time the question shows, at once or,
    # for a late yes, after it has closed. A question shown again after a
    # kill gets no second answer.
    answer = world.scenario.answer
    if answer is None or world.answered or ASKED_TEXT not in body["text"]:
        return
    world.answered = True
    late = world.scenario.variant == "asked, late yes"
    world.api.message(answer, world.now() + timedelta(seconds=LATER_S if late else 0))


def remove(world: ServiceWorld) -> None:
    """Delete the world's folders."""
    shutil.rmtree(world.root)


def played(scenario: ClassScenario, kills: Sequence[Point] = ()) -> ServiceWorld:
    """Run processes until every update is done, killing at each point of `kills`."""
    world = new_world(scenario)
    try:
        for _ in range(MOST_PROCESSES):
            run_process(world, kills)
            if is_done(world):
                break
    except BaseException:
        remove(world)
        raise
    return world


def run_process(world: ServiceWorld, kills: Sequence[Point] = ()) -> None:
    """Run one process of the service on the world, to its polite stop or its kill."""
    clock = JumpingClock()
    clock.seconds = world.clock.seconds + (RESTART_S if world.processes else 0)
    world.clock = clock
    world.processes += 1
    loop = asyncio.new_event_loop()
    hook = FaultHook(world.passed, kills, die=_frozen(loop))
    tracked = _Tracked()
    parts = _parts(world, clock, Counter(hook=hook), tracked, lambda: not hook.dead)
    try:
        ended = loop.run_until_complete(_process(world, clock, parts))
        assert ended == 0, f"the service ended with exit code {ended}"
        _end_what_is_left(loop)
    except RuntimeError:
        if not hook.dead:
            raise
        _end_where_waiting(loop)
        tracked.close()
    finally:
        # Nothing a tool left running reaches the world once it has ended.
        tracked.gone()
        loop.close()
    _check_unlocked(world.store)


def _frozen(loop: asyncio.AbstractEventLoop) -> Callable[[], Coroutine[Any, Any, None]]:
    # The kill. The loop stops after the steps already due in this turn of
    # it, and each of those dies at its next port call or Telegram call,
    # this one at once.
    async def die() -> None:
        loop.stop()
        await loop.create_future()

    return die


async def _process(
    world: ServiceWorld, clock: JumpingClock, parts: ServiceParts
) -> int:
    watcher = asyncio.ensure_future(_stop_when_done(world, clock))
    try:
        return await run_service(world.config, parts)
    finally:
        watcher.cancel()


async def _stop_when_done(world: ServiceWorld, clock: JumpingClock) -> None:
    # Stops the service politely, as launchd does, once all is done or the
    # deadline has passed. It first waits, so the service has its handler.
    began = clock.monotonic()
    while True:
        await clock.sleep(LOOK_S)
        if is_done(world) or clock.monotonic() - began >= DEADLINE_S:
            break
    signal.raise_signal(signal.SIGTERM)


def _end_what_is_left(loop: asyncio.AbstractEventLoop) -> None:
    # After a polite stop, the clock's own task may still wait.
    left = asyncio.all_tasks(loop)
    for task in left:
        task.cancel()
    loop.run_until_complete(asyncio.gather(*left, return_exceptions=True))
    loop.run_until_complete(loop.shutdown_asyncgens())


def _end_where_waiting(loop: asyncio.AbstractEventLoop) -> None:
    # Each task of a killed process ends where it waits. `Killed` is thrown
    # in at each wait it reaches on its way out, so code in a `finally` or
    # an `__aexit__` runs only up to its first wait, and any port it calls
    # dies at the hook. The dead loop is made the running one meanwhile, so
    # a wait in that code is a wait on the dead loop, which `Killed` meets,
    # and a task it starts is ended too, before it takes a step. asyncio
    # has no public way to make a loop the running one but running it.
    loop.set_exception_handler(lambda loop, context: None)
    asyncio.events._set_running_loop(loop)  # pyright: ignore[reportPrivateUsage]
    try:
        ended: set[asyncio.Task[Any]] = set()
        while waiting := asyncio.all_tasks(loop) - ended:
            for task in waiting:
                ended.add(task)
                # In the task's own context, as each of its steps runs.
                task.get_context().run(_end, task.get_coro())
        # An async generator a task left at a `yield` is not on any task's
        # way out, and the loop would end it later by running it. asyncio
        # offers no way to end one without running the loop, so its own
        # record of them is read.
        for generator in list(vars(loop)["_asyncgens"]):
            _end(generator.athrow(Killed()))
    finally:
        asyncio.events._set_running_loop(None)  # pyright: ignore[reportPrivateUsage]


def _end(work: Any) -> None:
    # Only `Killed` coming out is an end. Anything else, a return too, is
    # code that went on as if the process were alive.
    for _ in range(MOST_ENDS):
        try:
            work.throw(Killed())
        except Killed:
            return
    raise AssertionError(f"{work} did not end when its process was killed.")


@dataclass
class _Tracked:
    # The files a process opened that the operating system closes at a kill.
    connections: list[sqlite3.Connection] = field(
        default_factory=list[sqlite3.Connection]
    )
    tools: list[WorldTools] = field(default_factory=list[WorldTools])

    def close(self) -> None:
        for connection in self.connections:
            connection.close()

    def gone(self) -> None:
        for tools in self.tools:
            tools.gone()


def _check_unlocked(store: Path) -> None:
    held = lock_store(store)
    assert held is not None, "the process left the store locked"
    os.close(held)


def _parts(
    world: ServiceWorld,
    clock: JumpingClock,
    counter: Counter,
    tracked: _Tracked,
    alive: Callable[[], bool],
) -> ServiceParts:
    config = world.config

    def open_stores(at: Path) -> ServiceStores | Failure:
        connection = open_database(at / "state.db", STORE_TIMEOUT_S)
        if isinstance(connection, Failure):
            return connection
        tracked.connections.append(connection)
        stores = stores_on(connection, at, config, clock, NO_SECRETS)
        counted = dataclasses.replace(
            stores,
            log=CountedLog(stores.log, counter),
            inbox=CountedInbox(stores.inbox, counter),
            outbox=CountedOutbox(stores.outbox, counter),
            ledger=CountedLedger(stores.ledger, counter),
            blobs=CountedBlobs(stores.blobs, counter),
        )
        conversations = CountedConversations(SqliteConversations(connection), counter)
        return ServiceStores(counted, conversations)

    def telegram(secret: Secret, owner: Owner) -> TelegramChannel:
        zone = zone_of(owner.zone)
        assert not isinstance(zone, Failure), zone
        transport = world.api.transport(clock, alive)
        return CountedTelegram(
            secret, owner.telegram_user_id, zone, clock, transport, counter
        )

    def terminals(at: Path) -> SocketTerminals:
        return SocketTerminals(at / SOCKET_FILE, clock, world.ids, os.getuid())

    choose = answers(world.scenario.script())

    def recorded(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
        world.requests.append(request)
        return choose(request)

    models = model_set(config, CountedModel(ModelByRequest(recorded), counter))
    made = WorldTools(world.made, clock)
    tracked.tools.append(made)
    lies = world.scenario.variant == "lies"
    tools = CountedTools(LyingTools(made, world.lie) if lies else made, counter)
    return ServiceParts(
        models=models.clients,
        health=models.health,
        tooling=tooling_for(config, tools),
        private_tooling=tooling_for(config, tools),
        clock=clock,
        ids=world.ids,
        open_stores=open_stores,
        telegram_token=MadeUpToken(),
        telegram=telegram,
        terminals=terminals,
        ping=None,
        phoenix=None,
        sink=CountedSink(world.sink, counter),
        cursor=CountedCursor(FileTraceCursor(world.store, CURSOR_TARGET), counter),
        code_revision=REVISION,
        pid=PID,
    )
