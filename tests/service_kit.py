"""A service started in the test's own loop, on a waiting clock and a fake Telegram."""

import asyncio
import dataclasses
import os
import signal
import time
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters import (
    ChatSearch,
    CountingIds,
    FakeNameFinder,
    FakeWordReader,
    FakeWorkbookReader,
    JobProposals,
    NotifyingInbox,
    NotifyingLog,
    ScriptedReply,
)
from lamplighter.adapters.browser import BrowserSettings
from lamplighter.adapters.fake_images import FakeImagePreparer
from lamplighter.adapters.fake_secrets import FakeSecrets
from lamplighter.adapters.in_memory import (
    InMemoryConfigStore,
    InMemoryRolloutLedger,
    InMemoryTraceCursor,
    InMemoryTraceSink,
)
from lamplighter.adapters.owner_socket_server import SOCKET_FILE, OwnerSocketServer
from lamplighter.adapters.redacting import Redaction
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
from lamplighter.app.browser_settings import BrowserPlace
from lamplighter.app.config import Config, Place, load_config
from lamplighter.app.config_record import config_record, refused_config
from lamplighter.app.heartbeat_file import HEARTBEAT_FILE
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
from lamplighter.app.model_settings import ServerPlace
from lamplighter.app.owner import Owner, write_owner
from lamplighter.app.readers import ChatReader
from lamplighter.app.service import ServiceParts, ServiceStores
from lamplighter.app.skill_proposal import SkillProposals
from lamplighter.core import (
    NO_CODE_SETTINGS,
    Deps,
    Held,
    NoCoding,
    RunSpec,
    Turned,
    Wake,
    run_turn,
    worker,
)
from lamplighter.core.job_ending import END_JOB
from lamplighter.core.kept_image import keep_image
from lamplighter.core.link.use_tally import OwnUse
from lamplighter.core.page_layouts import PageLayouts
from lamplighter.ports import (
    Accepted,
    BlobStore,
    Failure,
    Inbound,
    Inbox,
    InboxEntry,
    JsonObject,
    ModelEvent,
    ModelRequest,
    Secret,
    TextPart,
    ToolCallPart,
    Usage,
    config_record_id,
)
from lamplighter.ports.owner_link import NewConnection
from tests.account_kit import no_providers
from tests.fake_bot_api import OWNER_ID, FakeBotApi, MadeUpToken
from tests.fake_clock import FakeClock
from tests.link.version_kit import made_up_version
from tests.model_by_request import Choose, ModelByRequest, assistant_turns, model_set
from tests.model_samples import PROFILE
from tests.no_reader import no_reader
from tests.redaction_kit import NO_SECRETS
from tests.rollout_kit import override
from tests.settings_text import with_profile
from tests.sheet_kit import NO_SHEETS
from tests.stub_tools import StubTools
from tests.test_rollout_rule import RULE_FILE
from tests.tooling_kit import undoing_tooling_for, with_tool_folders
from tests.waiting_clock import WaitingClock

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"
ZONE = "Pacific/Chatham"
PID = 4242
REVISION = "5" * 40
USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
# How long, in real time, a test waits for the service to do something
# that needs no time on its own clock.
REAL_BOUND_S = 10.0


def answers(request: ModelRequest) -> ScriptedReply:
    """Answer each message with its count in the session.

    A job's run first says how the job went, as it is told to.
    """
    parts = [part for message in request.messages for part in message.parts]
    said = sum(isinstance(p, ToolCallPart) and p.name == END_JOB for p in parts)
    if not said and any(tool.name == END_JOB for tool in request.tools):
        ending: JsonObject = {
            "ending": "done",
            "headline": "Notes read",
            "user_must": "",
            "otherwise": "",
        }
        call = ToolCallPart("end-1", END_JOB, ending)
        return ScriptedReply((call,), "tool_calls", USAGE)
    turn = assistant_turns(request) - said
    return ScriptedReply((TextPart(text=f"Answer {turn + 1}."),), "end", USAGE)


def service_config(tmp_path: Path) -> Config:
    """The settings of lamplighter.toml, on a store and tool folders in `tmp_path`."""
    config = with_tool_folders(load_config(SETTINGS), tmp_path / "store")
    return dataclasses.replace(
        with_profile(config, PROFILE),
        run=dataclasses.replace(config.run, model_max_output=1_000),
    )


class HeldModel(ModelByRequest):
    """A model that, when held, answers only once it is released.

    `begun` counts the calls that have started, held or not.
    """

    def __init__(self, choose: Choose, clock: WaitingClock, held: bool) -> None:
        super().__init__(choose, clock)
        self.begun = 0
        self._held = held
        self._released: asyncio.Event | None = None

    def release(self) -> None:
        self._held = False
        if self._released is not None:
            self._released.set()

    def hold_again(self) -> None:
        """Hold the next calls, as at the start, in a new event loop."""
        self._held = True
        self._released = None

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        self.begun += 1
        if self._held:
            self._released = self._released or asyncio.Event()
            await self._released.wait()
        async for event in super().stream(request):
            yield event


