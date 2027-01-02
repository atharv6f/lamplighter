"""You set the model that answers one chat, through the act runner.

The stores are the real SQLite ones on one file, as the service has them,
so the change is saved in one transaction with its request.
"""

import dataclasses
from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.link import ACTS, OwnParts
from lamplighter.app.link.chat_model import A_CHAT, GOES_OUT
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.sessions import session_get
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.core import kept_now, session_is_kept
from lamplighter.core.event_types import (
    CHAT_MODEL_SET,
    CHAT_SENT_OUT,
    READ_VERSION,
    SESSION_STARTED,
)
from lamplighter.core.session_model import model_now, model_of_turn
from lamplighter.ports import (
    COMMENT_CHANNEL,
    RUN_END,
    RUN_STARTED,
    ActChange,
    Failure,
    Inbound,
    NewEvent,
    SavedAct,
    Sender,
    job_session_id,
    session_id_for,
    side_log_id,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import (
    SessionGetParams,
    SessionSetModelParams,
    SessionStartParams,
)
from tests.link.act_kit import refused
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.version_kit import version_link, version_stores
from tests.settings_text import GOOD, with_local

CHAT = "sess-chat"
RUN_START: JsonObject = {
    "config_id": "config-1",
    "code_revision": "0a1b2c3",
    "trigger": "message",
    "attempt": 1,
    "check": {"name": "none"},
}
RUN_DONE: JsonObject = {"reason": "done", "detail": "", "second_look": []}

# Beside the frontier and the local model, one that takes no tool calls.
TALKER = (
    GOOD[: GOOD.index("[[routes]]")]
    .replace('"frontier"', '"talker"')
    .replace("tool_calls = true", "tool_calls = false")
)
SETTINGS = with_local().replace("[[models]]", TALKER.lstrip() + "[[models]]", 1)


def bench_with(folder: Path, *keys: str, copy: JsonObject | None = None) -> ChatBench:
    """Give a chat at rest, beside settings with three models and these keys.

    With `copy`, its first run worked in that copy of a repository.
    """
    folder.mkdir(exist_ok=True)
    bench = chat_bench(folder)
    stores = version_stores(folder, SETTINGS)
    version_link(folder, stores=stores).draft_put_in_use()
    models = ModelsParts(health=dict, down=dict, has_key=lambda name: name in keys)
    own = OwnParts([bench.context.own.get(ChatParts), stores, models])
    bench.context = dataclasses.replace(bench.context, own=own)
    bench.started(CHAT)
    began: JsonObject = {**RUN_START, "kept_here": False, "workspace": copy}
    bench.save(CHAT, RUN_STARTED, began, run_id="run-1")
    bench.save(CHAT, RUN_END, RUN_DONE, run_id="run-1")
    return bench


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    return bench_with(tmp_path, "anthropic")


def set_model(
    bench: ChatBench,
    model: str | None,
    session: str = CHAT,
    send_out: bool | None = None,
) -> object:
    request = f"req-{bench.requests()}-{model}"
    params = SessionSetModelParams(
        session=session, model=model, request_id=request, send_out=send_out
    )
    return run(bench.runner(ACTS).run("session.set_model", params, CLIENT))


def changes(bench: ChatBench) -> list[JsonObject]:
    found = bench.events(side_log_id(CHAT))
    return [event.payload for event in found if event.type == CHAT_MODEL_SET]


def shown(found: object) -> object:
    assert isinstance(found, dict), found
    session = cast(JsonObject, found)["session"]
    assert isinstance(session, dict), session
    return session["model"]


@pytest.mark.parametrize("model", ["local", "frontier"])
def test_a_chat_is_given_a_model_and_then_the_main_one_again(
    bench: ChatBench, model: str
) -> None:
    assert shown(set_model(bench, model)) == model
    assert changes(bench) == [{"session": CHAT, "to": model, "client": CLIENT}]
    assert run(model_now(CHAT, bench.log)) == model
    assert shown(set_model(bench, None)) is None
    assert run(model_now(CHAT, bench.log)) is None


def test_setting_it_to_what_it_is_saves_nothing(bench: ChatBench) -> None:
    assert shown(set_model(bench, None)) is None
    assert changes(bench) == []


def test_an_open_run_keeps_the_model_it_started_with(bench: ChatBench) -> None:
    bench.save(CHAT, RUN_STARTED, {**RUN_START, "kept_here": False}, run_id="run-2")
    refused(set_model(bench, "local"), "run_open")
    assert changes(bench) == []


def test_a_chat_s_own_run_sets_the_model_its_next_one_begins_with(
    bench: ChatBench,
) -> None:
    bench.save(CHAT, RUN_STARTED, {**RUN_START, "kept_here": False}, run_id="run-2")
    params = SessionSetModelParams(session=CHAT, model="local", request_id="req-chat")
    assert shown(run(bench.runner(ACTS).run("session.set_model", params, A_CHAT)))
    assert run(model_now(CHAT, bench.log)) == "local"

    def of_turn() -> object:
        return run(model_of_turn(CHAT, bench.events(CHAT), bench.log))

    # A run cut off here by a restart goes on with the model it began with.
    assert of_turn() is None
    bench.save(CHAT, RUN_END, RUN_DONE, run_id="run-2")
    assert of_turn() == "local"


def test_only_a_chat_that_is_there_has_a_model_of_its_own(bench: ChatBench) -> None:
    helper: JsonObject = {
        "channel": COMMENT_CHANNEL,
        "conversation": "sess-helper",
        "mode": "auto",
    }
    bench.save("sess-helper", SESSION_STARTED, helper)
    refused(set_model(bench, "local", session="sess-helper"), "bad_request")
    refused(set_model(bench, "local", session="sess-none"), "no_such")


def test_a_model_the_settings_in_use_do_not_name_is_refused(bench: ChatBench) -> None:
    refused(set_model(bench, "gone"), "changed_since_shown")
    assert changes(bench) == []


def test_a_model_no_run_could_use_is_refused_with_why(bench: ChatBench) -> None:
    why = refused(set_model(bench, "talker"), "bad_request")
    assert "takes no tool calls" in why.message.text
    assert changes(bench) == []


def test_a_model_with_no_key_is_refused_and_one_on_this_mac_needs_none(
    tmp_path: Path,
) -> None:
    bench = bench_with(tmp_path / "no-key")
    refused(set_model(bench, "frontier"), "no_key")
    assert shown(set_model(bench, "local")) == "local"


STARTED = session_id_for("mac", "req-start")


def start(bench: ChatBench, model: str | None) -> object:
    params = SessionStartParams(
        text="Made-up words.", model=model, request_id="req-start"
    )
    return run(bench.runner(ACTS).run("session.start", params, CLIENT))


def started_on(bench: ChatBench) -> str | None:
    """Give the model of the new chat, as its page reads it."""
    found = run(session_get(bench.context, SessionGetParams(session=STARTED)))
    return found.session.model  # type: ignore[union-attr]


@pytest.mark.parametrize("model", ["local", "frontier"])
def test_a_new_chat_has_the_model_it_was_started_with(
    bench: ChatBench, model: str
) -> None:
    assert shown(start(bench, model)) == model
    assert run(model_now(STARTED, bench.log)) == model
    assert started_on(bench) == model
    # Still there once the lane began the session.
    bench.started(STARTED)
    assert started_on(bench) == model


def test_a_new_chat_with_no_model_named_is_on_the_main_one(bench: ChatBench) -> None:
    assert shown(start(bench, None)) is None
    events = bench.events(side_log_id(STARTED))
    assert CHAT_MODEL_SET not in [event.type for event in events]


def test_a_new_chat_on_a_model_it_cannot_use_is_not_started(tmp_path: Path) -> None:
    bench = bench_with(tmp_path / "no-key")
    refused(start(bench, "frontier"), "no_key")
    refused(start(bench, "gone"), "changed_since_shown")
    assert bench.rows() == []
    assert not bench.events(side_log_id(STARTED))


def test_a_chat_on_its_own_model_here_starts_with_the_usual_one_down(
    bench: ChatBench,
) -> None:
    # The watch asks only the models every chat starts on.
    bench.service.local_model_up = False
    assert shown(start(bench, "local")) == "local"


def kept_run(bench: ChatBench, run_id: str) -> None:
    """Save one whole run of the chat on a model on this Mac."""
    bench.save(CHAT, RUN_STARTED, {**RUN_START, "kept_here": True}, run_id=run_id)
    bench.save(CHAT, RUN_END, RUN_DONE, run_id=run_id)


def kept(bench: ChatBench) -> bool | Failure:
    """Say whether the chat's next run is kept on this Mac."""
    return run(kept_now(CHAT, bench.events(CHAT), bench.log))


def side_types(bench: ChatBench) -> list[str]:
    """Give the type of each event in the chat's side log."""
    return [event.type for event in bench.events(side_log_id(CHAT))]


@pytest.mark.parametrize("model", ["frontier", None])
def test_a_chat_kept_here_goes_elsewhere_only_by_your_yes(
    bench: ChatBench, model: str | None
) -> None:
    kept_run(bench, "run-2")
    assert shown(set_model(bench, "local")) == "local"
    refusal = refused(set_model(bench, model), "goes_out")
    assert refusal.message.text == GOES_OUT
    assert kept(bench) is True and len(changes(bench)) == 1
    found = set_model(bench, model, send_out=True)
    assert shown(found) == model
    assert cast(JsonObject, cast(JsonObject, found)["session"])["kept_here"] is False
    assert kept(bench) is False
    # The yes is saved first: a reader never sees the new model on a kept chat.
    assert side_types(bench)[-2:] == [CHAT_SENT_OUT, CHAT_MODEL_SET]
    # What other chats go by has not changed.
    assert session_is_kept(bench.events(CHAT))


def test_a_job_s_session_is_sent_out_too_once_its_run_is_over(
    bench: ChatBench,
) -> None:
    # A night run that stopped on the Mac's model is answered in its own session.
    job = job_session_id("morning-mail:made-up")
    began: JsonObject = {"channel": "jobs", "conversation": job, "mode": "auto"}
    bench.save(job, SESSION_STARTED, began)
    bench.save(job, RUN_STARTED, {**RUN_START, "kept_here": True}, run_id="run-j")
    bench.save(job, RUN_END, RUN_DONE, run_id="run-j")
    refused(set_model(bench, "frontier", session=job), "goes_out")
    sent = set_model(bench, "frontier", session=job, send_out=True)
    assert shown(sent) == "frontier"


def test_it_is_asked_also_when_the_chat_names_that_model_already(
    bench: ChatBench,
) -> None:
    # Your main model was on this Mac when the chat ran, and is not now.
    kept_run(bench, "run-2")
    refused(set_model(bench, None), "goes_out")
    assert shown(set_model(bench, None, send_out=True)) is None
    assert kept(bench) is False


def test_a_run_here_after_your_yes_keeps_the_chat_here_again(bench: ChatBench) -> None:
    kept_run(bench, "run-2")
    assert shown(set_model(bench, "frontier", send_out=True)) == "frontier"
    assert shown(set_model(bench, "local")) == "local"
    kept_run(bench, "run-3")
    refused(set_model(bench, "frontier"), "goes_out")


def test_a_chat_that_was_never_here_is_asked_nothing_and_saves_no_yes(
    bench: ChatBench,
) -> None:
    assert shown(set_model(bench, "frontier", send_out=True)) == "frontier"
    assert CHAT_SENT_OUT not in side_types(bench)


def test_another_model_on_this_mac_needs_no_yes(bench: ChatBench) -> None:
    kept_run(bench, "run-2")
    assert shown(set_model(bench, "local")) == "local"
    assert CHAT_SENT_OUT not in side_types(bench) and kept(bench) is True


def test_a_run_that_starts_just_before_the_save_stops_the_yes(
    bench: ChatBench, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept_run(bench, "run-2")
    save = bench.acts.save

    async def after_a_start(act: SavedAct | None, change: ActChange) -> int | Failure:
        events = await bench.log.read(CHAT, 0)
        assert not isinstance(events, Failure)
        start = NewEvent(
            RUN_STARTED,
            READ_VERSION[RUN_STARTED],
            {**RUN_START, "kept_here": True},
            utc_text(bench.clock.now()),
            run_id="run-3",
        )
        added = await bench.log.append(CHAT, [start], len(events))
        assert not isinstance(added, Failure), added
        return await save(act, change)

    monkeypatch.setattr(bench.acts, "save", after_a_start)
    refused(set_model(bench, "frontier", send_out=True), "run_open")
    assert changes(bench) == [] and kept(bench) is True


def test_a_message_that_waits_goes_first(bench: ChatBench) -> None:
    # Sent while the chat was kept here, it is answered by a model on this Mac.
    kept_run(bench, "run-2")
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
        kept_here=True,
    )
    assert not isinstance(run(bench.inbox.accept(row)), Failure)
    refused(set_model(bench, "frontier", send_out=True), "run_open")
    assert kept(bench) is True
