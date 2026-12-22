"""The readings of whether a session is private: any run of it, and its next run."""

import asyncio
from typing import Any

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core import private_now, session_is_private
from lamplighter.core.event_types import MODE_CHANGED, PRIVACY_CHANGED, READ_VERSION
from lamplighter.ports import RUN_STARTED, Event, Failure, NewEvent, side_log_id
from tests.run_history import AT, History

CHAT = "sess-chat"


def after(*steps: bool | dict[str, Any]) -> bool | Failure:
    """Say whether a chat is private after these, in order.

    A True or False is one run, private or not, and a payload is one
    `privacy_changed`.
    """
    log = InMemoryEventLog({}, 100_000)
    side = side_log_id(CHAT)

    async def add(stream: str, event: NewEvent) -> None:
        held = await log.read(stream, 0)
        assert not isinstance(held, Failure), held
        saved = await log.append(stream, [event], len(held))
        assert not isinstance(saved, Failure), saved

    async def read() -> bool | Failure:
        for step in steps:
            if isinstance(step, bool):
                start = NewEvent(RUN_STARTED, 1, {"private": step}, AT, run_id="r")
                await add(CHAT, start)
            else:
                version = READ_VERSION[PRIVACY_CHANGED]
                await add(side, NewEvent(PRIVACY_CHANGED, version, step, AT))
        # Another act of yours after them changes nothing about it, even one
        # that is saved in the same words.
        for value in ("ask", True, False):
            await add(side, NewEvent(MODE_CHANGED, 1, to(value), AT))
        events = await log.read(CHAT, 0)
        assert not isinstance(events, Failure), events
        return await private_now(CHAT, events, log)

    return asyncio.run(read())


def to(private: object, session: str = CHAT) -> dict[str, Any]:
    """Give the payload of one `privacy_changed`."""
    return {"session": session, "to": private, "client": "Made-up Mac app"}


def test_a_session_with_no_events_is_not_private() -> None:
    assert not session_is_private(())


def test_a_session_had_a_private_run_whatever_runs_came_after() -> None:
    history = History().start(private=True)
    assert session_is_private(history.events)
    history.answered()
    for place in range(2, 5):
        history.start(native_id=f"m{place}", run_id=f"run-{place}", private=False)
        history.answered()
    assert session_is_private(history.events)


@pytest.mark.parametrize("value", [False, "true", 1, None, "missing"])
def test_only_a_json_true_on_run_started_makes_a_run_private(value: Any) -> None:
    history = History()
    payload: dict[str, Any] = {"config_id": "c" * 64, "trigger": "message"}
    if value != "missing":
        payload["private"] = value
    history.add("run_started", payload)
    assert not session_is_private(history.events)


def test_a_private_flag_on_another_event_does_not_count() -> None:
    history = History().start()
    history.add("user_message", {"text": "Hello.", "private": True})
    history.chose()
    assert not session_is_private(history.events)


@pytest.mark.parametrize("private_run", [True, False])
def test_a_chat_you_never_set_is_private_once_a_run_of_it_was(
    private_run: bool,
) -> None:
    assert after(private_run) is private_run


def test_a_run_started_private_after_you_turned_it_off_makes_it_private_again() -> None:
    assert after(True, to(False), False) is False
    assert after(True, to(False), True, False) is True


@pytest.mark.parametrize("private_run", [True, False])
def test_what_you_set_last_holds_over_every_run_before_it(private_run: bool) -> None:
    assert after(private_run, to(True), to(False)) is False
    assert after(private_run, to(False), to(True)) is True


def test_a_change_that_is_not_one_of_this_chat_is_passed_over() -> None:
    assert after(False, to(True), to("no"), to(False, "sess-other")) is True
    assert after(True, to("no"), to(False, "sess-other")) is True


def test_a_side_log_that_cannot_be_read_is_a_failure_and_never_a_no() -> None:
    broken = Failure("unavailable", "none", "The made-up store is down.", "test")

    class Unreadable(InMemoryEventLog):
        async def read(
            self, session_id: str, after_seq: int
        ) -> tuple[Event, ...] | Failure:
            return broken

    log = Unreadable({}, 100_000)
    assert asyncio.run(private_now(CHAT, (), log)) == broken