class FailingInbox:
    """An inbox whose `pending` fails once `failing` is set. Satisfies Inbox."""

    def __init__(self, inbox: Inbox) -> None:
        self.failing = False
        self._inbox = inbox

    async def accept(self, inbound: Inbound) -> Accepted | Failure:
        return await self._inbox.accept(inbound)

    async def pending(self) -> tuple[InboxEntry, ...] | Failure:
        if self.failing:
            return Failure(
                kind="unavailable", effect="none", message="made up", source="test"
            )
        return await self._inbox.pending()

    async def mark_routed(
        self, inbox_id: int, session_id: str, seq: int
    ) -> None | Failure:
        return await self._inbox.mark_routed(inbox_id, session_id, seq)

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        return await self._inbox.session_of(channel, native_id)


@dataclass
class Served:
    """The parts of one service, kept so a test can look inside and change them."""

    config: Config
    folder: Path
    clock: WaitingClock
    api: FakeBotApi
    model: HeldModel
    parts: ServiceParts
    inboxes: list[FailingInbox]
    signals: list[SignalHub]


def place_of(config: Config) -> Place:
    """Give where the config's runs happen, as the settings file would say it."""
    tools = config.tools
    return Place(
        store=config.store,
        traces=config.traces,
        servers={
            entry.name: ServerPlace(entry.local.base_url, entry.local.server_dir)
            for entry in config.models
            if entry.local is not None
        },
        work_dir=tools.work_dir,
        scratch_dir=tools.scratch_dir,
        shell_path=tools.shell_path,
        own_dir=config.context.own_dir,
        checks=config.checks,
        service=config.service,
        settings_dir=config.settings_dir,
        checkout=config.checkout,
        bench_dir=config.bench_dir,
        code=config.code,
        browser=_browser_place(config.browser),
    )


def _browser_place(browser: BrowserSettings | None) -> BrowserPlace | None:
    if browser is None:
        return None
    return BrowserPlace(browser.docker, browser.node, browser.refused_networks)


def in_use(config: Config) -> InMemoryRolloutLedger:
    """Give a rollout ledger whose one row makes `config` the active config."""
    ledger = InMemoryRolloutLedger()
    made = override(config_record_id(config_record(config)), None)
    assert asyncio.run(ledger.append(made)) is None
    return ledger


def served(
    folder: Path,
    choose: Choose = answers,
    paired: bool = True,
    held: bool = False,
    redaction: Redaction = NO_SECRETS,
) -> Served:
    """Build a service whose Telegram is the fake Bot API, paired with you.

    `held` holds every model call until the test releases it. Each start's
    inbox is kept, so a test can make it fail, and its owner link's signal
    hub, so a test can hear it. The stores scrub with
    `redaction`, which by default fails the test on any secret. `folder`
    must have a short path, as `short_tmp` gives, since the store holds
    the socket.
    """
    config = service_config(folder)
    folder = Path(config.store.dir)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if paired:
        assert write_owner(folder, Owner(OWNER_ID, ZONE)) is None
    clock = WaitingClock()
    # The fake reads and moves only `seconds`, which this clock has too.
    api = FakeBotApi(cast(FakeClock, clock))
    api.waits_when_empty = True
    model = HeldModel(choose, clock, held)
    inboxes: list[FailingInbox] = []
    hubs: list[SignalHub] = []

    def open_stores(at: Path) -> ServiceStores | Failure:
        connection = open_database(at / "state.db", 5.0)
        if isinstance(connection, Failure):
            return connection
        stores = stores_on(connection, at, config, clock, redaction)
        inbox = FailingInbox(stores.inbox)
        inboxes.append(inbox)
        flag = Wake()
        log = NotifyingLog(stores.log, flag.wake)
        signals = SignalHub()
        hubs.append(signals)
        told = NotifyingInbox(inbox, signals.inbox_changed)
        stores = dataclasses.replace(stores, inbox=told, log=log)
        title_of = ChatReader(stores.log, stores.deleted).title
        return ServiceStores(
            stores,
            SqliteConversations(connection),
            SqliteJobLedger(connection),
            SqliteJobStore(connection),
            SqliteFindingStore(connection),
            act_store_on(connection, config, clock, redaction),
            operation_store_on(connection, config, redaction),
            artifact_stores_on(connection, config, clock, redaction),
            flag,
            signals,
            connection,
            ChatSearch(SqliteSessionSearch(connection), "run", title_of),
            ChatSearch(SqliteSessionSearch(connection), "private_run", title_of),
            SqliteFolderStore(connection),
            OwnUse(log),
            artifact_parts(
                artifact_stores_on(connection, config, clock, redaction),
                NO_SHEETS,
                PageLayouts(CountingIds()),
                FakeWorkbookReader(),
                FakeWordReader(),
            ),
        )

    def telegram(
        secret: Secret, user_id: int, zone: Callable[[], ZoneInfo], blobs: BlobStore
    ) -> TelegramChannel:
        keep = partial(keep_image, FakeImagePreparer(), blobs)
        return TelegramChannel(secret, user_id, zone, clock, keep, api.transport)

    ids = CountingIds()

    def socket(at: Path, owner_link: NewConnection) -> OwnerSocketServer:
        return OwnerSocketServer(at / SOCKET_FILE, clock, os.getuid(), owner_link)

    rollout = in_use(config)
    configs = InMemoryConfigStore(refused_config)
    skills = SkillProposals(rollout, configs, clock, ids, REVISION, str(folder))
    parts = ServiceParts(
        models=lambda each: model_set(each, model),
        tooling=lambda each, blobs: undoing_tooling_for(each, StubTools(clock))(blobs),
        job_tools=lambda saved, zone, phone, accounts, skill, places: JobProposals(
            folder, saved, zone, phone, accounts, skill, places, clock
        ),
        skill_tools=skills,
        clock=clock,
        ids=ids,
        name_finder=FakeNameFinder(),
        open_stores=open_stores,
        held=HeldSecrets(held_keys(), Held(MadeUpToken()), Held(None)),
        secrets=FakeSecrets({}),
        redaction=NO_SECRETS,
        telegram=telegram,
        socket=socket,
        ping=None,
        phoenix=None,
        sink=lambda _: InMemoryTraceSink(),
        cursor=InMemoryTraceCursor(),
        code_revision=REVISION,
        pid=PID,
        coding=NoCoding(NO_CODE_SETTINGS),
        rollout=rollout,
        rollout_rule=read_rollout_rule(RULE_FILE),
        configs=configs,
        place=place_of(config),
        reader=no_reader,
        # The rollout's tests have the wait switched on; one switches it off.
        loop_waits=lambda: True,
    )
    return Served(config, folder, clock, api, model, parts, inboxes, hubs)


