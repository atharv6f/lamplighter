"""You start a chat through the link: its first message, and its mode beside it."""

from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.link import ActRunner
from lamplighter.app.link.mac_rows import CAP_REACHED, LOCAL_MODEL_DOWN
from lamplighter.app.link.sessions import ACTS, session_get
from lamplighter.core.event_types import MODE_CHANGED, SESSION_NAMED
from lamplighter.ports import (
    Failure,
    FolderRow,
    inbound_event_id,
    session_id_for,
    side_log_id,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_wire import to_wire
from tests.link.chat_kit import (
    CLIENT,
    ChatBench,
    as_set_up,
    bench_without_a_model,
    chat_bench,
    local_first,
    rows_kept,
    run,
    using,
)
from tests.link.version_kit import GOOD
from tests.settings_text import with_paid_first

TEXT = "Plan the made-up trip."
AT = "2026-11-26T07:00:00.000Z"
# The session a start with request `req-1` makes.
STARTED = session_id_for("mac", "req-1")


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    return chat_bench(tmp_path)


def _start(
    bench: ChatBench,
    text: str = TEXT,
    mode: records.PermissionMode | None = "ask",
    request_id: str = "req-1",
    runner: ActRunner | None = None,
) -> object:
    params = records.SessionStartParams(text=text, mode=mode, request_id=request_id)
    used = runner or bench.runner(ACTS)
    return run(used.run("session.start", params, CLIENT))


def _answer(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, found)


def _session(found: object) -> JsonObject:
    session = _answer(found)["session"]
    assert isinstance(session, dict), session
    return session


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


def _modes_saved(bench: ChatBench) -> list[JsonObject]:
    side = bench.events(side_log_id(STARTED))
    return [event.payload for event in side if event.type == MODE_CHANGED]


def test_a_start_saves_the_first_message_and_the_mode_together(
    bench: ChatBench,
) -> None:
    answer = _answer(_start(bench))
    assert bench.rows() == [("mac", STARTED, TEXT)]
    assert _modes_saved(bench) == [
        {"session": STARTED, "to": "ask", "was": None, "by": "you", "client": CLIENT}
    ]
    assert answer["message"] == inbound_event_id("mac", "req-1")
    assert answer["kept"] is False
    session = _session(answer)
    assert (session["id"], session["mode"], session["kept_here"]) == (
        STARTED,
        "ask",
        False,
    )
    assert session["state"] == "waiting"


def test_the_new_session_reads_back_as_the_start_gave_it(bench: ChatBench) -> None:
    answer = _answer(_start(bench))
    found = run(session_get(bench.context, records.SessionGetParams(session=STARTED)))
    assert not isinstance(found, Refusal | Failure), found
    assert to_wire(found.session) == answer["session"]


def test_with_no_mode_named_the_session_takes_your_default_now(
    tmp_path: Path,
) -> None:
    bench = chat_bench(tmp_path)
    bench.context = replace(bench.context, default_mode=lambda: "read_only")
    assert _session(_start(bench, mode=None))["mode"] == "read_only"
    assert [mode["to"] for mode in _modes_saved(bench)] == ["read_only"]


def test_a_start_on_a_model_on_this_mac_is_kept_here(bench: ChatBench) -> None:
    local_first(bench)
    assert _session(_start(bench))["kept_here"] is True
    # The row says so from the start, so another main model chosen before its
    # run begins does not send it out.
    assert rows_kept(bench) == [True]


def test_a_start_on_a_model_elsewhere_is_asked_nothing(bench: ChatBench) -> None:
    using(bench, with_paid_first())
    assert _session(_start(bench))["kept_here"] is False
    assert rows_kept(bench) == [False]


def test_the_lanes_wake_and_the_watches_hear_a_message_waits(bench: ChatBench) -> None:
    _start(bench)
    assert bench.service.woken == ["lanes"]
    assert bench.hub.waiting_told == 1


def test_a_repeat_names_the_same_session_and_saves_nothing_more(
    bench: ChatBench,
) -> None:
    runner = bench.runner(ACTS)
    first = _session(_start(bench, runner=runner))
    again = _session(_start(bench, runner=runner))
    assert again["id"] == first["id"] == STARTED
    assert len(bench.rows()) == 1 and len(_modes_saved(bench)) == 1
    assert bench.requests() == 1


def test_two_starts_are_two_sessions(bench: ChatBench) -> None:
    runner = bench.runner(ACTS)
    first = _session(_start(bench, request_id="req-1", runner=runner))
    second = _session(_start(bench, request_id="req-2", runner=runner))
    assert first["id"] != second["id"]
    assert len(bench.rows()) == 2


def test_in_safe_mode_the_chat_is_kept_and_nothing_is_refused(
    bench: ChatBench,
) -> None:
    bench.service.safe = True
    bench.day.micro_dollars = 9_000_000
    answer = _answer(_start(bench))
    assert answer["kept"] is True
    assert _session(answer)["state"] == "kept"
    assert len(bench.rows()) == 1


def test_a_first_message_over_the_inbox_bound_is_too_large(bench: ChatBench) -> None:
    _refused(_start(bench, text="x" * 300_000), "too_large")
    assert bench.rows() == [] and bench.requests() == 0
    assert not bench.events(side_log_id(STARTED))


def test_at_the_runs_cap_the_chat_is_saved_and_the_answer_says_so(
    bench: ChatBench,
) -> None:
    # A first message always starts a run, so the runs cap ends it.
    bench.day.runs = 10
    refused = _refused(_start(bench), "cap_reached")
    assert refused.effect == "done" and refused.message.text == CAP_REACHED
    assert len(bench.rows()) == 1 and len(_modes_saved(bench)) == 1
    assert bench.requests() == 1
    assert bench.service.woken == ["lanes"]


def test_a_chat_kept_here_with_the_local_model_down_is_saved_and_told(
    bench: ChatBench,
) -> None:
    local_first(bench)
    bench.service.local_model_up = False
    refused = _refused(_start(bench), "local_model_down")
    assert refused.effect == "done" and refused.message.text == LOCAL_MODEL_DOWN
    assert len(bench.rows()) == 1


def test_a_chat_on_a_model_elsewhere_does_not_need_the_local_model(
    bench: ChatBench,
) -> None:
    bench.service.local_model_up = False
    assert _answer(_start(bench))["kept"] is False


def _start_filed(bench: ChatBench, folder: str) -> object:
    params = records.SessionStartParams(text=TEXT, folder=folder, request_id="req-1")
    return run(bench.runner(ACTS).run("session.start", params, CLIENT))


def test_a_chat_filed_in_a_folder_is_saved_with_it(bench: ChatBench) -> None:
    folder = FolderRow(folder_id="fold-1", name="Made-up trips", created_at=AT)
    bench.service.folders.append(folder)
    assert _session(_start_filed(bench, "fold-1"))["folder"] == "fold-1"
    side = bench.events(side_log_id(STARTED))
    assert [event.payload for event in side if event.type == SESSION_NAMED] == [
        {"session": STARTED, "folder": "fold-1"}
    ]
    found = run(session_get(bench.context, records.SessionGetParams(session=STARTED)))
    assert not isinstance(found, Refusal | Failure), found
    assert found.session.folder == "fold-1"


def test_a_chat_filed_in_a_folder_that_is_not_there_is_refused(
    bench: ChatBench,
) -> None:
    _refused(_start_filed(bench, "fold-1"), "no_such")
    assert bench.rows() == [] and bench.requests() == 0


def test_a_chat_begun_before_a_model_is_chosen_is_not_made(tmp_path: Path) -> None:
    bench = bench_without_a_model(tmp_path)
    assert _refused(_start(bench), "no_model").effect == "none"
    assert bench.rows() == [] and not bench.events(side_log_id(STARTED))
    assert _answer(_start(using(bench, GOOD)))["kept"] is False


def test_after_set_up_without_a_model_a_start_is_refused_and_not_saved(
    bench: ChatBench,
) -> None:
    as_set_up(bench)
    assert _refused(_start(bench), "no_model").effect == "none"
    assert bench.rows() == [] and not bench.events(side_log_id(STARTED))
    bench.service.not_fetched = frozenset()
    assert _answer(_start(bench))["kept"] is False
