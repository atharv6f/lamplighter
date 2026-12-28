"""What the service watches at each tick: the heartbeat ping and the programs by it."""

import asyncio
import dataclasses
import logging
import time
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters.heartbeat_ping import HeartbeatPing
from lamplighter.adapters.telegram.channel import (
    TAKEN_AFTER_S,
    TAKEN_NOTICE,
    TAKEN_WAIT_S,
)
from lamplighter.app import service
from lamplighter.app.config import Config
from lamplighter.app.health_watch import DOWN_AFTER_TICKS, HealthWatch
from lamplighter.app.heartbeat_file import write_heartbeat
from lamplighter.app.heartbeat_watch import LOG_EVERY_S, PING_EVERY_S, HeartbeatWatch
from lamplighter.app.model_set import ModelSet
from lamplighter.app.service import run_service
from lamplighter.app.ticker import TICK_S
from lamplighter.core import Health, Held
from lamplighter.ports import Failure, HealthCheck, service_session_id
from tests.fake_clock import START, FakeClock
from tests.fake_telling import FakeTelling
from tests.ladder_kit import SteeredHealth
from tests.saved_notices import notices_in
from tests.service_kit import (
    Served,
    ended,
    sent_starting,
    served,
    stop_politely,
    until,
    until_in_time,
)
from tests.test_heartbeat_ping import URL, made_up
from tests.test_safe_mode import safe_start
from tests.test_service_run_config import every_event

# More refusals than ten minutes of polls, one each `TAKEN_WAIT_S`.
TAKEN_TIMES = int(TAKEN_AFTER_S / TAKEN_WAIT_S) + 30


def run[T](step: Coroutine[object, object, T]) -> T:
    return asyncio.run(step)