async def until(check: Callable[[], bool], what: str) -> None:
    """Wait in real time, within a bound, until `check` holds."""
    deadline = time.monotonic() + REAL_BOUND_S
    while not check():
        if time.monotonic() > deadline:
            raise AssertionError(f"the service did not {what}")
        await asyncio.sleep(0.002)


async def ticking(made: Served) -> None:
    """Wait until the ticker began its first tick, with the clock standing still."""
    await until((made.folder / HEARTBEAT_FILE).exists, "tick")


async def until_in_time(
    check: Callable[[], bool], clock: WaitingClock, what: str
) -> None:
    """Move the clock on a second at a time, within a bound, until `check` holds.

    Two sends to Telegram are a second apart on the clock, so a second
    message needs the clock to move.
    """
    deadline = time.monotonic() + REAL_BOUND_S
    while not check():
        if time.monotonic() > deadline:
            raise AssertionError(f"the service did not {what}")
        await clock.advance(1.0)
        await asyncio.sleep(0.002)


async def ended(running: asyncio.Future[int]) -> int:
    """Give the service's exit code, waiting in real time within a bound."""
    try:
        return await asyncio.wait_for(asyncio.shield(running), REAL_BOUND_S)
    except TimeoutError:
        running.cancel()
        raise AssertionError("the service did not end") from None


def deps_given(patch: pytest.MonkeyPatch) -> list[Deps]:
    """Note the deps of each turn a worker runs, in their order."""
    given: list[Deps] = []

    async def noted(session_id: str, spec: RunSpec, deps: Deps) -> Turned:
        given.append(deps)
        return await run_turn(session_id, spec, deps)

    patch.setattr(worker, "run_turn", noted)
    return given


def wired_as_main(made: Served) -> Served:
    """Give the service `made` with every capability's own parts, wired as `main` does.

    The settings file is not there, as with no settings file written.
    """
    wiring = LinkWiring(made.folder / "made-up-settings.toml", WIRES, no_providers())
    return dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, wiring=wiring)
    )


def wired_to_watch(made: Served) -> Served:
    """Give the service `made` wired as `main` does, but for the version in use.

    A watch reads the mark of every page, and the version's pages read the
    config in use from the store and your draft from the settings file. The
    config of a test's service runs made-up models, which neither may hold,
    so for a client that watches, as your terminal does, those pages show
    settings of their own.
    """
    others = tuple(wire for wire in WIRES if wire is not wire_version)
    wires = (*others, made_up_version(made.folder / "made-up-version"))
    wiring = LinkWiring(made.folder / "made-up-settings.toml", wires, no_providers())
    return dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, wiring=wiring)
    )


def stop_politely() -> None:
    """Ask the service to stop, as launchd does."""
    signal.raise_signal(signal.SIGTERM)


def sent_starting(api: FakeBotApi, text: str) -> list[str]:
    """Give each text sent to Telegram that starts with `text`."""
    return [sent for sent in api.sent_texts() if sent.startswith(text)]
