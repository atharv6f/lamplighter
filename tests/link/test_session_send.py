"""You send a message to a session through the link: one inbox row on `mac`."""

import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from lamplighter.app.link import ActRunner
from lamplighter.app.link.mac_rows import CAP_REACHED, LOCAL_MODEL_DOWN
from lamplighter.app.link.sessions import ACTS
from lamplighter.app.link.wire_sessions import wire_sessions
from lamplighter.core.event_types import CHAT_MODEL_SET, RUN_STARTED, SESSION_STARTED
from lamplighter.ports import (
    RUN_END,
    Failure,
    Inbound,
    inbound_event_id,
    side_log_id,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import SessionSendParams
from tests.link.chat_kit import (
    CLIENT,
    ChatBench,
    as_set_up,
    bench_without_a_model,
    chat_bench,
    local_first,
    run,
    using,
)
from tests.link.version_kit import GOOD

CHAT = "sess-chat"


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    return chat_bench(tmp_path)


def _send(
    bench: ChatBench,
    text: str = "Tidy the made-up notes.",
    request_id: str = "req-1",
    session: str = CHAT,
    skill: str | None = None,
    runner: ActRunner | None = None,
) -> object:
    params = SessionSendParams(
        session=session, text=text, skill=skill, request_id=request_id
    )
    used = runner or bench.runner(ACTS)
    return run(used.run("session.send", params, CLIENT))


def _answer(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, found)


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


def _waiting(bench: ChatBench) -> list[Inbound]:
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound for entry in pending]


def _kept_run(bench: ChatBench, kept_here: bool = True) -> None:
    payload: JsonObject = {
        "config_id": "c" * 64,
        "code_revision": "0a1b2c3",
        "trigger": "message",
        "attempt": 0,
        "check": {"name": "none", "hash": "h" * 64},
        "kept_here": kept_here,
    }
    bench.save(CHAT, RUN_STARTED, payload, run_id="run-1")


