"""The route step: when it asks for health, what it saves, and what it gives."""

import asyncio
import dataclasses
import logging
import time
from collections.abc import Mapping
from typing import Any

import httpx
import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core import QUICK_HEALTH_SECONDS, ROUTE_DECIDED, Deps
from lamplighter.core.model_choice import Choice, Keep, LastChoice, NoModel, Signal
from lamplighter.core.route_step import next_call_is_free, route_step
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import Event, Failure, HealthCheck, NewEvent, TextPart, Usage
from tests.ladder_kit import (
    DEFAULT_ROUTE,
    DOWN,
    FRONTIER,
    HELD,
    LADDER,
    LOCAL,
    SteeredHealth,
    private,
)
from tests.loop_kit import MAX_RECORD_BYTES, in_memory
from tests.model_by_request import ModelByRequest
from tests.openai_chat.fake_server import client_for
from tests.run_history import SESSION, History, call, inbound
from tests.store_samples import PHOTO

# The ladder, where only the model on the API sees images.
SEEING = dataclasses.replace(
    LADDER,
    models=tuple(
        dataclasses.replace(
            entry,
            profile=dataclasses.replace(entry.profile, images=entry.name == FRONTIER),
        )
        for entry in LADDER.models
    ),
)
NOW = "2026-11-26T07:35:12.345Z"


class Saved:
    """A session's events in a log, and the view of them, for one route step."""

    def __init__(self, history: History) -> None:
        self.log = InMemoryEventLog({}, MAX_RECORD_BYTES)
        for event in history.events:
            made = NewEvent(
                type=event.type,
                v=event.v,
                payload=event.payload,
                at=event.at,
                run_id=event.run_id,
                step=event.step,
                duration_ms=event.duration_ms,
                cause=event.cause,
                event_id=event.event_id if event.type == "user_message" else None,
            )
            added = asyncio.run(self.log.append(SESSION, (made,), event.seq - 1))
            assert not isinstance(added, Failure), added

    def view(self) -> RunView:
        made = view_of(self.events())
        assert isinstance(made, RunView), made
        return made

    def events(self) -> tuple[Event, ...]:
        read = asyncio.run(self.log.read(SESSION, 0))
        assert not isinstance(read, Failure), read
        return read

    def deps(
        self,
        health: Mapping[str, HealthCheck],
        clients: tuple[str, ...] = (LOCAL, FRONTIER),
        kept_here: bool = False,
    ) -> Deps:
        model = ModelByRequest(lambda request: pytest.fail("no model is called"))
        made = in_memory(model).deps
        models = {name: model for name in clients}
        return dataclasses.replace(
            made,
            log=self.log,
            models=models,
            health=health,
            keep_here=lambda: kept_here,
        )

    def step(
        self,
        spec: RunSpec = LADDER,
        health: Mapping[str, HealthCheck] | None = None,
        given: Signal | None = None,
        clients: tuple[str, ...] = (LOCAL, FRONTIER),
        kept_here: bool = False,
        free_only: bool = False,
    ) -> Choice | Keep | NoModel | Failure | None:
        deps = self.deps(health or {}, clients, kept_here)
        step = route_step(SESSION, self.view(), spec, deps, given, free_only)
        return asyncio.run(step)

    def choices(self) -> list[dict[str, Any]]:
        return [dict(e.payload) for e in self.events() if e.type == ROUTE_DECIDED]


def started(private_run: bool = False) -> History:
    return History().start(private=private_run)


def test_a_repair_s_next_call_is_free_when_its_attempt_ran_on_this_mac() -> None:
    fresh = dataclasses.replace(Saved(started()).view(), trigger="repair")

    def free(position: int) -> bool:
        before = LastChoice("default", position)
        view = dataclasses.replace(fresh, repaired_choice=before)
        return next_call_is_free(view, LADDER, private=False)

    assert (free(0), free(1)) == (True, False)