class Web:
    """Healthchecks.io, faked: it notes each URL asked and answers `status`."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.status = 200

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(str(request.url))
        return httpx.Response(self.status)


def watch(
    unwell: Callable[[], bool] = lambda: False,
) -> tuple[HeartbeatWatch, Web, FakeClock]:
    web, clock = Web(), FakeClock()
    ping = HeartbeatPing(Held(made_up()).get, httpx.MockTransport(web.handle))
    return HeartbeatWatch(ping, clock, unwell), web, clock


def test_the_first_tick_pings_and_the_next_ping_is_five_minutes_on() -> None:
    heartbeat, web, clock = watch()
    pinged_at: list[float] = []
    # Ten minutes of ticks, 15 seconds apart.
    for tick in range(41):
        before = len(web.asked)
        run(heartbeat(15.0 * tick))
        if len(web.asked) > before:
            pinged_at.append(15.0 * tick)
    assert pinged_at == [0.0, PING_EVERY_S, 2 * PING_EVERY_S]
    assert web.asked == [URL, URL, URL]
    assert heartbeat.last_ping == clock.now()


def test_when_unwell_the_fail_url_is_pinged() -> None:
    unwell = [True]
    heartbeat, web, _ = watch(lambda: unwell[0])
    run(heartbeat(0.0))
    unwell[0] = False
    run(heartbeat(PING_EVERY_S))
    assert web.asked == [f"{URL}/fail", URL]


def test_a_failing_ping_is_logged_once_an_hour_and_never_its_url(
    caplog: pytest.LogCaptureFixture,
) -> None:
    heartbeat, web, _ = watch()
    web.status = 500
    with caplog.at_level(logging.WARNING):
        at = 0.0
        while at <= LOG_EVERY_S:
            run(heartbeat(at))
            at += PING_EVERY_S
    assert len(web.asked) == 13
    assert caplog.messages == [
        "The heartbeat ping failed: The heartbeat ping was answered with status 500.",
        "The heartbeat ping failed: The heartbeat ping was answered with status 500.",
    ]
    assert heartbeat.last_ping is None
    assert "hc-ping" not in caplog.text


class Program:
    """A health check that answers as the test says."""

    def __init__(self) -> None:
        self.up = True
        self.asked = 0

    async def health(self) -> Failure | None:
        self.asked += 1
        if self.up:
            return None
        return Failure(kind="unavailable", effect="none", message="no", source="t")


def watch_on(
    checks: dict[str, HealthCheck], clock: FakeClock, telling: FakeTelling
) -> HealthWatch:
    """Watch the programs in `checks`, which a test may change between ticks."""

    async def now() -> dict[str, HealthCheck]:
        return dict(checks)

    return HealthWatch(dict(checks), now, clock, telling)


def test_a_program_that_hangs_does_not_hold_up_a_tick() -> None:
    telling = FakeTelling()
    hung = SteeredHealth(hang=True)
    health = watch_on({"Local model": hung}, FakeClock(), telling)
    began = time.monotonic()
    run(health(0.0))
    # Ticks far apart are taken for a Mac that woke up, and hold up the jobs.
    assert time.monotonic() - began < 3.0
    assert hung.cancelled == 1
    assert telling.asked == []


def test_a_program_down_three_ticks_in_a_row_is_told_once_and_again_when_back() -> None:
    clock = FakeClock()
    telling = FakeTelling()
    phoenix, model = Program(), Program()
    health = watch_on({"Phoenix": phoenix, "Local model": model}, clock, telling)
    model.up = False
    for tick in range(DOWN_AFTER_TICKS + 2):
        clock.wall = START + timedelta(seconds=15 * tick)
        run(health(15.0 * tick))
        if tick == DOWN_AFTER_TICKS - 2:
            assert health.states() == (
                Health("Phoenix", None),
                Health("Local model", None),
            )
    # Phoenix answered at the first tick, so a stretch the last process
    # left open is looked for and ended.
    assert telling.texts() == [
        ("ended", "Phoenix is answering again."),
        ("began", "Local model is not answering."),
    ]
    assert [told.about for _, told in telling.asked] == [
        {"program": "Phoenix"},
        {"program": "Local model"},
    ]
    # Down since its first tick that failed.
    assert health.states() == (Health("Phoenix", None), Health("Local model", START))
    model.up = True
    run(health(100.0))
    run(health(115.0))
    assert telling.texts()[2:] == [("ended", "Local model is answering again.")]
    assert [told.needs_you for _, told in telling.asked] == [False, True, False]
    assert health.states()[1] == Health("Local model", None)


def test_a_program_that_answers_between_failures_is_never_told_down() -> None:
    telling = FakeTelling()
    model = Program()
    health = watch_on({"Local model": model}, FakeClock(), telling)
    for up in (False, False, True, False, False, True):
        model.up = up
        assert run(health(0.0)) is None
    # Only its first answer looks for a stretch left open.
    assert telling.texts() == [("ended", "Local model is answering again.")]


def down(health: HealthWatch) -> None:
    for tick in range(DOWN_AFTER_TICKS):
        assert run(health(15.0 * tick)) is None


def test_a_program_no_longer_used_is_asked_no_more_and_its_notice_ends() -> None:
    telling, clock = FakeTelling(), FakeClock()
    model = Program()
    model.up = False
    checks: dict[str, HealthCheck] = {"Local model": model}
    health = watch_on(checks, clock, telling)
    down(health)
    checks.clear()
    run(health(60.0))
    run(health(75.0))
    assert health.states() == ()
    assert telling.texts() == [
        ("began", "Local model is not answering."),
        ("ended", "Local model is no longer used."),
    ]
    assert telling.asked[1][1].about == {"program": "Local model"}
    # Used again, it takes three ticks again to be down, since the first of them.
    checks["Local model"] = model
    clock.wall = START + timedelta(hours=1)
    run(health(90.0))
    assert health.states() == (Health("Local model", None),)
    down(health)
    assert health.states() == (Health("Local model", clock.wall),)
    assert telling.texts()[2:] == [("began", "Local model is not answering.")]


def test_a_program_used_since_the_start_is_watched_too() -> None:
    telling = FakeTelling()
    checks: dict[str, HealthCheck] = {}
    health = watch_on(checks, FakeClock(), telling)
    run(health(0.0))
    added = Program()
    added.up = False
    checks["Local model"] = added
    down(health)
    assert telling.texts() == [("began", "Local model is not answering.")]


MADE_UP = Failure(kind="unavailable", effect="none", message="made up", source="t")


def test_a_failed_save_of_a_notice_is_given_to_the_ticker() -> None:
    telling = FakeTelling(failure=MADE_UP)
    model = Program()
    model.up = False
    health = watch_on({"Local model": model}, FakeClock(), telling)
    found = [run(health(0.0)) for _ in range(DOWN_AFTER_TICKS)]
    assert found == [None, None, MADE_UP]


def watched(made: Served, web: Web, phoenix: Program) -> Served:
    """The same service, with its ping on the fake web and Phoenix as given."""
    ping = HeartbeatPing(Held(made_up()).get, httpx.MockTransport(web.handle))

    def at(address: str) -> Program:
        # Phoenix as given, wherever the trace port puts it.
        del address
        return phoenix

    parts = dataclasses.replace(made.parts, ping=ping, phoenix=at)
    return dataclasses.replace(made, parts=parts)


def told(made: Served, text: str) -> bool:
    return any(text in sent for sent in made.api.sent_texts())


def test_the_running_service_pings_tells_of_phoenix_down_and_shows_both(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: web.asked == [URL], "ping at its first tick")
        for _ in range(DOWN_AFTER_TICKS):
            await made.clock.advance(TICK_S)
        await until_in_time(
            lambda: told(made, "Phoenix is not answering."), made.clock, "tell"
        )
        made.api.message("/status")
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Up since")), made.clock, "say"
        )
        stop_politely()
        return await ended(running)

    web, phoenix = Web(), Program()
    phoenix.up = False
    made = watched(served(short_tmp), web, phoenix)
    assert asyncio.run(scene(made)) == 0
    status = sent_starting(made.api, "Up since")[0].splitlines()
    assert [line.split(" ")[0] for line in status[3:5]] == ["Heartbeat:", "Phoenix:"]
    assert status[3].startswith("Heartbeat: last ping ")
    assert status[4].startswith("Phoenix: not answering since ")
    # Every ping went to the URL itself: the service is well.
    assert web.asked and set(web.asked) == {URL}


def test_a_program_going_down_and_back_sends_the_status_in_that_tick(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The tick that sends it anyway is put out of reach, so every send
    # seen is one a change of the program made.
    monkeypatch.setattr(service, "STATUS_TICKS", 10_000)
    asked_at: list[float] = []

    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: bool(made.signals), "open its stores")
        hub = made.signals[-1]
        # The link says all of the status is new as it starts, before this.
        await until(lambda: phoenix.asked == 1, "look at its programs")
        hub.status_changed = lambda: asked_at.append(made.clock.monotonic())
        for _ in range(DOWN_AFTER_TICKS):
            await made.clock.advance(TICK_S)
        await until_in_time(
            lambda: told(made, "Phoenix is not answering."), made.clock, "tell"
        )
        phoenix.up = True
        up_from = made.clock.monotonic()
        await made.clock.advance(TICK_S)
        await until_in_time(
            lambda: told(made, "Phoenix is answering again."), made.clock, "tell"
        )
        stop_politely()
        await ended(running)
        # The first tick is at the start, so the one that finds it down
        # for the third time is two ticks on. The next finds it back.
        assert asked_at == [(DOWN_AFTER_TICKS - 1) * TICK_S, up_from + TICK_S]
        return 0

    web, phoenix = Web(), Program()
    phoenix.up = False
    made = watched(served(short_tmp), web, phoenix)
    assert asyncio.run(scene(made)) == 0


def test_in_safe_mode_the_fail_url_is_pinged_and_nothing_else_is_watched(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: web.asked == [f"{URL}/fail"], "ping the fail URL")
        for _ in range(DOWN_AFTER_TICKS + 1):
            await made.clock.advance(TICK_S)
        stop_politely()
        return await ended(running)

    web, phoenix = Web(), Program()
    phoenix.up = False
    made = watched(safe_start(short_tmp), web, phoenix)
    assert asyncio.run(scene(made)) == 0
    assert set(web.asked) == {f"{URL}/fail"}
    assert not told(made, "Phoenix is not answering.")


def test_while_another_program_reads_the_bot_the_fail_url_is_pinged(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> int:
        made.api.refuse("getUpdates", 409, times=TAKEN_TIMES)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: web.asked == [URL], "ping at its first tick")
        await until_in_time(
            lambda: f"{URL}/fail" in web.asked, made.clock, "ping the fail URL"
        )
        stop_politely()
        return await ended(running)

    web = Web()
    made = watched(served(short_tmp), web, Program())
    assert asyncio.run(scene(made)) == 0
    # Well until ten minutes of refusals, unwell after.
    first_fail = web.asked.index(f"{URL}/fail")
    assert set(web.asked[:first_fail]) == {URL}
    assert first_fail * PING_EVERY_S >= TAKEN_AFTER_S
    assert made.api.sent_texts().count(TAKEN_NOTICE) == 1


def test_the_running_service_tells_of_the_screen_down(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        for _ in range(DOWN_AFTER_TICKS + 1):
            await made.clock.advance(TICK_S)
        await until_in_time(
            lambda: told(made, "Screen is not answering."), made.clock, "tell"
        )
        stop_politely()
        return await ended(running)

    screen = Program()
    screen.up = False
    made = served(short_tmp)
    models = made.parts.models

    def with_screen(config: Config) -> ModelSet:
        return dataclasses.replace(models(config), screen_health=screen)

    made = dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, models=with_screen)
    )
    assert asyncio.run(scene(made)) == 0


@pytest.mark.parametrize("paired", [True, False])
def test_a_program_down_is_saved_as_a_notice_and_copied_to_a_paired_phone(
    short_tmp: Path, paired: bool
) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: phoenix.asked == 1, "look at its programs")
        for _ in range(DOWN_AFTER_TICKS + 1):
            await made.clock.advance(TICK_S)
        if paired:
            await until_in_time(
                lambda: told(made, "Phoenix is not answering."), made.clock, "tell"
            )
        else:
            for _ in range(50):
                if await notices_in(made):
                    break
                await asyncio.sleep(0.05)
        stop_politely()
        return await ended(running)

    phoenix = Program()
    phoenix.up = False
    made = watched(served(short_tmp, paired=paired), Web(), phoenix)
    assert asyncio.run(scene(made)) == 0
    # Read after the service ended: it is there after a restart.
    (notice,) = asyncio.run(notices_in(made))
    assert (notice.notice_kind, notice.text.text) == (
        "program_down",
        "Phoenix is not answering.",
    )
    assert (notice.needs_you, notice.to_phone) == (True, paired)


def test_a_start_that_pings_saves_when_and_where_the_process_before_left_off(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: web.asked == [URL], "ping at its first tick")
        stop_politely()
        return await ended(running)

    web, phoenix = Web(), Program()
    made = watched(served(short_tmp), web, phoenix)
    before = datetime(2026, 11, 25, 21, 0, tzinfo=UTC)
    assert write_heartbeat(made.folder, before) is None
    assert asyncio.run(scene(made)) == 0
    began = [e for e in every_event(made.folder) if e.type == "pings_began"]
    assert [e.payload for e in began] == [
        {
            "every_s": 300,
            "to": "hc-ping.com",
            "alive_before": "2026-11-25T21:00:00.000Z",
        }
    ]
    assert began[0].session_id == service_session_id()


def test_a_start_that_does_not_ping_saves_no_pings(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        stop_politely()
        return await ended(running)

    made = served(short_tmp)
    assert asyncio.run(scene(made)) == 0
    assert not any(e.type == "pings_began" for e in every_event(made.folder))
