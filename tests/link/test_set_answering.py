"""How the messages of a chat are answered: set for it, at its start, or for one."""

from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.link import ACTS
from lamplighter.app.link.chat_model import GOES_OUT, NOT_A_CHAT
from lamplighter.app.link.session_send import ONLY_AGAIN
from lamplighter.app.link.sessions import session_get
from lamplighter.core import kept_now
from lamplighter.core.event_types import (
    CHAT_ANSWERING_SET,
    CHAT_SENT_OUT,
    SESSION_STARTED,
)
from lamplighter.ports import (
    COMMENT_CHANNEL,
    RUN_STARTED,
    Failure,
    HowToAnswer,
    Inbound,
    inbound_event_id,
    session_id_for,
    side_log_id,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import (
    AnswerOnce,
    AnswerStyle,
    SessionGetParams,
    SessionSendParams,
    SessionSetAnsweringParams,
    SessionStartParams,
    Thinking,
)
from tests.link.act_kit import refused
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.test_set_model import CHAT, RUN_START, bench_with, kept_run
from tests.run_history import History

STARTED = session_id_for("mac", "req-start")


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    made = chat_bench(tmp_path)
    made.started(CHAT)
    return made


def set_answering(
    bench: ChatBench,
    thinking: Thinking | None = None,
    answers: AnswerStyle | None = None,
    session: str = CHAT,
) -> object:
    params = SessionSetAnsweringParams(
        session=session,
        thinking=thinking,
        answers=answers,
        request_id=f"req-{thinking}-{answers}-{session}",
    )
    return run(bench.runner(ACTS).run("session.set_answering", params, CLIENT))


def shown(found: object) -> tuple[object, object]:
    """Give how the chat an act gave back answers."""
    assert isinstance(found, dict), found
    session = cast(JsonObject, cast(JsonObject, found)["session"])
    return session["thinking"], session["answers"]


def read(bench: ChatBench, session: str) -> tuple[Thinking, AnswerStyle]:
    """Give how a chat answers, as its page reads it."""
    found = run(session_get(bench.context, SessionGetParams(session=session)))
    return found.session.thinking, found.session.answers  # type: ignore[union-attr]


def saved(bench: ChatBench, session: str = CHAT) -> list[JsonObject]:
    side = bench.events(side_log_id(session))
    return [event.payload for event in side if event.type == CHAT_ANSWERING_SET]


def waiting(bench: ChatBench) -> list[Inbound]:
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound for entry in pending]


def test_one_is_set_and_the_other_stays_as_it_was(bench: ChatBench) -> None:
    assert read(bench, CHAT) == ("normal", "normal")
    assert shown(set_answering(bench, thinking="deep")) == ("deep", "normal")
    assert shown(set_answering(bench, answers="short")) == ("deep", "short")
    assert read(bench, CHAT) == ("deep", "short")
    assert saved(bench)[-1] == {
        "session": CHAT,
        "thinking": "deep",
        "answers": "short",
        "client": CLIENT,
    }


def test_setting_what_is_set_saves_nothing(bench: ChatBench) -> None:
    assert shown(set_answering(bench, "normal", "normal")) == ("normal", "normal")
    assert shown(set_answering(bench)) == ("normal", "normal")
    assert saved(bench) == []


def test_it_may_be_set_while_a_run_is_open(bench: ChatBench) -> None:
    bench.save(CHAT, RUN_STARTED, {**RUN_START, "kept_here": False}, run_id="run-1")
    assert shown(set_answering(bench, thinking="max")) == ("max", "normal")


def test_only_a_session_you_write_in_has_it(bench: ChatBench) -> None:
    helper: JsonObject = {
        "channel": COMMENT_CHANNEL,
        "conversation": "sess-helper",
        "mode": "auto",
    }
    bench.save("sess-helper", SESSION_STARTED, helper)
    refused(set_answering(bench, "deep", session="none"), "no_such")
    refused(set_answering(bench, "deep", session="sess-helper"), "bad_request")
    assert saved(bench, "sess-helper") == []


def send(bench: ChatBench, request_id: str = "req-send", **more: object) -> object:
    params = SessionSendParams(
        session=CHAT,
        text="Made-up words.",
        request_id=request_id,
        **more,  # type: ignore[arg-type]
    )
    return run(bench.runner(ACTS).run("session.send", params, CLIENT))


def test_each_message_is_saved_with_how_its_chat_was_set_then(
    bench: ChatBench,
) -> None:
    assert isinstance(send(bench, "req-1"), dict)
    set_answering(bench, "quick", "explain")
    assert isinstance(send(bench, "req-2"), dict)
    assert [row.how for row in waiting(bench)] == [
        HowToAnswer(),
        HowToAnswer(thinking="quick", answers="explain"),
    ]


def start(bench: ChatBench, **more: object) -> object:
    params = SessionStartParams(
        text="Made-up words.",
        request_id="req-start",
        **more,  # type: ignore[arg-type]
    )
    return run(bench.runner(ACTS).run("session.start", params, CLIENT))


