"""The link service: its answer to `link.hello`, its gates, and how a fault ends it."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable

import pytest

from lamplighter.adapters import NotifyingLog
from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryInbox
from lamplighter.app.link import (
    HelloFacts,
    LinkContext,
    LinkService,
    SignalHub,
    built_capabilities,
    listed_capabilities,
)
from lamplighter.app.link.chat_model import A_CHAT
from lamplighter.core import Wake
from lamplighter.core.link import status_record
from lamplighter.ports import (
    Event,
    Failure,
    NewEvent,
    owner_records,
    owner_wire,
    side_log_id,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import OwnerLink, Refusal, Watch, connection_ended
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
    OwnerFacts,
    Status,
)
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.link.signal_samples import hearing
from tests.link.test_status_record import FACTS
from tests.owner_link.service_link import runner_without_acts

HELLO = LinkHelloParams(protocols=(1,), client=ClientInfo(name="test", version="0.1"))
FACTS_AT_START = HelloFacts(
    role="trial",
    code_revision="0a1b2c3",
    owner=lambda: OwnerFacts(zone="Europe/Lisbon", phone_paired=True),
    other_version="The service runs a different version of this program.",
)
STATUS = status_record(FACTS, reading=False, results_waiting=0, keep_here=False)
# A fault is handed on at once; the bound turns a lost one into a failure, not a hang.
_BOUND_S = 5.0
MADE_UP_FAILURE = Failure(
    kind="unavailable", effect="none", message="made-up disk error", source="test"
)

type StatusSource = Callable[[], Awaitable[Status | Failure]]


async def _status() -> Status | Failure:
    return STATUS


def _service(
    status: StatusSource = _status, left_out: tuple[str, ...] = ()
) -> tuple[LinkService, InMemoryEventLog]:
    log = InMemoryEventLog({}, 200_000)
    hub = SignalHub()
    context = LinkContext(
        log=log,
        status=status,
        inbox=InMemoryInbox(200_000),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log)),
        settings=settings_parts(),
        operations=no_long_work(hub),
    )
    runner = runner_without_acts(context)
    listed = tuple(name for name in listed_capabilities() if name not in left_out)
    return LinkService(context, FACTS_AT_START, listed, runner), log


async def _greeted(service: LinkService) -> tuple[OwnerLink, LinkHelloReturns]:
    connection = service.connect()
    hello = await connection.hello(HELLO)
    assert isinstance(hello, LinkHelloReturns), hello
    return connection, hello


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert (found.reason, found.message.source) == (reason, "harness"), found
    return found


# What the service offers. Their order says nothing: it is that of the
# contract's files, and a client asks only whether one is there.
OFFERED = (
    "link",
    "watch",
    "notices",
    "operations",
    "sessions",
    "artifacts",
    "images",
    "files",
    "run_record",
    "undo",
    "reply_place",
    "links",
    "manage_sessions",
    "modes",
    "chat_model",
    "safe_mode_messages",
    "folders",
    "disk_folders",
    "page_layouts",
    "jobs",
    "job_edit",
    "checks",
    "audit",
    "rehearsal",
    "memory",
    "memory_test",
    "deleted",
    "skills",
    "skill_adding",
    "improvement",
    "configs",
    "experiments",
    "coding",
    "connectors",
    "sites",
    "settings",
    "rules",
    "models",
    "usage",
    "privacy",
    "protections",
    "signed_confirmation",
    "secrets",
    "pause_work",
    "phone",
    "developer",
    "reruns",
    "self_tests",
)


def test_hello_says_what_this_service_is_and_lists_what_it_offers() -> None:
    service, _ = _service()
    _, hello = asyncio.run(_greeted(service))
    assert sorted(hello.capabilities) == sorted(OFFERED)
    assert dataclasses.replace(hello, capabilities=()) == LinkHelloReturns(
        protocol=1,
        minor=owner_records.MINOR,
        role="trial",
        capabilities=(),
        limits=owner_records.LinkLimits(
            frame_bytes=1_048_576, page=200, text_chars=16_000
        ),
        owner=OwnerFacts(zone="Europe/Lisbon", phone_paired=True),
        proofs=("presence", "code"),
        code_revision="0a1b2c3",
    )


def test_hello_gives_your_facts_as_they_are_at_each_hello() -> None:
    service, _ = _service()
    facts = [OwnerFacts(zone=None, phone_paired=False)]
    service.facts = dataclasses.replace(service.facts, owner=lambda: facts[0])
    _, before = asyncio.run(_greeted(service))
    facts[0] = OwnerFacts(zone="Asia/Tokyo", phone_paired=False)
    _, after = asyncio.run(_greeted(service))
    assert (before.owner.zone, after.owner.zone) == (None, "Asia/Tokyo")


def test_each_built_capability_whose_needs_are_built_is_listed() -> None:
    # Every capability built so far has its needs built: the sessions,
    # the coding the repositories need, the settings the rules, the models
    # and usage need, and the page of protections your keys need, which
    # says whether the signed confirmation is on.
    assert sorted(built_capabilities()) == sorted(OFFERED)
    assert listed_capabilities() == built_capabilities()


@pytest.mark.parametrize("name", ["", "x" * 257])
def test_a_client_whose_name_cannot_be_saved_is_refused_at_hello(name: str) -> None:
    async def scene() -> tuple[object, object]:
        connection = _service()[0].connect()
        odd = dataclasses.replace(HELLO, client=ClientInfo(name=name, version="0.1"))
        return await connection.hello(odd), await connection.hello(HELLO)

    refused, then = asyncio.run(scene())
    _refused(refused, "bad_request")
    assert isinstance(then, LinkHelloReturns)


def test_the_name_that_a_chat_acts_under_is_refused_at_hello() -> None:
    async def scene() -> object:
        client = ClientInfo(name=A_CHAT, version="0.1")
        connection = _service()[0].connect()
        return await connection.hello(dataclasses.replace(HELLO, client=client))

    _refused(asyncio.run(scene()), "bad_request")


def test_a_version_the_service_does_not_speak_is_refused_with_what_to_run() -> None:
    async def scene() -> tuple[object, object]:
        connection = _service()[0].connect()
        refused = await connection.hello(
            LinkHelloParams(protocols=(2,), client=HELLO.client)
        )
        return refused, await connection.hello(HELLO)

    refused, then = asyncio.run(scene())
    assert _refused(refused, "version_not_spoken").message.text == (
        "The service runs a different version of this program."
    )
    # The connection goes on: the client may say hello again.
    assert isinstance(then, LinkHelloReturns)


def test_the_status_carries_the_log_s_place_from_before_it_was_read() -> None:
    log_of: list[InMemoryEventLog] = []

    async def status() -> Status | Failure:
        # An event saved while the status is read: at_pos must not cover it.
        appended = await log_of[0].append(
            "sess-a", [NewEvent(type="note", v=1, payload={}, at=STATUS.now)], 0
        )
        assert not isinstance(appended, Failure), appended
        return STATUS

    service, log = _service(status)
    log_of.append(log)

    async def scene() -> object:
        connection, _ = await _greeted(service)
        return await connection.read("status.get", {})

    found = asyncio.run(scene())
    assert isinstance(found, dict)
    assert found["at_pos"] == 0
    assert found["revs"] == {}
    assert found["status"] == owner_wire.to_wire(STATUS)


@pytest.mark.parametrize(
    ("kind", "call", "params", "reason"),
    [
        ("read", "made_up.call", {}, "not_offered"),
        # A read sent as an act, and an act sent as a read.
        ("act", "status.get", {"request_id": "q1"}, "not_offered"),
        ("read", "session.send", {}, "not_offered"),
        # Known, but its capability is not listed: this service leaves the
        # reruns out.
        ("read", "record.compare", {}, "not_offered"),
        ("act", "rerun.ask_again", {"request_id": "q1"}, "not_offered"),
        # Listed, with params that do not fit.
        ("read", "status.get", {"made_up": 1}, "bad_request"),
    ],
)
def test_each_gate_refuses_and_the_connection_goes_on(
    kind: str, call: str, params: JsonObject, reason: str
) -> None:
    service, _ = _service(left_out=("reruns",))

    async def scene() -> tuple[object, object, bool]:
        connection, _ = await _greeted(service)
        method = connection.read if kind == "read" else connection.act
        refused = await method(call, params)
        after = await connection.read("status.get", {})
        failed = asyncio.ensure_future(service.until_failed())
        await asyncio.sleep(0)
        failed.cancel()
        return refused, after, failed.done() and not failed.cancelled()

    refused, after, failed = asyncio.run(scene())
    assert _refused(refused, reason).effect == "none"
    assert isinstance(after, dict), after
    # A client's mistake never ends the service.
    assert not failed


def test_a_call_before_hello_ends_the_connection() -> None:
    async def scene() -> list[object]:
        connection = _service()[0].connect()
        return [
            await connection.read("status.get", {}),
            await connection.hello(HELLO),
            await connection.watch(None),
        ]

    first, *after = asyncio.run(scene())
    _refused(first, "bad_request")
    assert after == [connection_ended(), connection_ended()]


def test_the_watch_is_offered_and_opens_on_its_snapshot() -> None:
    async def scene() -> object:
        connection, _ = await _greeted(_service()[0])
        return await connection.watch(None)

    watch = asyncio.run(scene())
    assert isinstance(watch, Watch), watch
    assert watch.snapshot.attention == ()


def test_a_failed_store_is_a_fault_with_no_detail_and_ends_the_service() -> None:
    async def failing() -> Status | Failure:
        return MADE_UP_FAILURE

    service, _ = _service(failing)

    async def scene() -> tuple[object, Failure]:
        connection, _ = await _greeted(service)
        refused = await connection.read("status.get", {})
        return refused, await asyncio.wait_for(service.until_failed(), _BOUND_S)

    refused, failure = asyncio.run(scene())
    found = _refused(refused, "service_fault")
    assert (found.kind, found.effect) == ("fatal", "none")
    assert "disk" not in found.message.text
    assert failure == MADE_UP_FAILURE


def test_an_exception_in_a_handler_is_raised_for_the_service_to_end_on() -> None:
    async def broken() -> Status | Failure:
        raise ValueError("a made-up bug")

    service, _ = _service(broken)

    async def scene() -> object:
        connection, _ = await _greeted(service)
        refused = await connection.read("status.get", {})
        _refused(refused, "service_fault")
        return await asyncio.wait_for(service.until_failed(), _BOUND_S)

    with pytest.raises(ValueError, match="a made-up bug"):
        asyncio.run(scene())


def test_the_first_fault_is_the_one_the_service_ends_on() -> None:
    faults: list[Failure | Exception] = [MADE_UP_FAILURE, ValueError("a later bug")]

    async def failing() -> Status | Failure:
        fault = faults.pop(0)
        if isinstance(fault, Exception):
            raise fault
        return fault

    service, _ = _service(failing)

    async def scene() -> Failure:
        connection, _ = await _greeted(service)
        for _ in range(2):
            _refused(await connection.read("status.get", {}), "service_fault")
        return await asyncio.wait_for(service.until_failed(), _BOUND_S)

    assert asyncio.run(scene()) == MADE_UP_FAILURE


def test_the_link_ends_on_a_failed_gathering_of_a_signal() -> None:
    async def failing() -> Status | Failure:
        return MADE_UP_FAILURE

    service, _ = _service(failing)

    async def scene() -> Failure:
        running = asyncio.ensure_future(service.until_failed())
        service.context.signals.join(hearing([]), STATUS, (), {})
        return await asyncio.wait_for(running, _BOUND_S)

    assert asyncio.run(scene()) == MADE_UP_FAILURE


def test_a_link_run_again_after_a_fault_waits_for_a_fault_of_its_own() -> None:
    answers: list[Status | Failure] = [MADE_UP_FAILURE, STATUS]

    async def failing_once() -> Status | Failure:
        return answers.pop(0) if answers else STATUS

    service, _ = _service(failing_once)

    async def scene() -> tuple[Failure, object, bool]:
        connection, _ = await _greeted(service)
        _refused(await connection.read("status.get", {}), "service_fault")
        first = await asyncio.wait_for(service.until_failed(), _BOUND_S)
        # Safe mode runs the link again once its rest is over.
        again = asyncio.ensure_future(service.until_failed())
        answered = await connection.read("status.get", {})
        for _ in range(5):
            await asyncio.sleep(0)
        waiting = not again.done()
        again.cancel()
        await asyncio.gather(again, return_exceptions=True)
        return first, answered, waiting

    first, answered, waiting = asyncio.run(scene())
    assert first == MADE_UP_FAILURE
    assert not isinstance(answered, Refusal), answered
    assert waiting


def test_a_link_run_again_tells_what_a_failed_gathering_left_untold() -> None:
    later = dataclasses.replace(STATUS, state="reading")
    answers: list[Status | Failure] = [MADE_UP_FAILURE, later]

    async def failing_once() -> Status | Failure:
        return answers.pop(0) if answers else later

    service, _ = _service(failing_once)
    heard: list[owner_records.Signal] = []

    async def scene() -> Failure:
        service.context.signals.join(hearing(heard), STATUS, (), {})
        first = await asyncio.wait_for(service.until_failed(), _BOUND_S)
        again = asyncio.ensure_future(service.until_failed())
        while not heard:
            await asyncio.sleep(0)
        again.cancel()
        await asyncio.gather(again, return_exceptions=True)
        return first

    assert asyncio.run(asyncio.wait_for(scene(), _BOUND_S)) == MADE_UP_FAILURE
    assert heard == [owner_records.StatusSignal(status=later)]


def test_the_link_ends_on_a_failed_read_of_the_feed_and_stops_the_feed() -> None:
    class FailingTail(InMemoryEventLog):
        async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
            return MADE_UP_FAILURE

    log = FailingTail({}, 200_000)
    hub = SignalHub()
    context = LinkContext(
        log=log,
        status=_status,
        inbox=InMemoryInbox(200_000),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log)),
        settings=settings_parts(),
        operations=no_long_work(hub),
    )
    service = LinkService(
        context, FACTS_AT_START, listed_capabilities(), runner_without_acts(context)
    )

    async def scene() -> Failure:
        return await asyncio.wait_for(service.until_failed(), _BOUND_S)

    assert asyncio.run(scene()) == MADE_UP_FAILURE


def test_the_feed_runs_while_the_link_does_and_stops_with_it() -> None:
    wake = Wake()
    log = NotifyingLog(InMemoryEventLog({}, 200_000), wake.wake)
    hub = SignalHub()
    context = LinkContext(
        log=log,
        status=_status,
        inbox=InMemoryInbox(200_000),
        feed=quiet_feed(log, wake=wake),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log)),
        settings=settings_parts(),
        operations=no_long_work(hub),
    )
    service = LinkService(
        context, FACTS_AT_START, listed_capabilities(), runner_without_acts(context)
    )
    heard: list[int] = []
    context.feed.join(lambda message: heard.append(message.pos))
    started = NewEvent(
        type="session_started",
        v=2,
        payload={"channel": "terminal", "conversation": "s" * 64, "mode": None},
        at="2026-12-01T09:00:00.000Z",
    )

    async def scene() -> bool:
        running = asyncio.ensure_future(service.until_failed())
        await asyncio.sleep(0)
        assert await log.append("s" * 64, [started], 0) == 1
        while not heard:
            await asyncio.sleep(0)
        running.cancel()
        await asyncio.gather(running, return_exceptions=True)
        # Once the link has stopped, a save that changes the session
        # reaches no listener.
        mode = NewEvent(
            type="mode_changed",
            v=1,
            payload={
                "session": "s" * 64,
                "to": "ask",
                "was": None,
                "by": "you",
                "client": "made-up client",
            },
            at="2026-12-01T09:00:01.000Z",
        )
        assert await log.append(side_log_id("s" * 64), [mode], 0) == 1
        for _ in range(20):
            await asyncio.sleep(0)
        return True

    assert asyncio.run(asyncio.wait_for(scene(), _BOUND_S))
    assert heard == [1]
