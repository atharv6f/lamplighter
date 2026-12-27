"""You change a message you sent and send it again through the link."""

from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.app.link.changed_message import NOT_NOW
from lamplighter.app.link.files import FileParts
from lamplighter.app.link.sessions import ACTS
from lamplighter.core.kept_file import keep_file
from lamplighter.core.session_files import sent_files
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    AboutThing,
    AttachedFile,
    BlobHandle,
    Failure,
    ImagePart,
    Inbound,
    inbound_event_id,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import SessionSendParams
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.made_pdf import SCAN, drawn_pdf
from tests.run_history import History, inbound

CHAT = "sess-chat"
PHOTO = ImagePart(BlobHandle("a" * 64, 1_000, "image/png"), 280, 140)


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    """Give a chat with two messages, "m1" and "m2", each answered."""
    made = chat_bench(tmp_path)
    made.started(CHAT)
    history = History().start("Tea?", "m1")
    history.answered()
    history.start("Milk?", "m2", "run-2").answered()
    _save(made, history)
    return made


def _save(bench: ChatBench, history: History) -> None:
    for event in history.events:
        if event.type == "session_started":
            continue
        own_id = event.event_id if event.type == "user_message" else None
        bench.save(
            CHAT, event.type, event.payload, run_id=event.run_id, event_id=own_id
        )


def _open_run(bench: ChatBench, message: Inbound, **started: JsonValue) -> None:
    history = History().start(message.text, message.native_id, "run-3")
    begun, said = history.events[1:]
    bench.save(CHAT, begun.type, {**begun.payload, **started}, run_id="run-3")
    payload = user_message_payload(message)
    bench.save(CHAT, said.type, payload, run_id="run-3", event_id=said.event_id)


def _id(native_id: str) -> str:
    return inbound_event_id("terminal", native_id)


def _change(
    bench: ChatBench,
    of: str = "m2",
    text: str = "Oat milk?",
    request_id: str = "req-1",
    images: tuple[str, ...] | None = None,
    files: tuple[str, ...] | None = None,
) -> object:
    params = SessionSendParams(
        session=CHAT,
        text=text,
        images=images,
        files=files,
        replaces=_id(of),
        request_id=request_id,
    )
    return run(bench.runner(ACTS).run("session.send", params, CLIENT))


def _saved(bench: ChatBench) -> list[Inbound]:
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound for entry in pending]


def _refused(bench: ChatBench, found: object, reason: str) -> Refusal:
    """Check the refusal, and that nothing was saved, cut or woken."""
    assert isinstance(found, Refusal), found
    assert (found.reason, found.effect) == (reason, "none"), found
    assert bench.requests() == 0
    assert bench.service.stops_asked == [] and bench.service.woken == []
    return found


def test_a_changed_message_waits_as_one_row_that_names_what_it_replaces(
    bench: ChatBench,
) -> None:
    answer = _change(bench)
    assert isinstance(answer, dict), answer
    assert answer["message"] == inbound_event_id("mac", "req-1")
    assert answer["kept"] is False
    (row,) = _saved(bench)
    assert (row.text, row.replaces) == ("Oat milk?", _id("m2"))


def test_it_cuts_the_open_run_at_once_and_a_new_message_does_not(
    bench: ChatBench,
) -> None:
    new = SessionSendParams(session=CHAT, text="Sugar?", request_id="req-0")
    assert isinstance(run(bench.runner(ACTS).run("session.send", new, CLIENT)), dict)
    assert bench.service.stops_asked == []
    assert isinstance(_change(bench), dict)
    assert bench.service.stops_asked == [CHAT]
    assert bench.service.woken == ["lanes", "lanes"]
    assert bench.hub.waiting_told == 2


def test_it_keeps_what_the_earlier_one_was_about_and_that_it_stayed_on_this_mac(
    bench: ChatBench,
) -> None:
    about = AboutThing("job", "made-up-job")
    _open_run(bench, replace(inbound("m3", "Why?"), about=about), on_this_mac=True)
    assert isinstance(_change(bench, of="m3"), dict)
    (row,) = _saved(bench)
    assert (row.about, row.on_this_mac) == (about, True)