def test_a_new_chat_is_as_it_was_started_and_so_is_its_first_message(
    bench: ChatBench,
) -> None:
    assert shown(start(bench, thinking="deep", answers="short")) == ("deep", "short")
    assert read(bench, STARTED) == ("deep", "short")
    # Still so once the lane began the session.
    bench.started(STARTED)
    assert read(bench, STARTED) == ("deep", "short")
    assert [row.how for row in waiting(bench)] == [
        HowToAnswer(thinking="deep", answers="short")
    ]


@pytest.mark.parametrize(
    ("thinking", "answers", "begun"),
    [("quick", None, ("quick", "explain")), (None, "short", ("max", "short"))],
)
def test_a_new_chat_takes_what_you_set_for_new_chats_and_keeps_it(
    bench: ChatBench,
    thinking: Thinking | None,
    answers: AnswerStyle | None,
    begun: tuple[Thinking, AnswerStyle],
) -> None:
    held = bench.context.settings.held
    was = held.get()
    held.put(replace(was, default_thinking="max", default_answers="explain"))
    assert shown(start(bench, thinking=thinking, answers=answers)) == begun
    # A later change is for later chats.
    held.put(was)
    assert read(bench, STARTED) == begun


# Sent again, once.


def answered_chat(
    folder: Path, kept: bool = False, copy: JsonObject | None = None
) -> ChatBench:
    """Give a chat with two models to choose from and one answered message, "m1"."""
    bench = bench_with(folder, "anthropic", copy=copy)
    history = History().start("Tea?", "m1", "run-9")
    history.answered()
    bench.save(CHAT, RUN_STARTED, {**RUN_START, "kept_here": kept}, run_id="run-9")
    for event in history.events[2:]:
        own = event.event_id if event.type == "user_message" else None
        bench.save(CHAT, event.type, event.payload, run_id="run-9", event_id=own)
    return bench


def again(
    bench: ChatBench, once: AnswerOnce, send_out: bool | None = None, req: str = "r-1"
) -> object:
    of = inbound_event_id("terminal", "m1")
    return send(bench, req, replaces=of, once=once, send_out=send_out)


def test_a_message_sent_again_may_be_answered_in_another_way_once(
    tmp_path: Path,
) -> None:
    bench = answered_chat(tmp_path)
    set_answering(bench, "quick", "short")
    once = AnswerOnce(model="local", thinking="deep")
    assert isinstance(again(bench, once), dict)
    (row,) = waiting(bench)
    # What it does not say is as the chat is set, which stays as it was.
    assert row.how == HowToAnswer(thinking="deep", answers="short", model="local")
    assert row.kept_here is True
    assert read(bench, CHAT) == ("quick", "short")


def test_once_is_only_for_a_message_sent_again(bench: ChatBench) -> None:
    why = refused(send(bench, once=AnswerOnce(thinking="deep")), "bad_request")
    assert why.message.text == ONLY_AGAIN
    assert waiting(bench) == []


def test_once_on_a_model_that_cannot_be_used_is_refused(tmp_path: Path) -> None:
    bench = answered_chat(tmp_path)
    refused(again(bench, AnswerOnce(model="gone")), "changed_since_shown")
    refused(again(bench, AnswerOnce(model="talker"), req="r-2"), "bad_request")
    assert waiting(bench) == []


def test_once_on_a_repository_changes_how_it_answers_and_not_its_model(
    tmp_path: Path,
) -> None:
    bench = answered_chat(tmp_path, copy={"workspace_id": "copy-1", "mode": "change"})
    why = refused(again(bench, AnswerOnce(model="local")), "bad_request")
    assert why.message.text == NOT_A_CHAT
    assert isinstance(again(bench, AnswerOnce(thinking="deep"), req="r-2"), dict)
    (row,) = waiting(bench)
    assert row.how == HowToAnswer(thinking="deep")


def test_once_elsewhere_sends_a_kept_chat_out_only_by_your_yes(tmp_path: Path) -> None:
    bench = answered_chat(tmp_path, kept=True)
    once = AnswerOnce(model="frontier")
    why = refused(again(bench, once), "goes_out")
    assert why.message.text == GOES_OUT
    assert waiting(bench) == [] and _sent_out(bench) == 0
    assert isinstance(again(bench, once, send_out=True, req="r-2"), dict)
    (row,) = waiting(bench)
    assert (row.kept_here, row.on_this_mac) == (False, False)
    # The yes is saved with the message.
    assert _sent_out(bench) == 1
    assert run(kept_now(CHAT, bench.events(CHAT), bench.log)) is False


def test_once_on_another_model_here_keeps_the_chat_here(tmp_path: Path) -> None:
    bench = answered_chat(tmp_path)
    kept_run(bench, "run-10")
    assert isinstance(again(bench, AnswerOnce(model="local"), send_out=True), dict)
    (row,) = waiting(bench)
    assert row.kept_here is True and _sent_out(bench) == 0


def _sent_out(bench: ChatBench) -> int:
    side = bench.events(side_log_id(CHAT))
    return [event.type for event in side].count(CHAT_SENT_OUT)