def test_a_new_run_asks_each_model_and_saves_its_first_choice() -> None:
    saved = Saved(started())
    local = SteeredHealth()
    before = saved.view().last_seq
    answer = saved.step(health={LOCAL: local})
    assert answer == Choice("default", LOCAL, 0, "start")
    assert local.asked == 1
    events = saved.events()
    assert len(events) == before + 1
    last = events[-1]
    assert (last.type, last.v, last.run_id, last.step) == (
        ROUTE_DECIDED,
        1,
        "run-1",
        None,
    )
    assert last.payload == {
        "route_id": "default",
        "model": LOCAL,
        "position": 0,
        "reason": "start",
        "private": False,
        "size": None,
        "health": {LOCAL: "up", FRONTIER: "not_asked"},
    }


def test_a_model_that_is_down_is_skipped_and_its_answer_saved() -> None:
    saved = Saved(started())
    answer = saved.step(health={LOCAL: SteeredHealth(HELD)})
    assert answer == Choice("default", FRONTIER, 1, "skipped")
    assert saved.choices()[-1]["health"] == {LOCAL: "fatal", FRONTIER: "not_asked"}


def test_a_model_with_no_client_is_skipped_as_down_and_saved_so() -> None:
    saved = Saved(started())
    answer = saved.step(health={LOCAL: SteeredHealth()}, clients=(FRONTIER,))
    assert answer == Choice("default", FRONTIER, 1, "skipped")
    assert saved.choices()[-1]["health"] == {LOCAL: "no_client", FRONTIER: "not_asked"}
    assert isinstance(Saved(started()).step(clients=()), NoModel)


def test_a_run_kept_on_a_model_with_no_client_is_given_no_model() -> None:
    # As when a process started with no key carries on a run on the API.
    history = started()
    history.chose(FRONTIER, 1)
    saved = Saved(history)
    before = saved.events()
    assert saved.step(clients=(LOCAL,)) == NoModel("default", (FRONTIER,))
    assert saved.events() == before


def test_a_session_too_large_for_the_local_window_starts_above_it() -> None:
    history = started()
    history.request()
    usage = Usage(input_uncached=65_000, cache_read=0, cache_write=0, output=0)
    history.reply(TextPart(text="Long."), usage=usage)
    saved = Saved(history)
    assert saved.step() == Choice("default", FRONTIER, 1, "skipped")
    assert saved.choices()[-1]["size"] == 65_000


def test_a_session_with_an_image_starts_on_a_model_that_sees_it() -> None:
    history = started()
    photo = dataclasses.replace(inbound("m9", "What is this?"), images=(PHOTO,))
    history.add("user_message", user_message_payload(photo))
    history.end()
    # The run after it too: its message may ask about the image again.
    history.start(native_id="m2", run_id="run-2")
    assert Saved(history).step(SEEING) == Choice("default", FRONTIER, 1, "skipped")
    assert Saved(started()).step(SEEING) == Choice("default", LOCAL, 0, "start")


def test_with_a_choice_made_and_no_signal_nothing_is_asked_or_saved() -> None:
    history = started()
    history.chose(LOCAL, 0)
    saved = Saved(history)
    local = SteeredHealth()
    before = saved.events()
    assert saved.step(health={LOCAL: local}) == Keep()
    assert local.asked == 0
    assert saved.events() == before


@pytest.mark.parametrize(
    "signal",
    ["empty_reply", "refused", "model_failed", "too_large"],
)
def test_a_signal_of_the_move_moves_the_run_up_and_is_the_reason(
    signal: Signal,
) -> None:
    history = started()
    history.chose(LOCAL, 0)
    saved = Saved(history)
    local = SteeredHealth()
    answer = saved.step(health={LOCAL: local}, given=signal)
    assert answer == Choice("default", FRONTIER, 1, signal)
    assert local.asked == 1
    assert saved.choices()[-1]["reason"] == signal


