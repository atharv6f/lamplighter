"""The service's parts for one simulated process, built anew over the outside world.

Every port is counted on the process's counter, so the crash points it
passes are known. What a process opens that the operating system would
close at its death is kept in `Opened`, and what it was built with in
the outside's `held`, so its death can be played and a test can see that
the next process holds none of it.
"""

import asyncio
import contextlib
import dataclasses
import sqlite3
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

from lamplighter.adapters import (
    ChatSearch,
    FakeExecutor,
    FakeNameFinder,
    FakeWordReader,
    FakeWorkbookReader,
    JobProposals,
    NotifyingInbox,
    NotifyingLog,
    WorldTools,
)
from lamplighter.adapters.fake_images import FakeImagePreparer
from lamplighter.adapters.fake_secrets import FakeSecrets
from lamplighter.adapters.in_memory import (
    InMemoryConfigStore,
    InMemoryMailbox,
    MadeUpMail,
)
from lamplighter.adapters.owner_socket_server import OwnerSocketServer
from lamplighter.adapters.sqlite import (
    SqliteConversations,
    SqliteFindingStore,
    SqliteFolderStore,
    SqliteJobLedger,
    SqliteJobStore,
    SqliteSessionSearch,
    open_database,
)
from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.app.bench_settings import read_rollout_rule
from lamplighter.app.chat import Connectors, Tooling
from lamplighter.app.config import Config
from lamplighter.app.config_record import refused_config
from lamplighter.app.held_secrets import HeldSecrets
from lamplighter.app.link import LinkWiring, SignalHub
from lamplighter.app.link.wire_version import wire_version
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.main import (
    act_store_on,
    artifact_parts,
    artifact_stores_on,
    operation_store_on,
    stores_on,
)
from lamplighter.app.model_keys import held_keys
from lamplighter.app.model_set import ModelSet
from lamplighter.app.readers import ChatReader
from lamplighter.app.service import ServiceParts, ServiceStores
from lamplighter.app.skill_proposal import SkillProposals
from lamplighter.core import NO_CODE_SETTINGS, GrantedSet, Held, NoCoding, Wake
from lamplighter.core.kept_image import keep_image
from lamplighter.core.link.use_tally import OwnUse
from lamplighter.core.page_layouts import PageLayouts
from lamplighter.ports import (
    BlobStore,
    Clock,
    ErrorEvent,
    Failure,
    HealthCheck,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    Secret,
    utc_text,
)
from lamplighter.ports.owner_link import NewConnection
from tests.account_kit import no_providers
from tests.fake_bot_api import MadeUpToken
from tests.hex_ids import HexIds
from tests.link.version_kit import made_up_version
from tests.mail_start_kit import READ_MAIL
from tests.model_by_request import ModelByRequest
from tests.no_reader import no_reader
from tests.port_counter import (
    CountedActs,
    CountedBlobs,
    CountedCheck,
    CountedConversations,
    CountedCursor,
    CountedExecutor,
    CountedFindingStore,
    CountedInbox,
    CountedJobs,
    CountedJobStore,
    CountedLedger,
    CountedLog,
    CountedModel,
    CountedOperations,
    CountedOutbox,
    CountedSink,
    CountedTools,
    Counter,
)
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import REVISION, in_use, place_of
from tests.service_table.counted_telegram import CountedTelegram
from tests.service_table.world import TicksSeen, open_now
from tests.sheet_kit import NO_SHEETS
from tests.sim.clock import START
from tests.sim.faulty_parts import (
    FailingCheck,
    LocalHealth,
    LyingTools,
    broken,
    hosted_cut_off,
    local_cut_off,
)
from tests.sim.outside import MODEL_S, Outside
from tests.sim.seeded_check import SeededCheck
from tests.sim.stretch import Stretch, mail_id
from tests.sim.stretch_model import turn_step
from tests.sim.you_at_terminal import use_terminal
from tests.test_rollout_rule import RULE_FILE
from tests.tooling_kit import ENDED_WELL

STORE_TIMEOUT_S = 5.0
# The first made-up process id. Each process gets the next, as each start
# on the Mac gets a new one.
FIRST_PID = 1000


@dataclass
class Opened:
    """The store connections one process opened, which the system closes at a death.

    No tool keeps running past its task here, as no thread is started, so
    a tool's work ends with the task it ran in.
    """

    connections: list[sqlite3.Connection] = field(
        default_factory=list[sqlite3.Connection]
    )

    def close(self) -> None:
        """Close every connection, so SQLite rolls back what was under way."""
        for connection in self.connections:
            connection.close()


