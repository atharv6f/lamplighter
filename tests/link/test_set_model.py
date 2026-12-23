"""You set the model that answers one chat, through the act runner.

The stores are the real SQLite ones on one file, as the service has them,
so the change is saved in one transaction with its request.
"""

import dataclasses
from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.link import ACTS, OwnParts
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.sessions import session_get
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.core.event_types import CHAT_MODEL_SET, SESSION_STARTED
from lamplighter.core.session_model import model_now
from lamplighter.ports import RUN_END, RUN_STARTED, session_id_for, side_log_id
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import (
    SessionGetParams,
    SessionSetModelParams,
    SessionStartParams,
)
from tests.link.act_kit import refused
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.test_set_private import CHAT, RUN_DONE, RUN_START
from tests.link.version_kit import version_link, version_stores
from tests.settings_text import GOOD, with_local

# Beside the frontier and the local model, one that takes no tool calls.
TALKER = (
    GOOD[: GOOD.index("[[routes]]")]
    .replace('"frontier"', '"talker"')
    .replace("tool_calls = true", "tool_calls = false")
)
SETTINGS = with_local().replace("[[models]]", TALKER.lstrip() + "[[models]]", 1)


def bench_with(folder: Path, *keys: str) -> ChatBench:
    """Give a chat at rest, beside settings with three models and these keys."""
    folder.mkdir(exist_ok=True)
    bench = chat_bench(folder)
    stores = version_stores(folder, SETTINGS)
    version_link(folder, stores=stores).draft_put_in_use()
    models = ModelsParts(health=dict, down=dict, has_key=lambda name: name in keys)
    own = OwnParts([bench.context.own.get(ChatParts), stores, models])
    bench.context = dataclasses.replace(bench.context, own=own)
    bench.started(CHAT)
    bench.save(CHAT, RUN_STARTED, {**RUN_START, "private": False}, run_id="run-1")
    bench.save(CHAT, RUN_END, RUN_DONE, run_id="run-1")
    return bench


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    return bench_with(tmp_path, "anthropic")


def set_model(bench: ChatBench, model: str | None, session: str = CHAT) -> object:
    request = f"req-{bench.requests()}-{model}"
    params = SessionSetModelParams(session=session, model=model, request_id=request)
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
    bench.save(CHAT, RUN_STARTED, {**RUN_START, "private": False}, run_id="run-2")
    refused(set_model(bench, "local"), "run_open")
    assert changes(bench) == []


def test_only_a_chat_that_is_there_has_a_model_of_its_own(bench: ChatBench) -> None:
    job: JsonObject = {"channel": "jobs", "conversation": "sess-job", "mode": "auto"}
    bench.save("sess-job", SESSION_STARTED, job)
    refused(set_model(bench, "local", session="sess-job"), "bad_request")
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


def start(bench: ChatBench, model: str | None, private: bool = False) -> object:
    params = SessionStartParams(
        text="Made-up words.", private=private, model=model, request_id="req-start"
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


def test_a_private_chat_on_its_own_model_starts_with_the_usual_one_down(
    bench: ChatBench,
) -> None:
    # The watch asks only the models every chat starts on.
    bench.service.local_model_up = False
    assert shown(start(bench, "local", private=True)) == "local"