def test_a_standing_signal_moves_the_run_up_with_no_signal_given() -> None:
    history = started()
    history.chose(LOCAL, 0)
    for name in ("call_a", "call_b"):
        history.result(call(name), "Made-up answer.", harness="arguments_invalid")
    saved = Saved(history)
    assert saved.step() == Choice("default", FRONTIER, 1, "invalid_calls")


def test_a_signal_moves_the_run_only_where_the_prompt_cap_holds_the_size() -> None:
    history = started()
    history.chose(LOCAL, 0)
    history.request()
    usage = Usage(input_uncached=40_000, cache_read=0, cache_write=0, output=0)
    history.reply(TextPart(text="Long."), usage=usage)
    saved = Saved(history)
    assert saved.step(given="model_failed") == Choice(
        "default", FRONTIER, 1, "model_failed"
    )
    # A cap under the size binds every model, the frontier one too.
    capped = dataclasses.replace(
        LADDER, context=dataclasses.replace(LADDER.context, max_prompt_tokens=30_000)
    )
    saved = Saved(history)
    assert saved.step(capped, given="model_failed") == Keep()


def test_with_a_signal_and_no_model_above_up_the_answer_is_keep_and_unsaved() -> None:
    history = started()
    history.chose(LOCAL, 0)
    saved = Saved(history)
    before = saved.events()
    frontier = SteeredHealth(DOWN)
    answer = saved.step(health={FRONTIER: frontier}, given="refused")
    assert answer == Keep()
    assert frontier.asked == 1
    assert saved.events() == before
    # Asked again on the next step, so the run moves once the model is back.
    frontier.answer = None
    assert saved.step(health={FRONTIER: frontier}, given="refused") == Choice(
        "default", FRONTIER, 1, "refused"
    )
    assert frontier.asked == 2


def test_a_private_run_never_asks_or_picks_a_model_that_leaves_this_mac() -> None:
    saved = Saved(started(private_run=True))
    frontier = SteeredHealth()
    answer = saved.step(
        spec=private(), health={LOCAL: SteeredHealth(), FRONTIER: frontier}
    )
    assert answer == Choice("private", LOCAL, 0, "start")
    assert frontier.asked == 0
    assert saved.choices()[-1]["private"] is True
    assert saved.choices()[-1]["health"] == {LOCAL: "up"}


def test_a_private_run_whose_local_model_is_down_has_no_model() -> None:
    saved = Saved(started(private_run=True))
    before = saved.events()
    answer = saved.step(spec=private(), health={LOCAL: SteeredHealth(DOWN)})
    assert answer == NoModel("private", (LOCAL,))
    assert saved.events() == before


def test_a_run_started_private_stays_private_under_a_spec_that_is_not() -> None:
    saved = Saved(started(private_run=True))
    answer = saved.step(health={LOCAL: SteeredHealth(DOWN)})
    assert answer == NoModel("private", (LOCAL,))


def test_the_run_after_private_is_turned_off_may_leave_this_mac() -> None:
    history = started(private_run=True)
    history.answered()
    history.start(native_id="m2", run_id="run-2", private=False)
    saved = Saved(history)
    answer = saved.step(health={LOCAL: SteeredHealth(DOWN)})
    assert answer == Choice("default", FRONTIER, 1, "skipped")
    assert saved.choices()[-1]["private"] is False


def test_a_run_kept_on_this_mac_never_asks_or_picks_a_model_that_leaves_it() -> None:
    saved = Saved(History().start(on_this_mac=True))
    frontier = SteeredHealth()
    answer = saved.step(health={LOCAL: SteeredHealth(), FRONTIER: frontier})
    assert answer == Choice("private", LOCAL, 0, "start")
    assert frontier.asked == 0
    assert saved.choices()[-1]["private"] is True


def test_the_run_after_one_kept_on_this_mac_may_leave_it_again() -> None:
    history = History().start(on_this_mac=True)
    history.answered()
    history.start(native_id="m2", run_id="run-2")
    saved = Saved(history)
    answer = saved.step(health={LOCAL: SteeredHealth(DOWN)})
    assert answer == Choice("default", FRONTIER, 1, "skipped")


