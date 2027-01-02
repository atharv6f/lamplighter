"""The running service serves the owner link on its socket, and ends on its faults."""

import asyncio
import dataclasses
import itertools
import time
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from lamplighter.adapters import CountingIds, ScriptedReply
from lamplighter.adapters.in_memory import (
    InMemoryLedger,
    InMemoryTraceSink,
    InMemoryTraceViewer,
)
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.adapters.sqlite import SqliteActStore, open_database
from lamplighter.app import service
from lamplighter.app.account_models import HostedClients
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record, draft_now
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link import (
    LinkContext,
    LinkService,
    LinkWiring,
    OwnParts,
    WireSources,
)
from lamplighter.app.link.folders import FolderParts
from lamplighter.app.link.handlers import listed_capabilities
from lamplighter.app.link.reply_place import ReplyPlaceParts
from lamplighter.app.link.search import SearchParts
from lamplighter.app.link.settings import settings_mark
from lamplighter.app.link.versions_shown import versions_shown
from lamplighter.app.link.wire_developer import DeveloperParts
from lamplighter.app.link.wire_improvement import ImprovementParts, LoopBuilt, OwnFolder
from lamplighter.app.link.wire_pause_work import wire_pause_work
from lamplighter.app.link.wire_privacy import wire_privacy
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.model_set import ModelSet
from lamplighter.app.owner import OWNER_FILE, Owner, read_owner, write_owner
from lamplighter.app.service import (
    EXIT_STORE,
    SAFE_LINK_WAIT_S,
    STATUS_TICKS,
    RunningService,
    run_service,
)
from lamplighter.app.service_log import log_shown
from lamplighter.app.ticker import TICK_S
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.core import MAC_CHANNEL, DayCaps
from lamplighter.core.link import status_record
from lamplighter.core.right_of_way import RightOfWay
from lamplighter.ports import (
    AUDIT_FOLDER,
    ActChange,
    Failure,
    HealthCheck,
    ModelRequest,
    OperationStart,
    TextPart,
    ThingName,
    TraceSink,
    owner_wire,
    session_id_for,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, Watch
from lamplighter.ports.owner_records import (
    CollectionSignal,
    LinkHelloReturns,
    OperationGetReturns,
    OwnerFacts,
    QueueSignal,
    Signal,
    StatusGetReturns,
    StatusSignal,
    ThinkingSignal,
    WaitingSignal,
    WatchSignalParams,
    WritingSignal,
)
from tests.account_kit import no_checks, no_client, no_providers
from tests.fake_bot_api import OWNER_ID
from tests.fake_clock import FakeClock
from tests.link.signal_samples import hearing
from tests.link.test_status_record import FACTS
from tests.model_samples import REASONING, USAGE
from tests.owner_link.greeted import HELLO
from tests.owner_link.own_parts import no_try
from tests.rollout_kit import override
from tests.service_kit import (
    REAL_BOUND_S,
    REVISION,
    ZONE,
    Served,
    ended,
    sent_starting,
    served,
    stop_politely,
    ticking,
    until,
    until_in_time,
    wired_to_watch,
)
from tests.test_safe_mode import safe_start
from tests.test_service_run_config import append, every_event, own_id, variant_of
from tests.test_trace_commands import settings

# When a test's owner file says all work was kept here.
KEPT_SINCE = "2026-11-25T18:00:00.000Z"


async def _status(client: OwnerSocketClient) -> StatusGetReturns:
    found = await client.read("status.get", {})
    assert not isinstance(found, Refusal), found
    status = owner_wire.read_result(StatusGetReturns, found)
    assert isinstance(status, StatusGetReturns), status
    return status


async def _until_state(client: OwnerSocketClient, state: str) -> list[str]:
    # The states seen until `state`, within the kit's real-time bound.
    seen: list[str] = []
    deadline = time.monotonic() + REAL_BOUND_S
    while not seen or seen[-1] != state:
        if time.monotonic() > deadline:
            raise AssertionError(f"the status never said {state}, only {seen}")
        seen.append((await _status(client)).status.state)
    return seen


def _held_reading(monkeypatch: pytest.MonkeyPatch) -> asyncio.Event:
    # Holds the noting of the runs a kill left open until the event is set.
    noted = WorkerLanes.mark_unfinished
    go_on = asyncio.Event()

    async def held(lanes: WorkerLanes) -> Failure | None:
        await go_on.wait()
        return await noted(lanes)

    monkeypatch.setattr(WorkerLanes, "mark_unfinished", held)
    return go_on


async def _failed_status(*_: object) -> Failure:
    return Failure(kind="unavailable", effect="none", message="made up", source="test")


async def _hello(made: Served) -> tuple[OwnerSocketClient, LinkHelloReturns]:
    socket = made.folder / SOCKET_FILE
    await until(socket.exists, "open its socket")
    client = OwnerSocketClient(socket)
    hello = await client.hello(HELLO)
    assert isinstance(hello, LinkHelloReturns), hello
    return client, hello


def test_the_service_says_hello_serves_its_status_and_a_bad_call_ends_nothing(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> tuple[LinkHelloReturns, list[str], int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, hello = await _hello(made)
        refused = await client.read("made_up.call", {})
        assert isinstance(refused, Refusal) and refused.reason == "not_offered"
        states = await _until_state(client, "serving")
        await client.close()
        stop_politely()
        return hello, states, await ended(running)

    hello, states, code = asyncio.run(scene(served(short_tmp)))
    assert code == 0
    assert hello.role == "service"
    assert hello.capabilities == listed_capabilities()
    assert "sessions" in hello.capabilities
    assert hello.owner == OwnerFacts(zone=ZONE, phone_paired=True)
    assert hello.code_revision == REVISION
    assert set(states) <= {"reading", "serving"}


def _left_running(store: Path, operation_id: str) -> None:
    # A piece of work saved `running` by a process that was then killed.
    connection = open_database(store, 5.0)
    assert not isinstance(connection, Failure), connection
    try:
        start = OperationStart(
            operation_id=operation_id,
            started_by="memory.test",
            started_at="2026-12-01T09:00:00.000Z",
            params={},
        )
        acts = SqliteActStore(connection, FakeClock(), 20_000)
        saved = asyncio.run(acts.save(None, ActChange(operations=(start,))))
        assert not isinstance(saved, Failure), saved
    finally:
        connection.close()


def test_work_the_last_process_left_running_is_failed_at_start(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    _left_running(made.folder / "state.db", "op-left")

    async def scene(made: Served) -> tuple[JsonObject | Refusal, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        found = await client.read("operation.get", {"operation": "op-left"})
        await client.close()
        stop_politely()
        return found, await ended(running)

    found, code = asyncio.run(scene(made))
    assert code == 0
    assert not isinstance(found, Refusal), found
    read = owner_wire.read_result(OperationGetReturns, found)
    assert isinstance(read, OperationGetReturns), read
    failure = read.operation.failure
    assert read.operation.state == "failed"
    assert failure is not None
    assert (failure.kind, failure.reason) == ("cancelled", "service_fault")


def test_with_no_owner_file_no_zone_and_no_phone_are_named(short_tmp: Path) -> None:
    async def scene(made: Served) -> tuple[LinkHelloReturns, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, hello = await _hello(made)
        await client.close()
        stop_politely()
        return hello, await ended(running)

    hello, code = asyncio.run(scene(served(short_tmp, paired=False)))
    assert code == 0
    assert hello.owner == OwnerFacts(zone=None, phone_paired=False)


@pytest.mark.parametrize(
    ("text", "owner"),
    [
        (f'v = 2\nzone = "{ZONE}"\n', OwnerFacts(zone=ZONE, phone_paired=False)),
        ("v = 2\nnotices_to_phone = 1\n", OwnerFacts(zone=None, phone_paired=False)),
    ],
)
def test_a_zone_needs_no_phone_and_a_file_that_does_not_read_names_neither(
    short_tmp: Path, text: str, owner: OwnerFacts
) -> None:
    async def scene(made: Served) -> tuple[LinkHelloReturns, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, hello = await _hello(made)
        await client.close()
        stop_politely()
        return hello, await ended(running)

    made = served(short_tmp, paired=False)
    (made.folder / OWNER_FILE).write_text(text)
    hello, code = asyncio.run(scene(made))
    assert code == 0
    assert hello.owner == owner
    assert made.api.calls == []


@pytest.mark.parametrize(
    ("follows", "resets_at"),
    [
        # Chatham is 13 hours 45 minutes ahead of UTC in November, so its
        # midnight comes at 10:15 UTC.
        ("true", "2026-11-26T10:15:00.000Z"),
        ("false", "2026-11-27T00:00:00.000Z"),
    ],
)
def test_the_spending_day_turns_at_your_midnight_when_you_ask(
    short_tmp: Path, follows: str, resets_at: str
) -> None:
    async def scene(made: Served) -> tuple[StatusGetReturns, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        status = await _status(client)
        await client.close()
        stop_politely()
        return status, await ended(running)

    made = served(short_tmp, paired=False)
    text = f'v = 2\nzone = "{ZONE}"\nday_follows_zone = {follows}\n'
    (made.folder / OWNER_FILE).write_text(text)
    status, code = asyncio.run(scene(made))
    assert code == 0
    assert status.status.today.day == "2026-11-26"
    assert status.status.today.resets_at == resets_at


def test_spans_go_to_your_trace_port_and_phoenix_is_asked_there(
    short_tmp: Path,
) -> None:
    sinks: list[str] = []
    checks: list[str] = []

    def sink_at(address: str) -> TraceSink:
        sinks.append(address)
        return InMemoryTraceSink()

    def check_at(address: str) -> HealthCheck:
        checks.append(address)
        return UpAlways()

    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        await client.close()
        stop_politely()
        return await ended(running)

    made = served(short_tmp, paired=False)
    parts = dataclasses.replace(made.parts, sink=sink_at, phoenix=check_at)
    made = dataclasses.replace(made, parts=parts)
    (made.folder / OWNER_FILE).write_text("v = 2\ntrace_port = 7007\n")
    assert asyncio.run(scene(made)) == 0
    assert sinks == ["http://127.0.0.1:7007"]
    assert checks == ["http://127.0.0.1:7007"]


class UpAlways:
    """A trace viewer that is always up."""

    async def health(self) -> Failure | None:
        return None


def test_a_change_of_settings_is_kept_and_taken_up_with_no_restart(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The settings are built but not listed until the sessions are, so the
    # link offers them here as a client of a later service would see them.
    def offered() -> tuple[str, ...]:
        return ("link", "settings")

    monkeypatch.setattr(service, "listed_capabilities", offered)

    async def changed(client: OwnerSocketClient, given: JsonObject) -> object:
        read = await client.read("settings.get", {})
        assert not isinstance(read, Refusal), read
        params: JsonObject = {"rev": read["rev"], "request_id": "req-1", **given}
        # A press: the request itself is the press, so it is done at once.
        return await client.act("settings.set", params)

    async def scene(
        made: Served,
    ) -> tuple[object, LinkHelloReturns, StatusGetReturns, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        given: JsonObject = {"zone": "Asia/Kolkata", "day_follows_zone": True}
        done = await changed(client, given)
        # A new hello and the status read the settings as they are now.
        again = OwnerSocketClient(made.folder / SOCKET_FILE)
        hello = await again.hello(HELLO)
        assert isinstance(hello, LinkHelloReturns), hello
        status = await _status(again)
        await client.close()
        await again.close()
        stop_politely()
        return done, hello, status, await ended(running)

    made = served(short_tmp, paired=False)
    done, hello, status, code = asyncio.run(scene(made))
    assert code == 0
    assert isinstance(done, dict), done
    assert hello.owner == OwnerFacts(zone="Asia/Kolkata", phone_paired=False)
    # Kolkata's midnight after 26 November is 18:30 UTC that day.
    assert status.status.today.resets_at == "2026-11-26T18:30:00.000Z"
    assert read_owner(made.folder) == Owner(zone="Asia/Kolkata", day_follows_zone=True)


async def _collection_heard(watch: Watch, name: str) -> CollectionSignal:
    # Messages of other kinds pass by; the bound fails a lost signal.
    async with asyncio.timeout(REAL_BOUND_S):
        while True:
            message = await watch.stream.next()
            assert message is not None, "the stream ended"
            if (
                isinstance(message, WatchSignalParams)
                and isinstance(message.signal, CollectionSignal)
                and message.signal.name == name
            ):
                return message.signal


def test_a_watch_hears_the_settings_mark_move_when_they_change(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The settings and the watch are offered as a later service would.
    def offered() -> tuple[str, ...]:
        return ("link", "watch", "settings")

    monkeypatch.setattr(service, "listed_capabilities", offered)

    async def scene(made: Served) -> tuple[str, str, CollectionSignal, str, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        watcher, _ = await _hello(made)
        watch = await watcher.watch(None)
        assert isinstance(watch, Watch), watch
        client, _ = await _hello(made)
        before = (await _status(client)).revs["settings"]
        read = await client.read("settings.get", {})
        assert not isinstance(read, Refusal), read
        params: JsonObject = {
            "rev": read["rev"],
            "request_id": "req-1",
            "notices_to_phone": False,
        }
        assert isinstance(await client.act("settings.set", params), dict)
        heard = await _collection_heard(watch, "settings")
        after = (await _status(client)).revs["settings"]
        await client.close()
        await watcher.close()
        stop_politely()
        return (
            watch.snapshot.revs["settings"],
            before,
            heard,
            after,
            await ended(running),
        )

    shown, before, heard, after, code = asyncio.run(
        scene(served(short_tmp, paired=False))
    )
    assert code == 0
    assert shown == before != after
    assert heard == CollectionSignal(name="settings", rev=after)


def test_a_mark_moved_by_no_call_is_heard_within_a_tick(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A made-up mark stands for a file changed by hand: nothing tells the
    # service, so only the watcher on the ticker can find it.
    mark = ["first"]

    async def made_up_mark(context: object) -> str:
        del context
        return mark[0]

    def offered() -> tuple[str, ...]:
        return ("link", "watch")

    monkeypatch.setattr(service, "listed_capabilities", offered)
    monkeypatch.setattr(service, "MARKS", {"jobs": made_up_mark})

    async def scene(made: Served) -> tuple[str, CollectionSignal, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        watcher, _ = await _hello(made)
        watch = await watcher.watch(None)
        assert isinstance(watch, Watch), watch
        mark[0] = "second"
        await made.clock.advance(TICK_S)
        heard = await _collection_heard(watch, "jobs")
        await watcher.close()
        stop_politely()
        return watch.snapshot.revs["jobs"], heard, await ended(running)

    shown, heard, code = asyncio.run(scene(served(short_tmp, paired=False)))
    assert code == 0
    assert shown == "first"
    assert heard == CollectionSignal(name="jobs", rev="second")


def test_the_status_names_where_the_service_writes_its_log(short_tmp: Path) -> None:
    made = served(short_tmp, paired=False)

    async def scene() -> StatusGetReturns:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        status = await _status(client)
        await client.close()
        stop_politely()
        assert await ended(running) == 0
        return status

    status = asyncio.run(scene())
    assert status.status.log == log_shown(made.config.service.instance)


def test_in_safe_mode_the_status_says_so(short_tmp: Path) -> None:
    async def scene(made: Served) -> tuple[StatusGetReturns, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        status = await _status(client)
        await client.close()
        stop_politely()
        return status, await ended(running)

    status, code = asyncio.run(scene(safe_start(short_tmp)))
    assert code == 0
    assert status.status.state == "safe_mode"
    assert status.status.safe_mode is not None


def test_in_safe_mode_a_store_that_fails_under_the_link_rests_the_link_alone(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> tuple[object, tuple[str, ...], int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        # Safe mode reads the inbox for the messages it keeps.
        made.inboxes[0].failing = True
        refused = await client.read("status.get", {})
        made.inboxes[0].failing = False
        # Past the link's rest, its hub tells again: a chat you start is
        # kept, and a watch hears that its message waits.
        await made.clock.advance(SAFE_LINK_WAIT_S + TICK_S)
        assert not running.done()
        watcher, _ = await _hello(made)
        watch = await watcher.watch(None)
        assert isinstance(watch, Watch), watch
        started = await client.act("session.start", _KEPT_START)
        assert not isinstance(started, Refusal), started
        heard = await _waiting_heard(watch)
        await watcher.close()
        await client.close()
        stop_politely()
        return refused, heard, await ended(running)

    refused, heard, code = asyncio.run(scene(wired_to_watch(safe_start(short_tmp))))
    assert isinstance(refused, Refusal)
    assert (refused.kind, refused.reason) == ("fatal", "service_fault")
    assert "made up" not in refused.message.text
    assert heard == (session_id_for(MAC_CHANNEL, "req-kept"),)
    assert code == 0


_KEPT_START: JsonObject = {
    "text": "Hello.",
    "mode": None,
    "request_id": "req-kept",
}


async def _waiting_heard(watch: Watch) -> tuple[str, ...]:
    # The sessions of the first messages the hub tells are waiting; the
    # bound fails a signal never told.
    async with asyncio.timeout(REAL_BOUND_S):
        while True:
            message = await watch.stream.next()
            assert message is not None, "the stream ended"
            if (
                isinstance(message, WatchSignalParams)
                and isinstance(message.signal, WaitingSignal)
                and message.signal.messages
            ):
                return tuple(each.session.id for each in message.signal.messages)


def test_while_the_runs_a_kill_left_open_are_read_the_status_says_reading(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scene(made: Served) -> tuple[str, list[str], int]:
        go_on = _held_reading(monkeypatch)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        reading = (await _status(client)).status.state
        go_on.set()
        states = await _until_state(client, "serving")
        await client.close()
        stop_politely()
        return reading, states, await ended(running)

    reading, states, code = asyncio.run(scene(served(short_tmp)))
    assert code == 0
    assert reading == "reading"
    assert set(states) <= {"reading", "serving"}


def test_a_fault_while_reading_ends_the_service_before_any_lane_starts(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    intakes: list[object] = []

    async def no_intake(intake: object) -> None:
        intakes.append(intake)

    monkeypatch.setattr(service, "run_chat_intake", no_intake)

    async def scene(made: Served) -> tuple[object, int]:
        go_on = _held_reading(monkeypatch)
        monkeypatch.setattr(service, "link_status", _failed_status)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        refused = await client.read("status.get", {})
        go_on.set()
        return refused, await ended(running)

    refused, code = asyncio.run(scene(served(short_tmp)))
    assert isinstance(refused, Refusal) and refused.reason == "service_fault"
    assert code == EXIT_STORE
    assert intakes == []


def test_a_fault_under_the_link_while_serving_ends_the_service_with_74(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scene(made: Served) -> tuple[object, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        await _until_state(client, "serving")
        # The intake's first call shows the lanes run.
        await until(lambda: bool(made.api.calls), "start its intake")
        monkeypatch.setattr(service, "link_status", _failed_status)
        refused = await client.read("status.get", {})
        return refused, await ended(running)

    refused, code = asyncio.run(scene(served(short_tmp)))
    assert isinstance(refused, Refusal)
    assert (refused.kind, refused.reason) == ("fatal", "service_fault")
    assert code == EXIT_STORE


def test_a_phone_message_and_the_turn_it_starts_are_signalled_to_the_link(
    short_tmp: Path,
) -> None:
    # The model is held, so the first message's turn stays open and the
    # lane takes no other message until it is released.
    made = served(short_tmp, held=True)
    heard: list[Signal] = []

    def heard_of[T](kind: type[T]) -> list[T]:
        return [signal for signal in heard if isinstance(signal, kind)]

    def waiting_texts() -> list[list[str]]:
        return [
            [found.message.text.text for found in signal.messages]
            for signal in heard_of(WaitingSignal)
        ]

    def working() -> list[tuple[str, ...]]:
        return [
            tuple(found.session for found in signal.status.working)
            for signal in heard_of(StatusSignal)
        ]

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: bool(made.signals), "open its stores")
        hub = made.signals[-1]
        status = status_record(FACTS, reading=False, results_waiting=0, keep_here=False)
        hub.join(hearing(heard), status, (), {})
        made.api.message("Hello.")
        await until(lambda: any(working()), "signal the lane took it")
        [session] = next(found for found in working() if found)
        await until(
            lambda: QueueSignal(session=session, ahead=0) in heard,
            "signal a worker has it",
        )
        made.api.message("And the dentist.")
        await until(lambda: ["And the dentist."] in waiting_texts(), "signal it waits")
        made.model.release()
        await until(lambda: working()[-1:] == [()], "signal the lane put it down")
        await until(lambda: waiting_texts()[-1:] == [[]], "signal none waits")
        # The sender spaces its messages on the service's own clock.
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Answer 2.")),
            made.clock,
            "send the second answer",
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0


def test_what_a_model_thinks_is_signalled_to_the_link(short_tmp: Path) -> None:
    thought = dataclasses.replace(REASONING, text="A made-up thought.")

    def choose(request: ModelRequest) -> ScriptedReply:
        del request
        return ScriptedReply((thought, TextPart("Up.")), "end", USAGE)

    made = served(short_tmp, choose, held=True)
    heard: list[Signal] = []

    def thinking() -> list[str]:
        told = [signal for signal in heard if isinstance(signal, ThinkingSignal)]
        return [s.thinking.text.text for s in told if s.thinking.until is not None]

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: bool(made.signals), "open its stores")
        status = status_record(FACTS, reading=False, results_waiting=0, keep_here=False)
        made.signals[-1].join(hearing(heard), status, (), {})
        made.api.message("Hello.")
        await until(lambda: made.model.begun == 1, "ask the model")
        made.model.release()
        await until(lambda: thinking() == [thought.text], "signal the thinking")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0


def test_a_reply_is_signalled_to_the_link_as_the_model_writes_it(
    short_tmp: Path,
) -> None:
    # The model is held, so the turn waits between its start and its text.
    made = served(short_tmp, held=True)
    heard: list[Signal] = []

    def written() -> list[tuple[int, str]]:
        return [
            (signal.step, signal.text.text)
            for signal in heard
            if isinstance(signal, WritingSignal)
        ]

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: bool(made.signals), "open its stores")
        hub = made.signals[-1]
        status = status_record(FACTS, reading=False, results_waiting=0, keep_here=False)
        hub.join(hearing(heard), status, (), {})
        made.api.message("Hello.")
        await until(lambda: (1, "") in written(), "signal the model thinks")
        made.model.release()
        await until(lambda: (1, "Answer 1.") in written(), "signal its whole text")
        sources = {s.text.source for s in heard if isinstance(s, WritingSignal)}
        assert sources == {"model"}
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0


def test_the_status_is_gathered_again_about_once_a_minute(short_tmp: Path) -> None:
    made = served(short_tmp)
    asked_at: list[float] = []

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        # The link says all of the status is new as it starts, before this.
        await ticking(made)
        hub = made.signals[-1]
        hub.status_changed = lambda: asked_at.append(made.clock.monotonic())
        await until_in_time(lambda: len(asked_at) >= 3, made.clock, "ask twice")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    # Nothing else changes the status of a service with no message, so
    # each ask is the ticker's: one every fourth tick of 15 seconds.
    gaps = {later - earlier for earlier, later in itertools.pairwise(asked_at)}
    assert gaps == {STATUS_TICKS * TICK_S}


@dataclasses.dataclass(frozen=True)
class _MadeUpParts:
    """A capability's own parts, made up for the test."""

    service: RunningService


@dataclasses.dataclass(frozen=True)
class _MadeUpBuilt:
    """Stands in for a part `app/main.py` builds for a wire."""


def test_the_service_runs_every_wire_and_its_handlers_find_the_parts(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    heard: list[WireSources] = []
    contexts: list[LinkContext] = []

    def made_up(sources: WireSources) -> _MadeUpParts:
        heard.append(sources)
        assert sources.service is not None
        return _MadeUpParts(sources.service)

    def serves_nothing(_: WireSources) -> None:
        return None

    settings_file = made.folder / "made-up-settings.toml"
    # Two wires that give nothing, as a wire that cannot serve here does.
    built = _MadeUpBuilt()
    bench = InMemoryLedger()
    wiring = LinkWiring(
        settings_file,
        (made_up, serves_nothing, serves_nothing),
        built=OwnParts([built]),
        bench_ledger=bench,
    )
    parts = dataclasses.replace(made.parts, wiring=wiring)

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        client, _ = await _hello(made)
        await client.close()
        stop_politely()
        return await ended(running)

    with patch.object(service, "LinkService", linked):
        assert asyncio.run(scene()) == 0
    [sources] = heard
    assert sources.settings_file == settings_file
    assert sources.folder == made.folder
    assert sources.config == made.config
    assert sources.code_revision == REVISION
    assert sources.configs is parts.configs
    assert sources.rollout is parts.rollout
    assert sources.built.find(_MadeUpBuilt) is built
    assert sources.bench_ledger is bench
    running = sources.service
    assert isinstance(running, RunningService)
    assert running.parts is parts
    assert running.safe is False
    assert running.opened.stores.log is sources.stores.log
    # A cap put in the holder is the one the day's tally counts against.
    running.day_caps.put(DayCaps(7_000_000, 9))
    assert running.caps.caps == DayCaps(7_000_000, 9)
    assert running.day_zone().key == "UTC"
    [context] = contexts
    assert context.own.get(_MadeUpParts).service is running


class _Refusing:
    """A model's server on this Mac that never answers."""

    async def health(self) -> Failure | None:
        return Failure(
            kind="unavailable", effect="none", message="Refused.", source="local"
        )


class _Answering:
    """A model's server on this Mac that answers."""

    async def health(self) -> Failure | None:
        return None


def test_the_running_service_tells_which_model_on_this_mac_is_down(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    check = _Refusing()
    heard: list[RunningService] = []

    def made_up(sources: WireSources) -> None:
        assert sources.service is not None
        heard.append(sources.service)

    # A config you switched to after this one, whose routes call two models on
    # this Mac. Each is told by its own name, and one never answers.
    variant = variant_of(made.config)
    local = next(entry for entry in variant.models if entry.name == "local")
    larger = dataclasses.replace(local.profile, model="local-large")
    second = dataclasses.replace(local, name="local-large", profile=larger)
    models = (*variant.models, second)
    names = ("local", "local-large")
    routes = tuple(dataclasses.replace(r, models=names) for r in variant.routes)
    both = config_record(dataclasses.replace(variant, models=models, routes=routes))
    stored = asyncio.run(made.parts.configs.put(both))
    assert isinstance(stored, str), stored
    append(made, override(stored, own_id(made)))
    health = {"local": check, "local-large": _Answering()}

    def with_local(config: Config) -> ModelSet:
        return dataclasses.replace(made.parts.models(config), health=health)

    wiring = LinkWiring(made.folder / "made-up-settings.toml", (made_up,))
    place = made.parts.place.servers["local"]
    parts = dataclasses.replace(
        made.parts,
        wiring=wiring,
        models=with_local,
        servers_now=lambda: {"local-large": place},
    )
    downs: list[Mapping[str, datetime]] = []

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        client, _ = await _hello(made)
        [service_now] = heard
        downs.append(service_now.models_down())
        await until_in_time(
            lambda: bool(service_now.models_down()), made.clock, "see it down"
        )
        downs.append(service_now.models_down())
        await client.close()
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    [running] = heard
    assert running.model_health().keys() == health.keys()
    first, later = downs
    assert first == {}
    assert list(later) == ["local"]


def test_the_improvement_calls_get_the_loop_main_built(short_tmp: Path) -> None:
    made = served(short_tmp)
    contexts: list[LinkContext] = []
    gone = Failure(
        kind="invalid_input", effect="none", message="Made up.", source="bench"
    )
    built = LoopBuilt(
        lambda: gone,
        OwnFolder(made.folder / "own", made.folder / "folder_written"),
        CountingIds("loop"),
        no_try,
    )
    wiring = LinkWiring(
        made.folder / "settings.toml",
        WIRES,
        OwnParts([built, no_checks(), HostedClients(no_client)]),
    )
    parts = dataclasses.replace(made.parts, wiring=wiring)

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        client, _ = await _hello(made)
        await client.close()
        stop_politely()
        return await ended(running)

    with patch.object(service, "LinkService", linked):
        assert asyncio.run(scene()) == 0
    [context] = contexts
    found = context.own.get(ImprovementParts)
    assert (found.read, found.folder) == (built.read, built.folder)
    assert found.ids is built.ids


def test_a_service_with_no_wiring_gives_its_handlers_no_parts(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    contexts: list[LinkContext] = []

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        await client.close()
        stop_politely()
        return await ended(running)

    with patch.object(service, "LinkService", linked):
        assert asyncio.run(scene()) == 0
    [context] = contexts
    assert context.own.find(_MadeUpParts) is None


def test_the_folders_and_search_wires_read_the_service_s_database(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    contexts: list[LinkContext] = []
    wiring = LinkWiring(made.folder / "made-up-settings.toml", WIRES, no_providers())
    parts = dataclasses.replace(made.parts, wiring=wiring)

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    async def scene() -> tuple[object, object, object, int]:
        running = asyncio.ensure_future(run_service(made.config, parts))
        client, _ = await _hello(made)
        [context] = contexts
        read = await context.own.get(FolderParts).store.all()
        # A search reads the same database, wired in the service too.
        search = context.own.get(SearchParts)
        found = await search.sessions.names(("word",), 1)
        links = await search.links.linked_from(ThingName("chat", "sess-a"))
        await client.close()
        stop_politely()
        return read, found, links, await ended(running)

    with patch.object(service, "LinkService", linked):
        assert asyncio.run(scene()) == ((), (), (), 0)
    [context] = contexts
    assert context.own.get(FolderParts).ids is parts.ids


def test_a_trace_is_looked_for_in_the_viewer_the_service_was_given(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    contexts: list[LinkContext] = []
    viewer = InMemoryTraceViewer()
    wiring = LinkWiring(
        made.folder / "made-up-settings.toml",
        WIRES,
        OwnParts([no_checks(), HostedClients(no_client)]),
    )

    def viewer_at(address: str) -> InMemoryTraceViewer:
        del address
        return viewer

    parts = dataclasses.replace(made.parts, wiring=wiring, trace_viewer=viewer_at)

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        client, _ = await _hello(made)
        await client.close()
        stop_politely()
        return await ended(running)

    with patch.object(service, "LinkService", linked):
        assert asyncio.run(scene()) == 0
    [context] = contexts
    traces = context.own.get(DeveloperParts).traces
    assert traces is not None and traces.parts.viewer is not None
    assert traces.parts.viewer("http://127.0.0.1:6006") is viewer


def test_the_move_s_wire_reads_the_paired_phone_at_each_move(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    heard: list[RunningService] = []
    contexts: list[LinkContext] = []

    def running_of(sources: WireSources) -> None:
        assert sources.service is not None
        heard.append(sources.service)

    # Every wire the service runs, so a move's left out of them is caught.
    wires = (running_of, *WIRES)
    wiring = LinkWiring(made.folder / "made-up-settings.toml", wires, no_providers())
    parts = dataclasses.replace(made.parts, wiring=wiring)

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        client, _ = await _hello(made)
        await client.close()
        stop_politely()
        return await ended(running)

    with patch.object(service, "LinkService", linked):
        assert asyncio.run(scene()) == 0
    [running], [context] = heard, contexts
    moves = context.own.get(ReplyPlaceParts)
    assert moves.conversations is running.opened.conversations
    assert moves.question_of == running.questions.of
    assert moves.show_again == running.sender.show_again
    running.settings.put(
        dataclasses.replace(running.settings.get(), telegram_user_id=None)
    )
    assert moves.phone() is None
    running.settings.put(
        dataclasses.replace(running.settings.get(), telegram_user_id=4242)
    )
    assert moves.phone() == "chat:4242"
    # The kept things are wired in the service too, and emptying a chat
    # clears the audit's packets in the store's own folder.
    kept = context.own.get(KeptThings)
    packets = Path(made.config.store.dir) / AUDIT_FOLDER / "sess-gone"
    packets.mkdir(parents=True)
    assert kept.remove_packets("sess-gone")
    assert not packets.exists()


def test_the_settings_mark_shows_the_draft_of_the_settings_file_the_service_read(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def offered() -> tuple[str, ...]:
        return ("link", "settings")

    monkeypatch.setattr(service, "listed_capabilities", offered)
    made = served(short_tmp)
    settings_file = Path(settings(short_tmp))
    parts = dataclasses.replace(made.parts, wiring=LinkWiring(settings_file, ()))

    async def scene() -> tuple[object, int]:
        running = asyncio.ensure_future(run_service(made.config, parts))
        client, _ = await _hello(made)
        read = await client.read("settings.get", {})
        await client.close()
        stop_politely()
        return read, await ended(running)

    read, code = asyncio.run(scene())
    assert code == 0
    assert isinstance(read, dict), read
    versions = asyncio.run(versions_shown(settings_file, parts.rollout, draft_now))
    assert not isinstance(versions, Failure), versions
    owner = read_owner(made.folder)
    assert not isinstance(owner, Failure), owner
    assert read["rev"] == settings_mark(owner, versions)
    assert read["rev"] != settings_mark(owner, None)


def test_keeping_all_work_here_is_switched_through_the_link_with_no_restart(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Privacy is built but not listed until all of its calls are, so the
    # link offers it here as a client of a later service would see it.
    def offered() -> tuple[str, ...]:
        return ("link", "privacy")

    monkeypatch.setattr(service, "listed_capabilities", offered)

    async def switched(client: OwnerSocketClient, on: bool, n: int) -> object:
        read = await client.read("privacy.keep_here", {})
        assert not isinstance(read, Refusal), read
        params: JsonObject = {"on": on, "request_id": f"req-{n}"}
        if not on:
            params = {**params, "held_hash": read["held_hash"]}
        asked = await client.act("privacy.set_keep_here", params)
        assert isinstance(asked, Refusal) and asked.challenge is not None, asked
        confirm: JsonObject = {"challenge": asked.challenge.id}
        if asked.challenge.level == "strong":
            proof: JsonObject = {"kind": "presence", "by": "touch_id"}
            confirm = {**confirm, "proof": proof}
        return await client.act("privacy.set_keep_here", {**params, "confirm": confirm})

    async def scene(made: Served) -> tuple[list[bool], Owner | Failure, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        seen = [(await _status(client)).status.keep_here]
        assert isinstance(await switched(client, True, 1), dict)
        seen.append((await _status(client)).status.keep_here)
        on = read_owner(made.folder)
        assert isinstance(await switched(client, False, 2), dict)
        seen.append((await _status(client)).status.keep_here)
        await client.close()
        stop_politely()
        return seen, on, await ended(running)

    made = served(short_tmp, paired=False)
    wiring = LinkWiring(made.folder / "made-up-settings.toml", (wire_privacy,))
    made = dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, wiring=wiring)
    )
    seen, on, code = asyncio.run(scene(made))
    assert code == 0
    assert seen == [False, True, False]
    assert isinstance(on, Owner) and on.keep_here
    assert read_owner(made.folder) == Owner()


def test_the_mac_is_held_awake_by_your_setting_and_not_while_all_is_paused(
    short_tmp: Path,
) -> None:
    did: list[str] = []

    def keep_awake() -> Callable[[], None]:
        did.append("held")
        return lambda: did.append("let go")

    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        await until(lambda: bool(did), "held at the start")
        for n, call in enumerate(("work.pause", "work.resume")):
            assert isinstance(await client.act(call, {"request_id": f"r{n}"}), dict)
        read = await client.read("settings.get", {})
        assert not isinstance(read, Refusal), read
        off: JsonObject = {"stay_awake": False, "rev": read["rev"], "request_id": "r9"}
        assert isinstance(await client.act("settings.set", off), dict)
        await client.close()
        stop_politely()
        return await ended(running)

    made = served(short_tmp)
    owner = read_owner(made.folder)
    assert isinstance(owner, Owner)
    write_owner(made.folder, dataclasses.replace(owner, stay_awake=True))
    wiring = LinkWiring(made.folder / "made-up-settings.toml", (wire_pause_work,))
    parts = dataclasses.replace(made.parts, wiring=wiring, keep_awake=keep_awake)
    assert asyncio.run(scene(dataclasses.replace(made, parts=parts))) == 0
    assert did == ["held", "let go", "held", "let go"]


def test_the_mac_may_sleep_in_safe_mode(short_tmp: Path) -> None:
    did: list[str] = []

    def keep_awake() -> Callable[[], None]:
        did.append("held")
        return lambda: None

    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        for n, call in enumerate(("work.pause", "work.resume")):
            assert isinstance(await client.act(call, {"request_id": f"r{n}"}), dict)
        await client.close()
        stop_politely()
        return await ended(running)

    made = safe_start(short_tmp)
    owner = read_owner(made.folder)
    assert isinstance(owner, Owner)
    write_owner(made.folder, dataclasses.replace(owner, stay_awake=True))
    wiring = LinkWiring(made.folder / "made-up-settings.toml", (wire_pause_work,))
    parts = dataclasses.replace(made.parts, wiring=wiring, keep_awake=keep_awake)
    assert asyncio.run(scene(dataclasses.replace(made, parts=parts))) == 0
    assert did == []


def test_all_work_is_paused_and_resumed_through_the_link_with_no_restart(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # What is told calls back a call on this Mac's model and wakes the lanes.
    told: list[RightOfWay] = []

    def look_at_pause(way: RightOfWay) -> None:
        told.append(way)

    monkeypatch.setattr(RightOfWay, "look_at_pause", look_at_pause)

    async def scene(made: Served) -> tuple[list[str | None], Owner | Failure, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        seen: list[str | None] = []
        assert isinstance(await client.act("work.pause", {"request_id": "r1"}), dict)
        seen.append((await _status(client)).status.paused_since)
        # A chat is answered all the same.
        made.api.message("Hello.")
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        on = read_owner(made.folder)
        assert isinstance(await client.act("work.resume", {"request_id": "r2"}), dict)
        seen.append((await _status(client)).status.paused_since)
        await client.close()
        stop_politely()
        return seen, on, await ended(running)

    made = served(short_tmp)
    wiring = LinkWiring(made.folder / "made-up-settings.toml", (wire_pause_work,))
    parts = dataclasses.replace(made.parts, wiring=wiring)
    seen, on, code = asyncio.run(scene(dataclasses.replace(made, parts=parts)))
    assert code == 0
    assert isinstance(on, Owner) and on.paused_since is not None
    assert seen == [on.paused_since, None]
    assert len(told) == 2


def test_a_run_under_the_switch_is_routed_as_kept_from_your_settings(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        stop_politely()
        return await ended(running)

    made = served(short_tmp)
    owner = Owner(OWNER_ID, ZONE, keep_here=True, keep_here_since=KEPT_SINCE)
    assert write_owner(made.folder, owner) is None
    assert asyncio.run(scene(made)) == 0
    events = every_event(made.folder)
    routes = [event.payload for event in events if event.type == "route_decided"]
    assert [(route["route_id"], route["kept_here"]) for route in routes] == [
        ("private", True)
    ]
    # The run itself is not made kept here: only where its model calls go.
    (started,) = [event for event in events if event.type == "run_started"]
    assert started.payload["kept_here"] is False
