"""Running a stretch: the service's processes on the jumping loop, in its outside world.

Each process runs the whole service, `run_service`, built anew from the
store's folder and the outside world, on a new `VirtualLoop` over the
stretch's one `LoopTime`. Every port it is built with is counted, so
the crash points a run passes are known. The calm process runs until the
world is quiet, or until its deadline, and is then stopped politely, as
launchd stops it.
"""

import asyncio
import contextlib
import dataclasses
import signal
from collections.abc import AsyncGenerator, Awaitable, Callable
from pathlib import Path

from lamplighter.adapters import FakeExecutor, JobProposals, WorldTools
from lamplighter.adapters.in_memory import InMemoryConfigStore
from lamplighter.adapters.socket_terminal import TerminalConnection
from lamplighter.adapters.sqlite import (
    SqliteConversations,
    SqliteJobLedger,
    open_database,
)
from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.app.bench_settings import read_rollout_rule
from lamplighter.app.chat import Tooling
from lamplighter.app.config import Config
from lamplighter.app.config_record import refused_config
from lamplighter.app.job_ticker import run_limits
from lamplighter.app.main import stores_on
from lamplighter.app.model_set import ModelSet
from lamplighter.app.owner import Owner, zone_of
from lamplighter.app.service import ServiceParts, ServiceStores, run_service
from lamplighter.app.skill_proposal import SkillProposals
from lamplighter.core import NO_CODE_SETTINGS, NoCoding
from lamplighter.ports import (
    BlobStore,
    Failure,
    HealthCheck,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    Secret,
)
from tests.fake_bot_api import MadeUpToken
from tests.faults.hook import FaultHook
from tests.invariants import problems
from tests.no_reader import no_reader
from tests.port_counter import (
    CountedBlobs,
    CountedCheck,
    CountedConversations,
    CountedCursor,
    CountedExecutor,
    CountedInbox,
    CountedJobs,
    CountedLedger,
    CountedLog,
    CountedModel,
    CountedOutbox,
    CountedSink,
    CountedTools,
    Counter,
)
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import PID, REVISION, in_use, place_of
from tests.service_table.counted_telegram import CountedTelegram
from tests.service_table.world import (
    TicksSeen,
    end_what_is_left,
    open_now,
)
from tests.sim.loop import VirtualLoop
from tests.sim.memory_terminal import MemoryTerminals
from tests.sim.outside import Outside, deadline, is_quiet, quiet_now
from tests.sim.you_at_terminal import use_terminal
from tests.test_rollout_rule import RULE_FILE
from tests.tooling_kit import ENDED_WELL

STORE_TIMEOUT_S = 5.0
# How often, on the clock, the world looks whether all is done.
LOOK_S = 60.0


def run_calm(outside: Outside) -> None:
    """Run one process until the world is quiet or its deadline passes, then stop it."""
    loop = VirtualLoop(outside.time)
    hook = FaultHook(outside.passed, ())
    counter = Counter(hook=hook, hook_at_once=hook.at_once)
    try:
        ended = loop.run_until_complete(_process(outside, _parts(outside, counter)))
        assert ended == 0, f"the service ended with exit code {ended}"
        end_what_is_left(loop)
    finally:
        loop.close()


def stretch_problems(outside: Outside) -> list[str]:
    """Give every rule the stretch's run broke, and every failure of the world in it."""
    found = problems(outside.saved(), outside.seen(), outside.expected())
    found += [f"outside: {line}" for line in outside.wrong]
    if outside.quiet_at is None:
        found.append("went_quiet: work was left at the deadline")
    return found


async def _process(outside: Outside, parts: ServiceParts) -> int:
    watcher = asyncio.ensure_future(_stop_when_quiet(outside))
    try:
        return await run_service(outside.config, parts)
    finally:
        watcher.cancel()


async def _stop_when_quiet(outside: Outside) -> None:
    # Stops the service politely, as launchd does, once all is done or the
    # deadline has passed. Nothing awaits this task, so its own failure is
    # kept and the service still stops: else the run would go on forever.
    try:
        await _until_quiet(outside)
    except Exception as error:
        outside.wrong.append(f"the look for quiet failed: {error!r}")
    signal.raise_signal(signal.SIGTERM)


async def _until_quiet(outside: Outside) -> None:
    # It first waits, so the service has its handler.
    clock = outside.clock
    while True:
        await clock.sleep(LOOK_S)
        if is_quiet(outside):
            quiet_now(outside)
            return
        if clock.now() >= deadline(outside):
            return