class BusyHealth:
    """The check of a model that is up, on a Mac too busy to say so quickly."""

    def __init__(self, seconds: float) -> None:
        self._seconds = seconds

    async def health(self) -> Failure | None:
        await asyncio.sleep(self._seconds)
        return None


def test_a_model_that_is_slow_to_say_it_is_up_is_called_all_the_same() -> None:
    saved = Saved(started())
    # Longer than a look at the models waits.
    slow = BusyHealth(QUICK_HEALTH_SECONDS + 0.2)
    answer = saved.step(spec=private(), health={LOCAL: slow})
    assert isinstance(answer, Choice)
    assert answer.model == LOCAL
    assert saved.choices()[-1]["health"] == {LOCAL: "up"}


def test_a_model_that_is_gone_is_told_at_once_with_the_reason_in_the_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    saved = Saved(started())
    began = time.monotonic()
    with caplog.at_level(logging.WARNING):
        answer = saved.step(spec=private(), health={LOCAL: SteeredHealth(DOWN)})
    assert answer == NoModel("private", (LOCAL,))
    assert time.monotonic() - began < 1.0
    assert caplog.messages == [f"The model {LOCAL} counts as down: unavailable {{}}"]


@pytest.fixture
def short_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """Wait half a second for a model, so a test of one that hangs is short."""
    monkeypatch.setattr("lamplighter.core.route_step._BACKSTOP_SECONDS", 0.5)


def test_your_stop_does_not_wait_for_a_model_that_is_slow_to_answer() -> None:
    saved = Saved(started())
    hung = SteeredHealth(hang=True)
    deps = saved.deps({LOCAL: hung})

    view = saved.view()

    async def stopped() -> object:
        step = asyncio.ensure_future(route_step(SESSION, view, LADDER, deps, None))
        while hung.asked == 0:
            await asyncio.sleep(0)
        deps.running.ask_stop(SESSION)
        return await asyncio.wait_for(step, 1.0)

    assert asyncio.run(stopped()) is None
    assert hung.cancelled == 1
    assert saved.choices() == []


