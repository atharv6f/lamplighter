"""`run.step`: one step in full, with its call, its result and the model's words."""

import dataclasses
import json

from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.app.link.run_step import run_step
from lamplighter.core.event_types import MODEL_RESPONSE, TOOL_INTENT, TOOL_RESULT
from lamplighter.core.harness_texts import with_repeat_warning
from lamplighter.core.link.step_in_full import StepPlace, step_place
from lamplighter.ports import (
    BlobHandle,
    Event,
    Failure,
    ImagePart,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    Usage,
    to_plain,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import TEXT_CHARS, Refusal
from tests.link.made_events import SESSION, Log
from tests.link.run_record_kit import saved_record
from tests.link.test_session_reads import run, saved
from tests.run_history import reply_payload

type _Part = TextPart | ReasoningPart | ToolCallPart

_READ = ToolCallPart(
    id="call-1",
    name="read_file",
    arguments={"path": "notes.txt", "lines": [1, 2], "whole": True},
)
_EDIT = ToolCallPart(id="call-2", name="edit_file", arguments={"path": "notes.txt"})
_FETCH = ToolCallPart(
    id="call-3", name="web_fetch", arguments={"url": "https://made-up.example"}
)
_THINKING = ReasoningPart(text="Made-up thinking.", made_by="made-up-model", opaque={})
_WORDS = TextPart(text="Made-up words beside the call.")
_KEPT = BlobHandle(sha256="9" * 64, size=40_000, media_type="text/plain")
_SUMMARIZED = frozenset({"made-up-model"})


def _reply(log: Log, *parts: _Part) -> Event:
    usage = Usage(input_uncached=10, cache_read=2, cache_write=3, output=5)
    payload = reply_payload(parts, "tool_calls", usage, 30, None)
    return log.in_run(MODEL_RESPONSE, payload)


def _intent(log: Log, call: ToolCallPart, **more: JsonValue) -> Event:
    payload: JsonObject = {
        "call_id": call.id,
        "name": call.name,
        "action_class": "read",
        "outward": False,
        "seen_by_others": False,
        "decision": "allow",
        "rule_id": "allow_reads",
    }
    return log.in_run(TOOL_INTENT, {**payload, **more})


def _result(log: Log, call: ToolCallPart, **more: JsonValue) -> Event:
    payload: JsonObject = {
        "call_id": call.id,
        "text": "Made-up output.",
        "is_error": False,
    }
    return log.in_run(TOOL_RESULT, {**payload, **more})


def _started(log: Log, *parts: _Part) -> list[Event]:
    # A session whose run's first reply holds these parts.
    return [log.started(), log.run(), log.asked_model(), _reply(log, *parts)]


def _context(
    events: list[Event], summarized_by: frozenset[str] = frozenset()
) -> LinkContext:
    parts = RunRecordParts(
        effects=saved_record().ledger,
        blobs=InMemoryBlobStore(1_000),
        undoer=None,
        summarized_by=summarized_by,
    )
    return dataclasses.replace(saved(*events), own=OwnParts([parts]))


def _asked(
    context: LinkContext, step: str, session: str = SESSION
) -> records.RunStepReturns | Refusal | Failure:
    params = records.RunStepParams(session=session, step=step)
    return run(run_step(context, params))


def _found(context: LinkContext, step: str) -> records.RunStepReturns:
    found = _asked(context, step)
    assert isinstance(found, records.RunStepReturns), found
    return found


def _step_id(reply: int, place: int = 0) -> str:
    return f"{SESSION}/{reply}/{place}"


def test_a_step_is_given_with_its_arguments_result_and_the_models_words() -> None:
    log = Log()
    events = _started(log, _THINKING, _WORDS, _READ)
    events += [_intent(log, _READ), _result(log, _READ)]
    found = _found(_context(events), _step_id(4))
    assert (found.step.id, found.step.tool, found.step.state) == (
        _step_id(4),
        "read_file",
        "done",
    )
    assert [(a.name, a.value.text, a.value.source) for a in found.arguments] == [
        ("path", "notes.txt", "model"),
        ("lines", "[1, 2]", "model"),
        ("whole", "true", "model"),
    ]
    assert found.result is not None
    assert (found.result.text, found.result.source) == ("Made-up output.", "harness")
    assert (found.result.cut, found.result_failed) == (False, False)
    assert found.model_words is not None
    assert (found.model_words.text, found.model_words.source) == (
        "Made-up thinking.\n\nMade-up words beside the call.",
        "model",
    )
    assert found.words_are_summary is False
    assert (found.question, found.effect) == (None, None)
    assert found.at_pos == events[-1].pos


def _outside_result(text: str) -> records.MarkedText:
    # What the link gives of a page's saved result.
    log = Log()
    events = [*_started(log, _FETCH), _intent(log, _FETCH)]
    events.append(_result(log, _FETCH, text=text, outside=True))
    result = _found(_context(events), _step_id(4)).result
    assert result is not None
    return result


def test_text_from_outside_is_given_without_the_wrapper_the_model_reads() -> None:
    words = "First line.\nSecond\u0007 line."
    wrapped = json.dumps({"from": "web_fetch", "outside_text": words, "note": "Cut."})
    result = _outside_result(wrapped)
    assert (result.text, result.source) == (words, "outside")
    # The bell is named as a hidden character, where the wrapper spelled it out.
    assert [mark.name for mark in result.unseen] == ["U+000A", "U+0007"]


def test_the_wrapper_is_taken_off_before_a_repeat_warning() -> None:
    wrapped = json.dumps({"from": "web_fetch", "outside_text": "Made-up page."})
    assert _outside_result(with_repeat_warning(wrapped)).text == "Made-up page."


def test_outside_text_saved_with_no_wrapper_is_given_as_saved() -> None:
    for saved_text in ("Made-up page.", "[1, 2]", '{"from": "web_fetch"}'):
        assert _outside_result(saved_text).text == saved_text


def test_text_that_only_looks_wrapped_is_given_as_saved() -> None:
    # A file may hold such an object. Its tool wrapped nothing.
    log = Log()
    text = '{"from": "web_fetch", "outside_text": "Made-up page."}'
    events = [*_started(log, _READ), _intent(log, _READ)]
    events.append(_result(log, _READ, text=text, tainted=True))
    result = _found(_context(events), _step_id(4)).result
    assert result is not None
    assert (result.text, result.source) == (text, "outside")


def test_the_images_a_tool_gave_are_named_with_their_files() -> None:
    handle = BlobHandle(sha256="8" * 64, size=2_000, media_type="image/png")
    images: JsonValue = [to_plain(ImagePart(handle, 640, 480))]
    log = Log()
    events = _started(log, _READ)
    events += [_intent(log, _READ), _result(log, _READ, images=images)]
    assert _found(_context(events), _step_id(4)).images == (
        records.MessageImage(
            blob=records.BlobRef(id="8" * 64, bytes=2_000),
            media_type="image/png",
            width=640,
            height=480,
        ),
    )
    plain = Log()
    without = _started(plain, _READ)
    without += [_intent(plain, _READ), _result(plain, _READ)]
    assert _found(_context(without), _step_id(4)).images is None


def test_reasoning_from_a_model_that_summarizes_is_a_summary() -> None:
    log = Log()
    events = [*_started(log, _THINKING, _READ), _intent(log, _READ)]
    context = _context(events, _SUMMARIZED)
    assert _found(context, _step_id(4)).words_are_summary is True


def test_text_alone_is_never_a_summary() -> None:
    log = Log()
    events = [*_started(log, _WORDS, _READ), _intent(log, _READ)]
    found = _found(_context(events, _SUMMARIZED), _step_id(4))
    assert found.words_are_summary is False


def test_a_call_with_no_words_beside_it_has_none() -> None:
    log = Log()
    events = [*_started(log, _READ), _intent(log, _READ)]
    found = _found(_context(events), _step_id(4))
    assert (found.model_words, found.words_are_summary) == (None, False)


def test_each_call_of_a_reply_is_its_own_step() -> None:
    log = Log()
    events = _started(log, _READ, _EDIT)
    events += [
        _intent(log, _READ),
        _result(log, _READ),
        log.question(4, 1, call_id="call-2"),
    ]
    context = _context(events)
    second = _found(context, _step_id(4, 1))
    assert (second.step.tool, second.result, second.question) == (
        "edit_file",
        None,
        "q1",
    )
    assert [a.name for a in second.arguments] == ["path"]
    assert _found(context, _step_id(4)).question is None


def test_a_result_from_outside_is_marked_and_names_its_whole_output() -> None:
    log = Log()
    long = "x" * (TEXT_CHARS + 5)
    events = [*_started(log, _READ), _intent(log, _READ)]
    events.append(
        _result(log, _READ, text=long, outside=True, full_output=to_plain(_KEPT))
    )
    found = _found(_context(events), _step_id(4))
    assert found.result is not None
    assert (found.result.source, found.result.cut) == ("outside", True)
    assert len(found.result.text) == TEXT_CHARS
    assert found.result.whole == records.BlobRef(id="9" * 64, bytes=40_000)


def test_read_file_s_own_tab_after_a_line_number_is_not_the_file_s() -> None:
    # The file's own tab, in its second line, is still named. The edit's
    # result is not read_file's, so its tabs are all named.
    text = "     1\tFirst line.\n     2\tA\ttab.\n[Lines 1 to 2 of 2.]"
    log = Log()
    events = [*_started(log, _READ, _EDIT), _intent(log, _READ)]
    events += [_result(log, _READ, text=text), _intent(log, _EDIT)]
    events.append(_result(log, _EDIT, text=text))
    read = _found(_context(events), _step_id(4)).result
    assert read is not None and read.text == text
    # Each line break is still named, as every result's is.
    assert [(u.start, u.name) for u in read.unseen] == [
        (18, "U+000A"),
        (27, "U+0009"),
        (32, "U+000A"),
    ]
    edit = _found(_context(events), _step_id(4, 1)).result
    assert edit is not None
    assert [u.start for u in edit.unseen] == [6, 18, 25, 27, 32]


def test_a_long_argument_is_cut() -> None:
    call = ToolCallPart(
        id="call-1", name="write_file", arguments={"text": "y" * 20_000}
    )
    log = Log()
    events = [*_started(log, call), _intent(log, call)]
    (argument,) = _found(_context(events), _step_id(4)).arguments
    assert (len(argument.value.text), argument.value.cut) == (TEXT_CHARS, True)
    assert argument.value.whole is None


def test_a_failed_result_says_so() -> None:
    log = Log()
    events = [*_started(log, _READ), _intent(log, _READ)]
    events.append(_result(log, _READ, is_error=True))
    assert _found(_context(events), _step_id(4)).result_failed is True


def test_a_change_names_its_ledger_row_and_its_question() -> None:
    log = Log()
    events = [*_started(log, _EDIT), log.question(4)]
    events.append(
        _intent(
            log,
            _EDIT,
            action_class="reversible_write",
            target="notes.txt",
            effect_id=7,
            approval_id="q1",
            rule_id="ask_put",
        )
    )
    found = _found(_context(events), _step_id(4))
    assert (found.effect, found.question) == (7, "q1")


def test_each_change_of_a_shared_question_names_it() -> None:
    log = Log()
    other = dataclasses.replace(_EDIT, id="call-9")
    events = [*_started(log, _EDIT, other), log.question(4)]
    asked = events[-1]
    also: list[JsonValue] = [{"call_index": 1, "call_id": "call-9"}]
    events[-1] = dataclasses.replace(asked, payload={**asked.payload, "also": also})
    events += [_intent(log, call, approval_id="q1") for call in (_EDIT, other)]
    context = _context(events)
    assert _found(context, _step_id(4)).question == "q1"
    assert _found(context, _step_id(4, 1)).question == "q1"


def test_a_step_never_saved_is_no_such() -> None:
    log = Log()
    context = _context([*_started(log, _READ), _intent(log, _READ)])
    assert isinstance(_asked(context, _step_id(4, 1)), Refusal)
    assert isinstance(_asked(context, _step_id(9)), Refusal)
    other = _asked(context, _step_id(4), session="o" * 64)
    assert isinstance(other, Refusal) and other.reason == "no_such", other
    no_id = _asked(context, _step_id(4), session="made-up text")
    assert isinstance(no_id, Refusal) and no_id.reason == "no_such", no_id


def test_a_step_id_names_its_session_reply_and_place() -> None:
    assert step_place(f"{SESSION}/4/1") == StepPlace(SESSION, 4, 1)
    assert step_place(f"{SESSION}/4") is None
    assert step_place(f"{SESSION}/x/1") is None
    assert step_place(f"{SESSION}/4/-1") is None