def test_a_message_is_saved_as_one_row_on_mac_with_its_request(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    answer = _answer(_send(bench, skill="weekly-notes"))
    assert answer["message"] == inbound_event_id("mac", "req-1")
    assert answer["kept"] is False
    assert bench.rows() == [("mac", CHAT, "Tidy the made-up notes.")]
    (row,) = _waiting(bench)
    assert (row.native_id, row.skill, row.sender.verified) == (
        "req-1",
        "weekly-notes",
        True,
    )
    assert bench.requests() == 1


def test_the_lanes_wake_and_the_watches_hear_a_message_waits(bench: ChatBench) -> None:
    bench.started(CHAT)
    _send(bench)
    assert bench.service.woken == ["lanes"]
    assert bench.hub.waiting_told == 1


def test_a_repeat_saves_nothing_more_and_gives_the_first_result(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    runner = bench.runner(ACTS)
    first = _answer(_send(bench, runner=runner))
    again = _answer(_send(bench, runner=runner))
    assert again["message"] == first["message"]
    assert len(bench.rows()) == 1 and bench.requests() == 1


def test_a_message_to_a_session_whose_first_message_waits_joins_it(
    bench: ChatBench,
) -> None:
    runner = bench.runner(ACTS)
    bench.started(CHAT)
    _send(bench, request_id="req-1", runner=runner)
    _send(bench, text="And the made-up list.", request_id="req-2", runner=runner)
    assert [text for _, _, text in bench.rows()] == [
        "Tidy the made-up notes.",
        "And the made-up list.",
    ]


def test_in_safe_mode_the_message_is_kept_and_nothing_is_refused(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    bench.service.safe = True
    bench.day.micro_dollars = 9_000_000
    assert _answer(_send(bench))["kept"] is True
    assert len(bench.rows()) == 1


def test_a_session_that_never_was_is_refused_with_nothing_saved(
    bench: ChatBench,
) -> None:
    _refused(_send(bench), "no_such")
    assert bench.rows() == [] and bench.requests() == 0


def test_a_deleted_session_is_gone_and_its_id_never_comes_back(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    bench.deleted(CHAT)
    _refused(_send(bench), "session_gone")
    assert bench.rows() == []


@pytest.mark.parametrize("kind", ["service", "helper"])
def test_a_session_you_do_not_talk_to_is_refused(bench: ChatBench, kind: str) -> None:
    if kind == "service":
        bench.save(CHAT, SESSION_STARTED, {"channel": "service", "conversation": CHAT})
    else:
        parent = {
            "session_id": "sess-parent",
            "run_id": "run-1",
            "intent_seq": 2,
            "kind": "explorer",
            "depth": 1,
        }
        payload: JsonObject = {
            "channel": "sub_run",
            "conversation": CHAT,
            "parent": parent,
        }
        bench.save(CHAT, SESSION_STARTED, payload)
    _refused(_send(bench), "bad_request")
    assert bench.rows() == []


def test_a_message_over_the_inbox_bound_is_too_large(bench: ChatBench) -> None:
    bench.started(CHAT)
    _refused(_send(bench, text="x" * 300_000), "too_large")
    assert bench.rows() == [] and bench.requests() == 0


def test_at_the_dollars_cap_the_message_is_saved_and_the_answer_says_so(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    bench.day.micro_dollars = 5_000_000
    refused = _refused(_send(bench), "cap_reached")
    assert refused.effect == "done" and refused.message.text == CAP_REACHED
    assert len(bench.rows()) == 1 and bench.requests() == 1


def test_at_the_dollars_cap_even_a_message_that_joins_an_open_run_is_told(
    bench: ChatBench,
) -> None:
    # The lane ends any pass at the dollars cap, an open run's included.
    bench.started(CHAT)
    _kept_run(bench, kept_here=False)
    bench.day.micro_dollars = 5_000_000
    assert _refused(_send(bench), "cap_reached").effect == "done"


def test_at_the_dollars_cap_a_chat_on_a_model_of_this_mac_is_not_told(
    bench: ChatBench,
) -> None:
    free = local_first(bench)
    free.started(CHAT)
    free.day.micro_dollars = 5_000_000
    assert _answer(_send(free))["kept"] is False


def test_at_the_dollars_cap_a_chat_with_a_paid_model_of_its_own_is_told(
    bench: ChatBench,
) -> None:
    free = local_first(bench)
    free.started(CHAT)
    own: JsonObject = {"session": CHAT, "to": "frontier", "client": "Made-up"}
    free.save(side_log_id(CHAT), CHAT_MODEL_SET, own)
    free.day.micro_dollars = 5_000_000
    assert _refused(_send(free), "cap_reached").effect == "done"


def test_at_the_dollars_cap_no_chat_is_told_while_all_work_stays_here(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    held = bench.context.settings.held
    held.put(dataclasses.replace(held.get(), keep_here=True))
    bench.day.micro_dollars = 5_000_000
    assert _answer(_send(bench))["kept"] is False


def test_at_the_dollars_cap_a_kept_session_is_not_told(bench: ChatBench) -> None:
    # Its runs use only the model on this Mac and spend no dollars, so the
    # lane does not end them at the dollars cap.
    bench.started(CHAT)
    _kept_run(bench)
    bench.day.micro_dollars = 5_000_000
    assert _answer(_send(bench))["kept"] is False


def test_at_the_runs_cap_a_message_that_starts_a_run_is_saved_and_told(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    bench.day.runs = 10
    assert _refused(_send(bench), "cap_reached").effect == "done"
    assert len(bench.rows()) == 1


def test_at_the_dollars_cap_a_kept_session_s_new_run_is_not_told(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    _kept_run(bench)
    ended: JsonObject = {"reason": "done", "detail": "", "second_look": []}
    bench.save(CHAT, RUN_END, ended, run_id="run-1")
    bench.day.micro_dollars = 5_000_000
    assert _answer(_send(bench))["kept"] is False


def test_at_the_runs_cap_a_kept_session_s_new_run_is_still_told(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    _kept_run(bench)
    ended: JsonObject = {"reason": "done", "detail": "", "second_look": []}
    bench.save(CHAT, RUN_END, ended, run_id="run-1")
    bench.day.runs = 10
    assert _refused(_send(bench), "cap_reached").effect == "done"


def test_at_the_runs_cap_a_message_that_joins_an_open_run_is_taken(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    _kept_run(bench)
    bench.day.runs = 10
    assert _answer(_send(bench))["kept"] is False


def test_a_repeat_of_a_message_saved_at_the_cap_gets_the_same_refusal(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    bench.day.micro_dollars = 5_000_000
    runner = bench.runner(ACTS)
    _refused(_send(bench, runner=runner), "cap_reached")
    bench.day.micro_dollars = 0
    assert _refused(_send(bench, runner=runner), "cap_reached").effect == "done"
    assert len(bench.rows()) == 1


def test_a_kept_session_with_the_local_model_down_saves_and_tells(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    _kept_run(bench)
    bench.service.local_model_up = False
    refused = _refused(_send(bench), "local_model_down")
    assert refused.effect == "done" and refused.message.text == LOCAL_MODEL_DOWN
    assert [row.kept_here for row in _waiting(bench)] == [True]


def test_a_kept_chat_with_a_model_of_its_own_does_not_ask_the_main_one(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    _kept_run(bench)
    own: JsonObject = {"session": CHAT, "to": "other", "client": "Made-up"}
    bench.save(side_log_id(CHAT), CHAT_MODEL_SET, own)
    bench.service.local_model_up = False
    assert isinstance(_send(bench), dict)


def test_a_session_that_is_not_kept_does_not_need_the_local_model(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    bench.service.local_model_up = False
    assert _answer(_send(bench))["kept"] is False


def test_a_message_saved_at_the_cap_still_wakes_the_lanes_and_the_watches(
    bench: ChatBench,
) -> None:
    # The row waits all the same, and the lane ends the run it starts.
    bench.started(CHAT)
    bench.day.micro_dollars = 5_000_000
    _refused(_send(bench), "cap_reached")
    assert bench.service.woken == ["lanes"]
    assert bench.hub.waiting_told == 1


def test_with_no_model_on_this_mac_a_kept_session_is_told_it_is_down(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    _kept_run(bench)
    bench.service.local_model_up = None
    assert _refused(_send(bench), "local_model_down").effect == "done"


def test_one_answering_model_on_this_mac_of_two_is_enough(bench: ChatBench) -> None:
    bench.started(CHAT)
    _kept_run(bench)
    bench.service.second_local_model = True
    bench.service.local_model_up = False
    assert _answer(_send(bench))["kept"] is False


def test_the_reader_wires_no_parts_for_a_message(tmp_path: Path) -> None:
    # The reader serves reads alone, so `session.send` is not offered there.
    sources = cast(Any, SimpleNamespace(service=None))
    assert wire_sessions(sources) is None


@pytest.mark.parametrize("safe", [False, True])
def test_a_message_before_a_model_is_chosen_stays_with_you(
    tmp_path: Path, safe: bool
) -> None:
    bench = bench_without_a_model(tmp_path)
    bench.service.safe = safe
    bench.started(CHAT)
    refused = _refused(_send(bench), "no_model")
    assert refused.effect == "none"
    assert "Settings, Models" in refused.message.text
    assert bench.rows() == []
    assert bench.service.woken == []


def test_the_same_message_goes_once_a_model_is_chosen(tmp_path: Path) -> None:
    bench = bench_without_a_model(tmp_path)
    bench.started(CHAT)
    _refused(_send(bench), "no_model")
    using(bench, GOOD)
    _answer(_send(bench, request_id="req-2"))
    assert len(bench.rows()) == 1


@pytest.mark.parametrize("safe", [False, True])
def test_after_set_up_without_a_model_a_message_stays_with_you(
    bench: ChatBench, safe: bool
) -> None:
    as_set_up(bench)
    bench.service.safe = safe
    bench.started(CHAT)
    _refused(_send(bench), "no_model")
    assert bench.rows() == []
    # Once its weights are there it is a model like any other.
    bench.service.not_fetched = frozenset()
    _answer(_send(bench, request_id="req-2"))


def test_a_model_of_the_chats_own_or_a_second_one_answers_in_its_place(
    bench: ChatBench,
) -> None:
    as_set_up(bench)
    bench.started(CHAT)
    own: JsonObject = {"session": CHAT, "to": "other", "client": "Made-up"}
    bench.save(side_log_id(CHAT), CHAT_MODEL_SET, own)
    _answer(_send(bench))
    other = "s-other"
    bench.started(other)
    local_first(bench)
    _answer(_send(bench, session=other, request_id="req-2"))
