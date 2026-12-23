"""You turn Private on or off for a chat, through the act runner.

The stores are the real SQLite ones on one file, as the service has them,
so the change is saved in one transaction with its request.
"""

from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.app.link import ACTS
from lamplighter.core import private_now
from lamplighter.core.event_types import (
    APPROVAL_ASKED,
    PRIVACY_CHANGED,
    READ_VERSION,
    SESSION_MOVED,
    SESSION_STARTED,
)
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    ActChange,
    Failure,
    Inbound,
    NewEvent,
    SavedAct,
    Sender,
    side_log_id,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_records import Confirm, SessionSetPrivateParams
from tests.link.act_kit import refused
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run

CHAT = "sess-chat"
RUN_START: JsonObject = {
    "config_id": "config-1",
    "code_revision": "0a1b2c3",
    "trigger": "message",
    "attempt": 1,
    "check": {"name": "none"},
}
RUN_DONE: JsonObject = {"reason": "done", "detail": "", "second_look": []}


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    return chat_bench(tmp_path)


def run_open(bench: ChatBench, private: bool = False) -> None:
    """Start a run of the chat and leave it open."""
    bench.save(CHAT, RUN_STARTED, {**RUN_START, "private": private}, run_id="run-1")


def run_done(bench: ChatBench, private: bool = False) -> None:
    """Save one whole run of the chat."""
    run_open(bench, private)
    bench.save(CHAT, RUN_END, RUN_DONE, run_id="run-1")


def set_private(
    bench: ChatBench, private: bool, request: str, confirm: Confirm | None = None
) -> object:
    """Ask for the change, or confirm it."""
    params = SessionSetPrivateParams(
        session=CHAT, private=private, request_id=request, confirm=confirm
    )
    return run(bench.runner(ACTS).run("session.set_private", params, CLIENT))


def changes(bench: ChatBench) -> list[JsonObject]:
    """Give the payload of each `privacy_changed` of the chat."""
    found = bench.events(side_log_id(CHAT))
    return [event.payload for event in found if event.type == PRIVACY_CHANGED]


def shown(found: object) -> bool:
    """Say whether the session an answer gives is private."""
    assert isinstance(found, dict), found
    session = cast(JsonObject, found)["session"]
    assert isinstance(session, dict), session
    private = session["private"]
    assert isinstance(private, bool)
    return private


