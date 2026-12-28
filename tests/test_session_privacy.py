"""Whether a session is kept on this Mac: by any run of it, and for its next run."""

import asyncio
from typing import Any

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core import private_now, session_is_private
from lamplighter.core.event_types import (
    CHAT_SENT_OUT,
    MODE_CHANGED,
    PRIVACY_CHANGED,
    READ_VERSION,
)
from lamplighter.ports import RUN_STARTED, Event, Failure, NewEvent, side_log_id
from tests.run_history import AT, History

CHAT = "sess-chat"


# Your yes to send this chat to a model elsewhere.
SENT = "sent"


def after(*steps: bool | str | dict[str, Any]) -> bool | Failure:
    """Say whether a chat is kept here after these, in order.

    A True or False is one run, kept here or not, a payload is one
    `privacy_changed`, and a text is your yes for the session it names, with
    `SENT` for this one.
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
            elif isinstance(step, str):
                named: dict[str, Any] = {"session": CHAT if step == SENT else step}
                await add(side, NewEvent(CHAT_SENT_OUT, 1, named, AT))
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


def test_a_session_with_no_events_is_not_kept() -> None:
    assert not session_is_private(())


def test_a_session_had_a_run_kept_here_whatever_runs_came_after() -> None:
    history = History().start(private=True)
    assert session_is_private(history.events)
    history.answered()
    for place in range(2, 5):
        history.start(native_id=f"m{place}", run_id=f"run-{place}", private=False)
        history.answered()
    assert session_is_private(history.events)


@pytest.mark.parametrize("value", [False, "true", 1, None, "missing"])
def test_only_a_json_true_on_run_started_keeps_a_run_here(value: Any) -> None:
    history = History()
    payload: dict[str, Any] = {"config_id": "c" * 64, "trigger": "message"}
    if value != "missing":
        payload["private"] = value
    history.add("run_started", payload)
    assert not session_is_private(history.events)


def test_the_mark_on_another_event_does_not_count() -> None:
    history = History().start()
    history.add("user_message", {"text": "Hello.", "private": True})
    history.chose()
    assert not session_is_private(history.events)


@pytest.mark.parametrize("kept_run", [True, False])
def test_a_chat_is_kept_here_once_a_run_of_it_was(kept_run: bool) -> None:
    assert after(kept_run) is kept_run
    # One on a paid model after it changes nothing: it read the same chat.
    assert after(kept_run, False) is kept_run


def test_your_yes_holds_until_a_run_is_kept_here_again() -> None:
    assert after(True, SENT) is False
    assert after(True, SENT, False) is False
    assert after(True, SENT, True) is True
    assert after(True, SENT, True, SENT) is False


def test_a_yes_for_another_chat_is_not_one_for_this() -> None:
    assert after(True, "sess-other") is True


def test_turning_the_old_switch_off_sends_nothing_out() -> None:
    # It was no yes to send anything, so what was kept stays kept.
    assert after(True, to(False)) is True
    assert after(False, to(True), to(False)) is True


def test_turning_the_old_switch_on_kept_the_chat_here_from_then_on() -> None:
    assert after(False, to(True)) is True
    assert after(False, to(True), SENT) is False
    assert after(True, SENT, to(True)) is True


def test_a_change_that_is_not_one_of_this_chat_is_passed_over() -> None:
    assert after(False, to("yes"), to(True, "sess-other")) is False


def test_a_side_log_that_cannot_be_read_is_a_failure_and_never_a_no() -> None:
    broken = Failure("unavailable", "none", "The made-up store is down.", "test")

    class Unreadable(InMemoryEventLog):
        async def read(
            self, session_id: str, after_seq: int
        ) -> tuple[Event, ...] | Failure:
            return broken

    log = Unreadable({}, 100_000)
    assert asyncio.run(private_now(CHAT, (), log)) == broken