def test_the_log_names_the_part_that_hung_and_nothing_a_stranger_sent(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "lamplighter.adapters.openai_chat.client.MODEL_HEALTH_SECONDS", 0.2
    )

    async def silent(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(30)
        return httpx.Response(200)

    async def stranger(request: httpx.Request) -> httpx.Response:
        raise httpx.RemoteProtocolError("illegal status line: MADE UP TEXT")

    with caplog.at_level(logging.WARNING):
        for server in (silent, stranger):
            Saved(started()).step(health={LOCAL: client_for(server, "llama_cpp")})
    hung, broken = caplog.messages
    assert "'waited_for': '/health'" in hung
    assert "'path': '/health', 'transport': 'RemoteProtocolError'" in broken
    assert "MADE UP" not in broken


@pytest.mark.usefixtures("short_wait")
def test_a_check_that_does_not_answer_counts_as_unavailable_and_is_stopped() -> None:
    saved = Saved(started())
    hung = SteeredHealth(hang=True)
    began = time.monotonic()
    answer = saved.step(health={LOCAL: hung})
    took = time.monotonic() - began
    assert answer == Choice("default", FRONTIER, 1, "skipped")
    assert saved.choices()[-1]["health"][LOCAL] == "unavailable"
    assert hung.cancelled == 1
    assert 0.4 <= took < 1.5


@pytest.mark.usefixtures("short_wait")
def test_the_checks_are_asked_at_once_and_not_one_after_another() -> None:
    history = started()
    history.chose(LOCAL, 0)
    saved = Saved(history)
    first, second = SteeredHealth(hang=True), SteeredHealth(hang=True)
    began = time.monotonic()
    answer = saved.step(health={LOCAL: first, FRONTIER: second}, given="refused")
    took = time.monotonic() - began
    # Both hung, so both count as down, inside one bound and not two.
    assert answer == Keep()
    assert (first.cancelled, second.cancelled) == (1, 1)
    assert took < 0.95


def test_a_choice_the_log_refuses_is_given_as_the_failure() -> None:
    saved = Saved(started())
    view = saved.view()
    note = NewEvent(type="note", v=1, payload={"text": "Raced."}, at=NOW)
    asyncio.run(saved.log.append(SESSION, (note,), view.last_seq))
    deps = saved.deps({})
    answer = asyncio.run(route_step(SESSION, view, LADDER, deps, None))
    assert isinstance(answer, Failure)
    assert ROUTE_DECIDED not in {event.type for event in saved.events()}


def test_with_no_private_route_the_veto_strikes_the_frontier_from_the_default() -> None:
    spec = dataclasses.replace(private(), routes=(DEFAULT_ROUTE,))
    saved = Saved(started(private_run=True))
    frontier = SteeredHealth()
    answer = saved.step(
        spec=spec, health={LOCAL: SteeredHealth(DOWN), FRONTIER: frontier}
    )
    assert answer == NoModel("default", (LOCAL,))
    assert frontier.asked == 0


def test_a_choice_of_a_run_started_private_is_saved_as_private() -> None:
    saved = Saved(started(private_run=True))
    assert saved.step(health={LOCAL: SteeredHealth()}) == Choice(
        "private", LOCAL, 0, "start"
    )
    assert saved.choices()[-1]["private"] is True


def test_while_all_work_is_kept_here_a_new_run_is_routed_as_a_private_one() -> None:
    saved = Saved(started())
    assert saved.step(kept_here=True) == Choice("private", LOCAL, 0, "start")
    assert saved.choices()[-1]["private"] is True


def test_a_run_on_a_paid_model_moves_to_this_mac_when_the_hold_goes_on() -> None:
    history = started()
    history.chose(FRONTIER, 1)
    saved = Saved(history)
    assert saved.step() == Keep()
    assert saved.step(kept_here=True) == Choice("private", LOCAL, 0, "start")


def test_a_run_on_this_mac_s_model_keeps_it_when_the_hold_goes_on() -> None:
    history = started()
    history.chose(LOCAL, 0, route_id="private")
    saved = Saved(history)
    before = saved.events()
    assert saved.step(kept_here=True) == Keep()
    assert saved.events() == before


def test_a_run_moved_here_by_the_hold_goes_back_to_its_route_once_it_is_off() -> None:
    history = started()
    history.chose(LOCAL, 0, route_id="private")
    saved = Saved(history)
    assert saved.step() == Choice("default", LOCAL, 0, "start")
    assert saved.choices()[-1]["private"] is False


def test_once_the_money_is_spent_only_a_model_on_this_mac_is_chosen() -> None:
    history = started()
    history.chose(FRONTIER, 1)
    saved = Saved(history)
    answer = saved.step(free_only=True)
    # The run stays on its route and is not marked private.
    assert answer == Choice("default", LOCAL, 0, "start")
    assert saved.choices()[-1]["private"] is False


def test_with_one_route_the_hold_still_strikes_the_paid_model() -> None:
    # Settings with no private route: the veto alone keeps the run here.
    one_route = dataclasses.replace(LADDER, routes=(DEFAULT_ROUTE,))
    history = started()
    history.chose(FRONTIER, 1)
    saved = Saved(history)
    answer = saved.step(one_route, kept_here=True)
    assert answer == Choice("default", LOCAL, 0, "start")


def test_with_the_hold_on_and_this_mac_s_model_down_no_model_is_given() -> None:
    saved = Saved(started())
    down = {LOCAL: SteeredHealth(DOWN)}
    assert saved.step(health=down, kept_here=True) == NoModel("private", (LOCAL,))
