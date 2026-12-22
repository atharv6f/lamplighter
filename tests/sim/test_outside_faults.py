"""The faults of the world outside the service: Telegram, the network, a long outage."""

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from lamplighter.app.job_ticker import LOCAL_MODEL_DOWN
from lamplighter.app.service import OFF_A_DAY
from lamplighter.core.event_types import NOTICE_SAVED
from lamplighter.ports import Event, Failure, ModelRequest, service_session_id
from tests.faults.plan import LONG_OUTAGE_S, Fault, FaultKind, FaultPlan
from tests.invariants import of
from tests.sim import simulate
from tests.sim.call_faults import CallFaults
from tests.sim.clock import START, SimClock
from tests.sim.faulty_parts import (
    TIMED_OUT,
    UNREACHED,
    LocalHealth,
    hosted_cut_off,
    local_cut_off,
)
from tests.sim.loop import LoopTime, VirtualLoop
from tests.sim.made_up_stretches import HOUR_S, asking
from tests.sim.outside import Outside, barrier_from, new_outside, put_outside_faults
from tests.sim.simulate import stretch_problems
from tests.sim.stretch import Stretch, StretchJob
from tests.sim.stretch_model import turn_step
from tests.sim_bot_api import Asleep, Offline, Refusal

_DOWN = (
    Fault("offline", 100.0, target="silent", size=50.0),
    Fault("model_down", 300.0, size=60.0),
)


def test_the_network_is_down_for_its_while_only() -> None:
    faults = CallFaults(_DOWN)
    assert faults.network_down(99.0) is None
    assert faults.network_down(100.0) == "silent"
    assert faults.network_down(149.0) == "silent"
    assert faults.network_down(150.0) is None
    # Neither is used up, and neither is the other's.
    assert faults.network_down(120.0) == "silent"
    assert not faults.local_model_down(120.0)


def test_the_model_on_the_mac_is_down_for_its_while_only() -> None:
    faults = CallFaults(_DOWN)
    assert not faults.local_model_down(299.0)
    assert faults.local_model_down(300.0)
    assert faults.local_model_down(359.0)
    assert not faults.local_model_down(360.0)
    assert faults.network_down(330.0) is None


def _request() -> ModelRequest:
    return ModelRequest(
        system=(),
        messages=(),
        tools=(),
        max_output=100,
        cache_hints=(),
        deadline_ms=90_000,
        retries=0,
    )


def _hosted_at(at_s: float, faults: tuple[Fault, ...]) -> tuple[Failure | None, float]:
    # How a hosted model's call at `at_s` fails, and how long it took.
    time = LoopTime()
    time.advance(at_s)
    clock = SimClock(time)
    loop = VirtualLoop(time)
    try:
        failed = loop.run_until_complete(
            hosted_cut_off(CallFaults(faults), clock, _request())
        )
    finally:
        loop.close()
    return failed, clock.monotonic() - at_s


def _local_at(at_s: float, faults: tuple[Fault, ...]) -> Failure | None:
    time = LoopTime()
    time.advance(at_s)
    return local_cut_off(CallFaults(faults), SimClock(time))


def test_a_hosted_model_is_cut_off_by_the_network() -> None:
    refused = (Fault("offline", 0.0, target="refused", size=50.0),)
    assert _hosted_at(10.0, refused) == (UNREACHED, 0.0)
    # A silent network gives no answer until the request's own time is out.
    silent = (Fault("offline", 0.0, target="silent", size=50.0),)
    assert _hosted_at(10.0, silent) == (TIMED_OUT, 90.0)
    assert _hosted_at(60.0, silent) == (None, 0.0)
    # The model on the Mac being down does not reach a hosted one.
    assert _hosted_at(10.0, (Fault("model_down", 0.0, size=50.0),)) == (None, 0.0)


def test_the_model_on_the_mac_is_cut_off_while_it_is_down() -> None:
    down = (Fault("model_down", 0.0, size=50.0),)
    assert _local_at(10.0, down) == UNREACHED
    assert _local_at(60.0, down) is None
    # The network does not reach the model on the Mac.
    assert (
        _local_at(10.0, (Fault("offline", 0.0, target="refused", size=50.0),)) is None
    )