def test_it_may_name_the_images_of_the_earlier_one_again_and_no_others(
    bench: ChatBench,
) -> None:
    _open_run(bench, replace(inbound("m3", "Look."), images=(PHOTO,)))
    _refused(bench, _change(bench, of="m2", images=("a" * 64,)), "no_such")
    assert isinstance(_change(bench, of="m3", images=("a" * 64,)), dict)
    assert [row.images for row in _saved(bench)] == [(PHOTO,)]


def test_it_may_name_the_files_of_the_earlier_one_again_and_no_others(
    bench: ChatBench,
) -> None:
    parts = bench.context.own.get(FileParts)
    file = run(keep_file(parts.readers, parts.blobs, "tea.pdf", drawn_pdf(SCAN)))
    assert isinstance(file, AttachedFile), file
    (sent,) = sent_files([(file, "[Page 1, no text]\n\n")], 0)
    _open_run(bench, replace(inbound("m3", "Look."), files=(sent,)))
    named = (file.original.sha256,)
    _refused(bench, _change(bench, of="m2", files=named), "no_such")
    assert isinstance(_change(bench, of="m3", files=named), dict)
    assert [row.files for row in _saved(bench)] == [(sent,)]


def test_an_image_it_does_not_name_is_left_out(bench: ChatBench) -> None:
    _open_run(bench, replace(inbound("m3", "Look."), images=(PHOTO,)))
    assert isinstance(_change(bench, of="m3"), dict)
    assert [row.images for row in _saved(bench)] == [()]


def test_a_message_the_chat_does_not_hold_is_refused(bench: ChatBench) -> None:
    refused = _refused(bench, _change(bench, of="m9"), "changed_since_shown")
    assert refused.message.text == NOT_NOW


@pytest.mark.parametrize("waits", ["a changed message", "a job's brief"])
def test_it_is_refused_while_what_must_go_first_waits(
    bench: ChatBench, waits: str
) -> None:
    row = inbound("w1", "Made up.", CHAT)
    if waits == "a job's brief":
        row = replace(row, channel="jobs")
    else:
        row = replace(row, replaces=_id("m1"))
    assert not isinstance(run(bench.inbox.accept(row)), Failure)
    refused = _refused(bench, _change(bench), "work_going_on")
    assert "this chat" in refused.message.text
    assert len(_saved(bench)) == 1


def test_it_does_not_wait_for_another_chat_s_rows(bench: ChatBench) -> None:
    row = replace(inbound("w1", "Made up.", "sess-other"), replaces=_id("m1"))
    assert not isinstance(run(bench.inbox.accept(row)), Failure)
    assert isinstance(_change(bench), dict)


def test_at_the_cap_nothing_is_saved_and_the_answer_stays(bench: ChatBench) -> None:
    bench.day.runs = 10
    refused = _refused(bench, _change(bench), "cap_reached")
    assert "nothing was changed" in refused.message.text
    assert _saved(bench) == []


def test_with_the_model_on_this_mac_down_nothing_is_saved_when_it_must_stay_there(
    bench: ChatBench,
) -> None:
    _open_run(bench, inbound("m3", "Why?"), on_this_mac=True)
    bench.service.local_model_up = False
    refused = _refused(bench, _change(bench, of="m3"), "local_model_down")
    assert "nothing was changed" in refused.message.text
    # One that may use any model doesn't need it.
    assert isinstance(_change(bench, of="m2"), dict)


def test_in_safe_mode_it_is_kept_for_later(bench: ChatBench) -> None:
    bench.service.safe = True
    bench.day.runs = 10
    answer = _change(bench)
    assert isinstance(answer, dict) and answer["kept"] is True
    assert len(_saved(bench)) == 1


def test_one_over_the_inbox_s_bound_is_too_large(bench: ChatBench) -> None:
    _refused(bench, _change(bench, text="x" * 300_000), "too_large")