def service_parts(
    outside: Outside, counter: Counter, alive: Callable[[], bool], opened: Opened
) -> ServiceParts:
    """Build one process's parts. Telegram answers it only while `alive` says so."""
    config, clock = outside.config, outside.clock
    held = outside.held[-1]

    def open_stores(at: Path) -> ServiceStores | Failure:
        connection = open_database(at / "state.db", STORE_TIMEOUT_S)
        if isinstance(connection, Failure):
            return connection
        opened.connections.append(connection)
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
        acts = CountedActs(act_store_on(connection, config, clock, NO_SECRETS), counter)
        flag = Wake()
        signals = SignalHub()
        told = dataclasses.replace(
            counted,
            log=NotifyingLog(counted.log, flag.wake),
            inbox=NotifyingInbox(counted.inbox, signals.inbox_changed),
        )
        jobs = CountedJobs(ticks, counter)
        saved_jobs = CountedJobStore(SqliteJobStore(connection), counter)
        operations = CountedOperations(
            operation_store_on(connection, config, NO_SECRETS), counter
        )
        title_of = ChatReader(told.log, told.deleted).title
        built = ServiceStores(
            told,
            conversations,
            jobs,
            saved_jobs,
            CountedFindingStore(SqliteFindingStore(connection), counter),
            acts,
            operations,
            artifact_stores_on(connection, config, clock, NO_SECRETS),
            flag,
            signals,
            connection,
            ChatSearch(SqliteSessionSearch(connection), "run", title_of),
            ChatSearch(SqliteSessionSearch(connection), "private_run", title_of),
            SqliteFolderStore(connection),
            OwnUse(told.log),
            artifact_parts(
                artifact_stores_on(connection, config, clock, NO_SECRETS),
                NO_SHEETS,
                PageLayouts(HexIds()),
                FakeWorkbookReader(),
                FakeWordReader(),
            ),
        )
        held.append(built)
        return built

    def telegram(
        secret: Secret, user_id: int, zone: Callable[[], ZoneInfo], blobs: BlobStore
    ) -> TelegramChannel:
        transport = outside.api.transport(outside.true_clock, alive)
        keep = partial(keep_image, FakeImagePreparer(), blobs)
        channel = CountedTelegram(
            secret, user_id, zone, clock, keep, transport, counter
        )
        held.append(channel)
        return channel

    made = WorldTools(outside.made, clock)
    lying = LyingTools(made, outside.stretch, outside.faults, clock)
    tools = CountedTools(lying, counter)
    seeded = SeededCheck(outside.stretch.seed, outside.check_hashes, outside.occurrence)
    failing = FailingCheck(seeded, outside.faults, outside.occurrence, clock)
    check = CountedCheck(failing, counter)
    model = ModelByRequest(outside.choose, clock, MODEL_S)

    def tooling(blobs: BlobStore) -> Tooling:
        del blobs
        executor = FakeExecutor(Path(config.tools.work_dir), lambda _: ENDED_WELL)
        return Tooling(
            tools,
            CountedExecutor(executor, counter),
            check=check,
            connectors=_connectors(outside.stretch, clock),
        )

    def socket(at: Path, owner_link: NewConnection) -> OwnerSocketServer:
        # The simulation's terminal is its only client; no app connects.
        built = _YouOnTheLink(outside, owner_link)
        held.append(built)
        return built

    # The settings' config is the one in use, and no stretch stores
    # another, so every run takes the same models and tools.
    rollout = in_use(config)
    configs = InMemoryConfigStore(refused_config)
    parts = ServiceParts(
        models=lambda each: _models(outside, model, each, counter),
        tooling=lambda _, blobs: tooling(blobs),
        job_tools=lambda saved, zone, phone, accounts, skill, places: JobProposals(
            outside.store,
            saved,
            zone,
            phone,
            accounts,
            skill,
            places,
            clock,
        ),
        skill_tools=SkillProposals(
            rollout, configs, clock, outside.ids, REVISION, str(outside.store)
        ),
        clock=clock,
        ids=outside.ids,
        name_finder=FakeNameFinder(),
        open_stores=open_stores,
        held=HeldSecrets(held_keys(), Held(MadeUpToken()), Held(None)),
        secrets=FakeSecrets({}),
        redaction=NO_SECRETS,
        telegram=telegram,
        socket=socket,
        ping=None,
        phoenix=None,
        sink=lambda _: CountedSink(outside.sink, counter),
        cursor=CountedCursor(outside.cursor, counter),
        code_revision=REVISION,
        pid=FIRST_PID + len(outside.held) - 1,
        coding=NoCoding(NO_CODE_SETTINGS),
        rollout=rollout,
        rollout_rule=read_rollout_rule(RULE_FILE),
        configs=configs,
        place=place_of(config),
        reader=no_reader,
        # Each capability's own parts, wired as `main` wires them, since
        # your terminal calls them. No settings file is written, as with
        # none on the Mac. The version in use is a made-up one: your terminal
        # watches, which reads every page's mark, and the version's pages
        # read the config in use, whose made-up models the store refuses.
        wiring=LinkWiring(
            outside.store / "made-up-settings.toml",
            (
                *(wire for wire in WIRES if wire is not wire_version),
                made_up_version(outside.store / "made-up-version"),
            ),
            no_providers(),
        ),
    )
    held += [parts, made, lying, tools, seeded, failing, check, model, configs]
    return parts