def test_turning_private_on_is_saved_and_holds_for_the_next_run(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    run_done(bench)
    assert shown(set_private(bench, True, "on")) is True
    assert changes(bench) == [{"session": CHAT, "to": True, "client": CLIENT}]
    assert run(private_now(CHAT, bench.events(CHAT), bench.log)) is True


def test_turning_private_off_holds_though_a_run_was_private(bench: ChatBench) -> None:
    bench.started(CHAT)
    run_done(bench, private=True)
    assert shown(set_private(bench, False, "off")) is False
    assert [change["to"] for change in changes(bench)] == [False]
    assert run(private_now(CHAT, bench.events(CHAT), bench.log)) is False


def test_setting_it_to_what_it_is_saves_nothing(bench: ChatBench) -> None:
    bench.started(CHAT)
    run_done(bench, private=True)
    assert shown(set_private(bench, True, "on")) is True
    set_private(bench, False, "off")
    assert shown(set_private(bench, False, "off-again")) is False
    assert len(changes(bench)) == 1


def test_a_session_that_is_not_there_is_no_such(bench: ChatBench) -> None:
    refused(set_private(bench, True, "on"), "no_such")


@pytest.mark.parametrize("private", [True, False])
def test_an_open_run_keeps_what_it_started_with(
    bench: ChatBench, private: bool
) -> None:
    bench.started(CHAT)
    run_open(bench, private=not private)
    refused(set_private(bench, private, "change"), "run_open")
    assert changes(bench) == []


def test_a_question_waiting_is_a_run_still_open(bench: ChatBench) -> None:
    bench.started(CHAT)
    run_open(bench, private=True)
    question: JsonObject = {
        "reply_seq": 3,
        "call_index": 0,
        "call_id": "call-1",
        "approval_id": "q1",
        "action_hash": "a" * 64,
        "summary": "put asks for your yes.",
        "expires_at": utc_text(bench.clock.now()),
        "rule_id": "ask_put",
        "reason": "The rule ask_put asks for it.",
        "code_reason": None,
        "action_class": "reversible_write",
        "outward": False,
    }
    bench.save(CHAT, APPROVAL_ASKED, question, run_id="run-1")
    refused(set_private(bench, False, "off"), "run_open")


def test_a_message_that_waits_goes_first(bench: ChatBench) -> None:
    # Sent while the chat was private, it is answered by a model on this Mac.
    bench.started(CHAT)
    run_done(bench, private=True)
    now = utc_text(bench.clock.now())
    row = Inbound(
        channel="mac",
        native_id="n-1",
        conversation=CHAT,
        sender=Sender(id="owner", verified=True),
        kind="message",
        text="My made-up salary is 10.",
        sent_at=now,
        received_at=now,
    )
    assert not isinstance(run(bench.inbox.accept(row)), Failure)
    refused(set_private(bench, False, "off"), "run_open")
    assert changes(bench) == []


def test_a_run_that_starts_just_before_the_save_stops_it(
    bench: ChatBench, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench.started(CHAT)
    run_done(bench, private=True)
    save = bench.acts.save

    async def after_a_start(act: SavedAct | None, change: ActChange) -> int | Failure:
        events = await bench.log.read(CHAT, 0)
        assert not isinstance(events, Failure)
        start = NewEvent(
            RUN_STARTED,
            READ_VERSION[RUN_STARTED],
            {**RUN_START, "private": True},
            utc_text(bench.clock.now()),
            run_id="run-2",
        )
        added = await bench.log.append(CHAT, [start], len(events))
        assert not isinstance(added, Failure), added
        return await save(act, change)

    monkeypatch.setattr(bench.acts, "save", after_a_start)
    refused(set_private(bench, False, "off"), "run_open")
    assert changes(bench) == []


def test_a_run_that_started_after_the_chat_was_looked_at_stops_it(
    bench: ChatBench, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The run starts after the act read the log's end and before it read the
    # chat, so the act sees an event it did not judge the chat by.
    bench.started(CHAT)
    run_done(bench, private=True)
    head = run(bench.log.head())
    run_open(bench, private=True)

    async def head_before() -> int | Failure:
        return head

    monkeypatch.setattr(bench.log, "head", head_before)
    refused(set_private(bench, False, "off"), "run_open")
    assert changes(bench) == []


@pytest.mark.parametrize(
    "started",
    [
        {"channel": "jobs"},
        {
            "channel": "sub_run",
            "parent": {
                "session_id": "sess-parent",
                "run_id": "run-1",
                "intent_seq": 2,
                "kind": "explorer",
                "depth": 1,
            },
        },
    ],
    ids=["a job's", "a helper's"],
)
def test_only_a_chat_has_the_switch(
    bench: ChatBench, started: dict[str, JsonValue]
) -> None:
    payload: dict[str, JsonValue] = {"conversation": CHAT, "mode": "auto", **started}
    bench.save(CHAT, SESSION_STARTED, payload)
    refused(set_private(bench, True, "on"), "bad_request")


def test_a_coding_session_has_no_switch(bench: ChatBench) -> None:
    bench.started(CHAT)
    copy: dict[str, Any] = {"workspace_id": "w1", "mode": "code", "tainted": False}
    start: JsonObject = {**RUN_START, "private": False, "workspace": copy}
    bench.save(CHAT, RUN_STARTED, start, run_id="run-1")
    bench.save(CHAT, RUN_END, RUN_DONE, run_id="run-1")
    refused(set_private(bench, True, "on"), "bad_request")


def test_a_chat_on_the_phone_is_moved_before_it_is_private(bench: ChatBench) -> None:
    bench.started(CHAT, channel="telegram")
    run_done(bench)
    refused(set_private(bench, True, "on"), "private_stays")
    moved: JsonObject = {"session": CHAT, "to": "mac", "was": "phone", "by": "you"}
    bench.save(side_log_id(CHAT), SESSION_MOVED, moved)
    assert shown(set_private(bench, True, "on-the-mac")) is True


def test_a_chat_moves_to_the_phone_once_private_is_off(bench: ChatBench) -> None:
    bench.started(CHAT, channel="telegram")
    run_done(bench, private=True)
    assert shown(set_private(bench, False, "off")) is False