def test_the_health_of_the_model_on_the_mac_follows_its_fault() -> None:
    time = LoopTime()
    health = LocalHealth(CallFaults(_DOWN), SimClock(time))
    time.advance(330.0)
    assert asyncio.run(health.health()) == UNREACHED
    time.advance(60.0)
    assert asyncio.run(health.health()) is None


def _booking() -> Stretch:
    return asking([("telegram", "book", "yes"), ("terminal", "post", "yes")])


def test_telegram_s_faults_are_put_in_its_world(root: Path) -> None:
    outside = new_outside(_booking(), root)
    put_outside_faults(
        outside,
        (
            Fault("telegram", 10.0, target="429", size=7.0),
            Fault("telegram", 20.0, target="409"),
            Fault("offline", 30.0, target="refused", size=40.0),
            Fault("lie", 40.0, target="call-1"),
            Fault("sleep", 50.0, size=60.0),
        ),
    )
    at = START + timedelta(seconds=10.0)
    assert outside.api.refusals == [
        Refusal(at, 429, 7),
        Refusal(at + timedelta(seconds=10.0), 409),
    ]
    assert outside.api.offline == [
        Offline(at + timedelta(seconds=20.0), 40.0, "refused")
    ]
    assert outside.api.asleep == [Asleep(at + timedelta(seconds=40.0), 60.0)]


def test_your_last_word_comes_after_every_fault(root: Path) -> None:
    outside = new_outside(_booking(), root)
    end = outside.stretch.barrier[0].at_s
    later = end + HOUR_S
    barrier_from(outside, later)
    assert [m.at_s for m in outside.stretch.barrier] == [later, later]
    at = START + timedelta(seconds=later)
    (last,) = [u for u in outside.api.updates if "[last-telegram]" in str(u.body)]
    assert last.available_at == at
    assert last.body["message"]["date"] == int(at.timestamp())
    assert last.update_id == max(u.update_id for u in outside.api.updates)
    typed = [t for t in outside.you.to_type if "[last-" in str(t.act)]
    assert [t.at for t in typed] == [at]
    # Every other message keeps its time.
    assert [u.available_at for u in outside.api.updates][:-1] == [
        START + timedelta(seconds=m.at_s)
        for m in outside.stretch.messages
        if m.place == "telegram"
    ]
    # A time sooner than the barrier's moves nothing back.
    barrier_from(outside, end)
    assert [m.at_s for m in outside.stretch.barrier] == [later, later]
    assert outside.api.updates[-1].available_at == at
    typed = [t for t in outside.you.to_type if "[last-" in str(t.act)]
    assert [t.at for t in typed] == [at]


def _run(root: Path, stretch: Stretch, faults: tuple[Fault, ...]) -> Outside:
    outside = new_outside(stretch, root)
    simulate.simulate(outside, FaultPlan(1, faults))
    assert stretch_problems(outside) == []
    return outside


def _received(outside: Outside, tag: str) -> Event:
    (received,) = [
        event
        for event in outside.saved().every_event()
        if event.type == "user_message"
        and str(event.payload["text"]).startswith(f"[{tag}]")
    ]
    return received


def _seconds_in(event: Event) -> float:
    return (datetime.fromisoformat(event.at) - START).total_seconds()


@pytest.mark.parametrize("code", ["429", "409", "500"])
def test_an_error_from_telegram_is_ridden_out(root: Path, code: str) -> None:
    wait = 5.0 if code == "429" else None
    fault = Fault("telegram", 2 * HOUR_S, target=code, size=wait)
    outside = _run(root, _booking(), (fault,))
    assert outside.api.refusals == []


@pytest.mark.parametrize("how", ["refused", "silent"])
def test_a_network_down_across_your_message_is_ridden_out(root: Path, how: str) -> None:
    fault = Fault("offline", 2 * HOUR_S - 60.0, target=how, size=HOUR_S)
    outside = _run(root, _booking(), (fault,))
    # Your message on Telegram waited there until the network came back,
    # and then was answered once.
    assert _seconds_in(_received(outside, "m1")) >= fault.at + HOUR_S
    replies = [row for row in outside.shown if row.text.startswith("[m1]")]
    assert [row.kind for row in replies] == ["reply"]