def _connectors(stretch: Stretch, clock: Clock) -> Connectors:
    # Your account of email, which only a check of the stretch reads.
    if stretch.check is None:
        return Connectors()
    mailbox = InMemoryMailbox(clock)
    mailbox.mail["gmail"] = [
        MadeUpMail(mail_id(number), "jo@larkspur.example", utc_text(START + at))
        for number, at in enumerate(
            timedelta(seconds=at_s) for at_s in stretch.check.mail_at_s
        )
    ]
    sets = (GrantedSet("gmail", "Made-up mail.", (READ_MAIL,)),)
    return Connectors(sets, mailbox=mailbox, mail_accounts=frozenset({"gmail"}))


def _models(
    outside: Outside, model: ModelByRequest, config: Config, counter: Counter
) -> ModelSet:
    # Every model entry of the settings is the process's one stand-in, which
    # keeps for each request whether the entry it went to stays on the Mac.
    async def close() -> None:
        pass

    clients: dict[str, ModelClient] = {
        entry.name: CountedModel(
            _Kept(outside, model, entry.profile.stays_on_mac), counter
        )
        for entry in config.models
    }
    health: dict[str, HealthCheck] = {
        entry.name: LocalHealth(outside.faults, outside.clock)
        for entry in config.models
        if entry.local is not None
    }
    return ModelSet(clients, health, close)


class _Kept:
    # The stand-in, as one model entry: each request is kept with whether
    # that entry stays on the Mac. A request that cannot reach its model
    # fails, and a reply a break hits is cut.

    def __init__(self, outside: Outside, model: ModelByRequest, stays: bool) -> None:
        self._outside, self._model, self._stays = outside, model, stays

    @property
    def profile(self) -> ModelProfile:
        return self._model.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        outside = self._outside
        outside.stays.append((request, self._stays))
        failed = (
            local_cut_off(outside.faults, outside.clock)
            if self._stays
            else await hosted_cut_off(outside.faults, outside.clock, request)
        )
        if failed is not None:
            yield ErrorEvent(failed, model_reported=None, skipped=0)
            return
        played = self._model.stream(request)
        step = turn_step(request)
        # The monotonic clock counts the true seconds the faults are timed on.
        now_s = outside.clock.monotonic()
        share = None if step is None else outside.faults.breaks_after(*step, now_s)
        if share is not None:
            played = broken(played, share)
        async with contextlib.aclosing(played) as events:
            async for event in events:
                yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._model.count_tokens(request)


class _YouOnTheLink(OwnerSocketServer):
    # The service's socket, in memory: it opens no file, as the jumping
    # loop refuses every real one, and you reach the service through the
    # link's own connections. You start to use the terminal once the
    # socket would take connections, so you never reach a process that
    # has stopped taking them.

    def __init__(self, outside: Outside, owner_link: NewConnection) -> None:
        # The path and the user id only name what this does not use.
        super().__init__(Path("in-memory"), outside.clock, -1, owner_link)
        self._outside = outside
        self._owner_link = owner_link
        # Kept, since the loop holds only a weak reference to a task.
        self._using: asyncio.Task[None] | None = None

    async def open(self) -> Failure | None:
        outside = self._outside
        self._using = asyncio.ensure_future(
            use_terminal(self._owner_link, outside.true_clock, outside.you)
        )
        self._using.add_done_callback(self._ended)
        return None

    async def close(self) -> None:
        # No file to take away. Your connections end with the link's.
        return None

    def _ended(self, task: asyncio.Task[None]) -> None:
        # Nothing awaits your terminal's task, so a failure in it is kept:
        # asyncio would only log it. A stop ends it with no failure. At a
        # death the loop never runs again, so this is never called.
        if not task.cancelled() and task.exception() is not None:
            self._outside.wrong.append(
                f"you failed at the terminal: {task.exception()!r}"
            )