def _parts(outside: Outside, counter: Counter) -> ServiceParts:
    config, clock = outside.config, outside.clock

    def open_stores(at: Path) -> ServiceStores | Failure:
        connection = open_database(at / "state.db", STORE_TIMEOUT_S)
        if isinstance(connection, Failure):
            return connection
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
        ticks = TicksSeen(
            SqliteJobLedger(connection),
            outside.ticks,
            lambda: open_now(outside.store),
            clock,
        )
        return ServiceStores(counted, conversations, CountedJobs(ticks, counter))

    def telegram(secret: Secret, owner: Owner) -> TelegramChannel:
        zone = zone_of(owner.zone)
        assert not isinstance(zone, Failure), zone
        transport = outside.api.transport(clock, lambda: True)
        return CountedTelegram(
            secret, owner.telegram_user_id, zone, clock, transport, counter
        )

    tools = CountedTools(WorldTools(outside.made, clock), counter)
    check = CountedCheck(outside.check, counter)

    def tooling(blobs: BlobStore) -> Tooling:
        del blobs
        executor = FakeExecutor(Path(config.tools.work_dir), lambda _: ENDED_WELL)
        return Tooling(tools, CountedExecutor(executor, counter), check=check)

    # The settings' config is the one in use, and no stretch stores
    # another, so every run takes the same models and tools.
    rollout = in_use(config)
    configs = InMemoryConfigStore(refused_config)
    return ServiceParts(
        models=lambda each: _models(outside, each, counter),
        tooling=lambda _, blobs: tooling(blobs),
        private_tooling=lambda _, blobs: tooling(blobs),
        job_tools=lambda ledger, zone: JobProposals(
            outside.store, zone, run_limits(config), ledger
        ),
        skill_tools=SkillProposals(
            rollout, configs, clock, outside.ids, REVISION, str(outside.store)
        ),
        clock=clock,
        ids=outside.ids,
        open_stores=open_stores,
        telegram_token=MadeUpToken(),
        telegram=telegram,
        terminals=lambda at: _YouInMemory(outside),
        ping=None,
        phoenix=None,
        sink=CountedSink(outside.sink, counter),
        cursor=CountedCursor(outside.cursor, counter),
        code_revision=REVISION,
        pid=PID,
        coding=NoCoding(NO_CODE_SETTINGS),
        rollout=rollout,
        rollout_rule=read_rollout_rule(RULE_FILE),
        configs=configs,
        place=place_of(config),
        reader=no_reader,
    )


def _models(outside: Outside, config: Config, counter: Counter) -> ModelSet:
    # Every model entry of the settings is the stretch's stand-in, which
    # keeps for each request whether the entry it went to stays on the Mac.
    async def close() -> None:
        pass

    clients: dict[str, ModelClient] = {
        entry.name: CountedModel(_Kept(outside, entry.profile.stays_on_mac), counter)
        for entry in config.models
    }
    health: dict[str, HealthCheck] = {
        entry.name: _Up() for entry in config.models if entry.local is not None
    }
    return ModelSet(clients, health, close)


class _Up:
    # The health check of a model on the Mac, which is always up.

    async def health(self) -> Failure | None:
        return None


class _Kept:
    # The stand-in, as one model entry: each request is kept with whether
    # that entry stays on the Mac.

    def __init__(self, outside: Outside, stays: bool) -> None:
        self._outside, self._stays = outside, stays

    @property
    def profile(self) -> ModelProfile:
        return self._outside.model.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        self._outside.stays.append((request, self._stays))
        async with contextlib.aclosing(self._outside.model.stream(request)) as events:
            async for event in events:
                yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._outside.model.count_tokens(request)


class _YouInMemory(MemoryTerminals):
    # The service's terminals in memory, where you start to use the
    # terminal once it takes chats, so you never reach a process that has
    # stopped taking them.

    def __init__(self, outside: Outside) -> None:
        super().__init__(outside.clock, outside.ids)
        self._outside = outside
        # Kept, since the loop holds only a weak reference to a task.
        self._using: asyncio.Task[None] | None = None

    async def open(
        self, handle: Callable[[TerminalConnection], Awaitable[None]]
    ) -> Failure | None:
        opened = await super().open(handle)
        assert opened is None
        outside = self._outside
        self._using = asyncio.ensure_future(
            use_terminal(self.connect, outside.clock, outside.you)
        )
        self._using.add_done_callback(self._ended)
        return None

    def _ended(self, task: asyncio.Task[None]) -> None:
        # Nothing awaits your terminal's task, so a failure in it is kept:
        # asyncio would only log it. A stop ends it with no failure.
        if not task.cancelled() and task.exception() is not None:
            self._outside.wrong.append(
                f"you failed at the terminal: {task.exception()!r}"
            )