@pytest.mark.parametrize(
    ("how", "detail"), [("refused", "model_unavailable"), ("silent", "model_timeout")]
)
def test_a_hosted_model_cut_off_fails_its_run(
    root: Path, how: str, detail: str
) -> None:
    # Your message at the terminal comes while the network is down, so its
    # run's call to the hosted model fails, at once or at its time limit.
    fault = Fault("offline", 4 * HOUR_S - 60.0, target=how, size=HOUR_S)
    outside = _run(root, _booking(), (fault,))
    received = _received(outside, "m2")
    (failed,) = [
        end
        for end in of(outside.saved().events[received.session_id], "run_end")
        if end.payload["reason"] == "failed"
    ]
    assert failed.payload["detail"] == detail
    (request,) = [r for r, _ in outside.stays if turn_step(r) == ("m2", 0)]
    waited = request.deadline_ms / 1000 if how == "silent" else 0.0
    assert _seconds_in(failed) - _seconds_in(received) == waited


def _with_a_private_job() -> Stretch:
    job = StretchJob(
        job_id="job-1",
        every_minutes=60,
        daily_at=None,
        catch_up_hours=0,
        private=True,
        check="check-1",
        brief="[job-1] A made-up chore, number 1.",
    )
    return asking([("telegram", "book", "yes")], jobs=(job,))


def test_a_private_job_is_not_run_while_the_local_model_is_down(root: Path) -> None:
    fault = Fault("model_down", 2 * HOUR_S - 30.0, size=40 * 60.0)
    outside = _run(root, _with_a_private_job(), (fault,))
    started = [
        _seconds_in(event) / HOUR_S
        for event in outside.saved().every_event()
        if event.type == "run_started" and "check-1" in str(event.payload["check"])
    ]
    # The run due while the model was down is not started, nor moved on to
    # the hosted model: you are told, and the next hour's run goes ahead.
    assert sorted(started) == [1, 3, 4, 5, 6]
    assert all(stays for r, stays in outside.stays if turn_step(r) == ("job-1", 0))
    # It is told once, on the Mac, whose clients show it with no receipt,
    # so its row is sent there, and never shown on Telegram.
    why = f"not run, because {LOCAL_MODEL_DOWN}."
    told = [row for row in outside.saved().outbox if row.out.text.endswith(why)]
    assert [row.state for row in told] == ["sent"]
    assert not [out for out in outside.shown if out.text.endswith(why)]


def test_a_long_outage_loses_what_telegram_drops(root: Path) -> None:
    outside = new_outside(_booking(), root)
    sent: list[str] = []
    taken = outside.api.on_sent

    def on_sent(body: dict[str, Any], message_id: int) -> None:
        sent.append(str(body.get("text")))
        taken(body, message_id)

    outside.api.on_sent = on_sent
    outage = Fault("long_outage", HOUR_S, size=LONG_OUTAGE_S)
    simulate.simulate(outside, FaultPlan(1, (outage,)))
    assert stretch_problems(outside) == []
    assert outside.endings == ["stopped", "quiet"]
    assert outside.down_s == LONG_OUTAGE_S
    # Your message on Telegram waited past its day there and was dropped,
    # and the service, back after more than a day, says so.
    (lost,) = [u for u in outside.api.updates if "[m1]" in str(u.body)]
    assert outside.api.dropped == {lost.update_id}
    # It is told once, on the Mac: it needs nothing of you.
    notices = outside.saved().events[service_session_id()]
    told = [e.payload["text"] for e in notices if e.type == NOTICE_SAVED]
    assert told.count(OFF_A_DAY) == 1
    assert OFF_A_DAY not in sent
    # Your last word came once the outage was past.
    assert all(m.at_s >= HOUR_S + LONG_OUTAGE_S for m in outside.stretch.barrier)


@pytest.mark.parametrize(
    ("kind", "target"),
    [
        ("offline", "refused"),
        ("model_down", None),
        ("failure", "outbox"),
        ("sleep", None),
    ],
)
def test_your_last_word_waits_out_a_fault_past_the_stretch_s_end(
    root: Path, kind: FaultKind, target: str | None
) -> None:
    outside = new_outside(_booking(), root)
    fault = Fault(
        kind, outside.stretch.barrier[0].at_s - 60.0, target=target, size=HOUR_S
    )
    simulate.simulate(outside, FaultPlan(1, (fault,)))
    assert stretch_problems(outside) == []
    assert all(m.at_s >= fault.at + HOUR_S for m in outside.stretch.barrier)
    for tag in ("last-telegram", "last-terminal"):
        assert _seconds_in(_received(outside, tag)) >= fault.at + HOUR_S
