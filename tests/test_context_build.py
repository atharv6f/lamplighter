"""The request the builder gives, from a session's events and the front."""

import dataclasses
import hashlib
import json
import re
from typing import Any

import pytest

from lamplighter.core import harness_texts
from lamplighter.core.context_build import (
    Built,
    HistoryRules,
    build_request,
    built_under,
    room_of,
    rules_in_force,
    summary_request,
    summary_words,
)
from lamplighter.core.prompt_front import Front
from lamplighter.core.reductions import reductions_in_force
from lamplighter.core.session_front import session_front
from lamplighter.core.token_estimate import (
    Anchor,
    estimate,
    fixed_rate,
    front_bytes,
    messages_bytes,
)
from lamplighter.core.tool_step import SAVED_TEXT
from lamplighter.core.transcript import rebuild_messages
from lamplighter.ports import (
    BlobHandle,
    CacheHint,
    Event,
    Failure,
    HowToAnswer,
    JsonValue,
    Message,
    Part,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    ToolSpec,
    Usage,
    output_id,
    to_plain,
)
from tests.run_history import CONTEXT, PRICES, SPEC, History, call
from tests.summary_log import log_lines

MODEL = SPEC.models[0]
# A limit no session here comes near, so nothing is cut.
LIMIT = 1_000_000
FRONT = Front(
    (ToolSpec("wait", "Wait a while.", {"type": "object"}),),
    ("You are a made-up helper.", "Made-up order."),
)


def three_steps() -> History:
    history = History().start("What time is it?")
    for made in (call("call_a"), call("call_b")):
        history.request()
        history.reply(made, reason="tool_calls")
        history.ran(made)
    return history


def test_with_no_reduction_the_messages_are_the_rebuilt_history() -> None:
    events = three_steps().events
    built = build_request(events, FRONT, CONTEXT, MODEL, LIMIT)
    assert not isinstance(built, Failure), built
    assert built.front == FRONT
    assert built.messages == rebuild_messages(events)


def test_a_stopped_reply_goes_back_as_its_text_alone() -> None:
    history = History().start("What time is it?")
    history.request()
    stopped = Failure(kind="cancelled", effect="none", message="Stopped.", source="m")
    history.reply(
        TextPart(text="It is"), TextPart(text=" "), call("call_a"), error=stopped
    )
    built = build_request(history.events, FRONT, CONTEXT, MODEL, LIMIT)
    assert not isinstance(built, Failure), built
    assert built.messages == rebuild_messages(history.events)
    assert built.messages[-1] == Message("assistant", (TextPart(text="It is"),))


def test_an_undo_s_note_is_in_the_request_as_in_the_rebuilt_history() -> None:
    history = History()
    history.start().answered()
    history.add(
        "effects_undone",
        {
            "planned_seq": 5,
            "plan_hash": "b" * 64,
            "undone": [3, 4],
            "stopped": [],
            "scope": {"run": 1, "and_later": False, "effect_id": None},
            "left": 1,
        },
    )
    history.start("Next.", "m2", run_id="run-2")
    built = build_request(history.events, FRONT, CONTEXT, MODEL, LIMIT)
    assert not isinstance(built, Failure), built
    assert built.messages == rebuild_messages(history.events)
    note, said = built.messages[-1].parts
    assert said == TextPart(text="Next.")
    assert note == TextPart(text=harness_texts.undo_note("run 1", 2, 1))


def test_the_size_is_the_front_and_the_messages_and_with_no_count_is_at_two_bytes() -> (
    None
):
    events = three_steps().events
    built = build_request(events, FRONT, CONTEXT, MODEL, LIMIT)
    assert not isinstance(built, Failure), built
    messages = rebuild_messages(events)
    assert not isinstance(messages, Failure)
    size = front_bytes(FRONT.tools, FRONT.system) + messages_bytes(messages)
    assert built.size_bytes == size
    assert built.estimate == -(-size // 2)


def test_the_estimate_is_anchored_on_the_models_last_counted_request() -> None:
    history = History().start("What time is it?")
    history.step = 1
    asked = history.add(
        "model_request",
        {
            "deadline_ms": 1,
            "model_name": MODEL.name,
            "size_bytes": 1,
            "built_under": built_under(FRONT, CONTEXT, LIMIT),
        },
    )
    made = call("call_a")
    reply = history.reply(made, reason="tool_calls", usage=Usage(900, 0, 100, 5))
    history.events[-1] = dataclasses.replace(reply, cause=asked.event_id)
    history.ran(made)
    built = build_request(history.events, FRONT, CONTEXT, MODEL, LIMIT)
    assert not isinstance(built, Failure), built
    # 1,000 tokens for one byte, and every new byte at the larger rate.
    assert built.estimate == 1_000 + 1_000 * (built.size_bytes - 1)


def test_a_request_made_under_another_front_is_no_anchor_to_grow_from() -> None:
    other = Front(FRONT.tools, ("Made-up help of an older front.",))
    history = History().start("What time is it?")
    history.step = 1
    asked = history.add(
        "model_request",
        {
            "deadline_ms": 1,
            "model_name": MODEL.name,
            "size_bytes": 1,
            "built_under": built_under(other, CONTEXT, LIMIT),
        },
    )
    made = call("call_a")
    reply = history.reply(made, reason="tool_calls", usage=Usage(900, 0, 100, 5))
    history.events[-1] = dataclasses.replace(reply, cause=asked.event_id)
    history.ran(made)
    built = build_request(history.events, FRONT, CONTEXT, MODEL, LIMIT)
    assert not isinstance(built, Failure), built
    # Not extended, so the session's rate a tenth more, or the fixed one.
    rates = Anchor(1, 1_000, extended=False)
    fixed = fixed_rate(CONTEXT.estimate_bytes_per_token)
    assert built.estimate == estimate(built.size_bytes, rates, fixed)
    assert built.estimate != 1_000 + 1_000 * (built.size_bytes - 1)


def test_the_hints_are_as_many_as_the_models_profile_allows() -> None:
    events = three_steps().events
    none = build_request(events, FRONT, CONTEXT, MODEL, LIMIT)
    assert not isinstance(none, Failure) and none.cache_hints == ()
    profile = dataclasses.replace(MODEL.profile, cache_hints=4)
    hinted = build_request(
        events, FRONT, CONTEXT, dataclasses.replace(MODEL, profile=profile), LIMIT
    )
    assert not isinstance(hinted, Failure)
    assert len(hinted.messages) == 5
    assert hinted.cache_hints == (
        CacheHint("system", 1),
        CacheHint("message", 2),
        CacheHint("message", 4),
    )


def test_the_hour_is_asked_for_only_of_a_model_with_a_price_for_it() -> None:
    history = History().start("What time is it?")
    said = history.events[-1]
    payload = {**said.payload, "channel": "mac"}
    history.events[-1] = dataclasses.replace(said, payload=payload)
    profile = dataclasses.replace(MODEL.profile, cache_hints=4)
    priced = dataclasses.replace(PRICES, cache_write_hour=8_000_000)
    kept: list[str] = []
    for prices in (None, PRICES, priced):
        model = dataclasses.replace(MODEL, profile=profile, prices=prices)
        built = build_request(history.events, FRONT, CONTEXT, model, LIMIT)
        assert not isinstance(built, Failure)
        kept.append(built.cache_hints[0].kept_for)
    assert kept == ["five_minutes", "five_minutes", "an_hour"]


def test_the_memory_index_has_its_own_hint_after_the_shared_texts() -> None:
    history = History().start("What time is it?")
    history.add("memory_snapshot", {"text": "One made-up line."})
    front = session_front(FRONT, history.events)
    profile = dataclasses.replace(MODEL.profile, cache_hints=4)
    model = dataclasses.replace(MODEL, profile=profile)
    built = build_request(history.events, front, CONTEXT, model, LIMIT)
    assert not isinstance(built, Failure)
    shared = len(FRONT.system) - 1
    assert built.cache_hints[:2] == (
        CacheHint("system", shared),
        CacheHint("system", shared + 1),
    )


def test_the_request_carries_the_front_the_messages_and_the_steps_settings() -> None:
    built = build_request(three_steps().events, FRONT, CONTEXT, MODEL, LIMIT)
    assert not isinstance(built, Failure)
    request = built.request(1_000, 2_000, 3)
    assert (request.system, request.tools) == (FRONT.system, FRONT.tools)
    assert request.messages == built.messages
    assert request.cache_hints == built.cache_hints
    assert (request.max_output, request.deadline_ms, request.retries) == (
        1_000,
        2_000,
        3,
    )


def test_a_history_the_transcript_refuses_is_refused_the_same_way() -> None:
    history = History().start("What time is it?")
    # A user message whose text is not text does not fit its type.
    history.add("user_message", {"text": 3})
    refused = rebuild_messages(history.events)
    assert isinstance(refused, Failure) and refused.kind == "fatal"
    found = build_request(history.events, FRONT, CONTEXT, MODEL, LIMIT)
    assert found == dataclasses.replace(refused, source="context_build")


def test_a_text_part_alone_is_counted_by_its_utf8() -> None:
    history = History().start("é")
    built = build_request(history.events, Front((), ()), CONTEXT, MODEL, LIMIT)
    assert not isinstance(built, Failure)
    assert built.messages[0].parts == (TextPart("é"),)
    assert (built.size_bytes, built.estimate) == (2, 1)


# The rules of the history, one test each.

LONG = "x" * 600


def blob_id(text: str) -> str:
    data = text.encode("utf-8")
    return output_id(
        BlobHandle(hashlib.sha256(data).hexdigest(), len(data), SAVED_TEXT)
    )


def summary_asked(limit: int) -> tuple[TextPart, TextPart]:
    """The two texts that end a summary request: its length, then the ask."""
    words = summary_words(FRONT, CONTEXT, limit)
    return (
        TextPart(harness_texts.summary_length(words)),
        TextPart(harness_texts.SUMMARY_INSTRUCTION),
    )


def logged(built: Built) -> str:
    """Give the log a summary request shows its history as."""
    (asked,) = built.messages
    log = asked.parts[0]
    assert isinstance(log, TextPart)
    return log.text


def blocks_of(built: Built) -> list[dict[str, Any]]:
    """Give the lines of a summary request's log, read."""
    return log_lines(built.messages)


# The arguments of the made-up `call`, and the two sides a text comes from.
WAIT = {"seconds": 1}
ROLES = ("user", "assistant")


def built_of(history: History, limit: int = LIMIT) -> Built:
    built = build_request(history.events, FRONT, CONTEXT, MODEL, limit)
    assert not isinstance(built, Failure), built
    return built


def results_of(built: Built) -> list[str]:
    return [
        part.text
        for message in built.messages
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]


def texts_of(built: Built) -> list[str]:
    return [
        part.text
        for message in built.messages
        for part in message.parts
        if isinstance(part, TextPart)
    ]


def one_result(history: History, text: str, name: str = "wait", **more: Any) -> Event:
    made = call(f"call_{len(history.events)}", name)
    history.request()
    history.reply(made, reason="tool_calls")
    history.intent(made)
    return history.result(made, text, **more)


def test_a_result_below_the_trim_s_reach_is_shown_as_its_stub() -> None:
    history = History().start("Look.")
    first = one_result(history, LONG)
    one_result(history, LONG + "y")
    history.trimmed(first.seq + 1)
    built = built_of(history)
    assert results_of(built) == [
        harness_texts.stub("wait", 600, blob_id(LONG)),
        LONG + "y",
    ]
    assert [named.text for named in built.named] == [LONG]
    assert built.named[0].handle.media_type == SAVED_TEXT


def test_a_short_result_an_unsettled_one_and_a_skill_stay_whole_below_the_trim() -> (
    None
):
    history = History().start("Look.")
    one_result(history, "x" * 500)
    one_result(history, LONG, harness="interrupted")
    one_result(history, LONG, "load_skill")
    # A changed skill's result holds its new text, which the run works by.
    one_result(history, LONG, "change_skill")
    history.trimmed(len(history.events) + 1)
    built = built_of(history)
    assert results_of(built) == ["x" * 500, LONG, LONG, LONG]
    assert built.named == ()


def test_a_summary_in_force_stands_in_for_the_history_below_its_cut() -> None:
    history = History().start("Look around.")
    one_result(history, "Seen.")
    history.request()
    cut = history.reply(TextPart("Looked.")).seq
    history.summarized(cut, TextPart("Looked around once."))
    built = built_of(history)
    assert built.messages[0] == Message(
        "user",
        (
            TextPart(
                f"{harness_texts.SUMMARY_NOTE}\n<summary>\nLooked around once.\n"
                f"</summary>\n{harness_texts.PINNED_MESSAGES_LINE}\n"
                "<user_message>Look around.</user_message>"
            ),
        ),
    )
    assert built.messages[1] == Message("assistant", (TextPart("Looked."),))
    assert "Seen." not in results_of(built)


def test_after_a_summary_the_model_is_told_again_how_long_answers_are() -> None:
    history = History().start("Look around.")
    said = history.events[-1]
    how: JsonValue = to_plain(HowToAnswer(answers="short"))
    history.events[-1] = dataclasses.replace(said, payload={**said.payload, "how": how})
    history.request()
    cut = history.reply(TextPart("Looked.")).seq
    history.summarized(cut, TextPart("Looked around once."))
    first = built_of(history).messages[0].parts[0]
    assert isinstance(first, TextPart)
    # The pinned message is your own words alone.
    assert first.text.endswith(
        "<user_message>Look around.</user_message>\n\n"
        + harness_texts.answer_style_note("short")
    )


def test_with_nothing_pinned_the_summary_message_has_no_pinned_line() -> None:
    history = History().start("Look around.")
    history.request()
    history.reply(TextPart("Looked."))
    history.end()
    # Below a cut at seq 2 there is only the session's start, so nothing
    # is pinned.
    history.start("Again.", "m2", "run-2")
    history.summarized(2, TextPart("Nothing yet."))
    first = built_of(history).messages[0].parts[0]
    assert isinstance(first, TextPart)
    assert first.text == (
        f"{harness_texts.SUMMARY_NOTE}\n<summary>\nNothing yet.\n</summary>"
    )


def test_a_summary_of_outside_text_is_outside_text_too() -> None:
    history = History().start("Fetch it.")
    made = call("call_a", "web_fetch")
    history.request()
    history.reply(made, reason="tool_calls")
    history.intent(made)
    history.add(
        "tool_result",
        {"call_id": "call_a", "text": "{}", "is_error": False, "tainted": True},
    )
    history.request()
    cut = history.reply(TextPart("Fetched.")).seq
    history.summarized(cut, TextPart('A page said "hi".'))
    first = built_of(history).messages[0].parts[0]
    assert isinstance(first, TextPart)
    wrapped = json.dumps({"from": "summary", "outside_text": 'A page said "hi".'})
    assert f"<summary>\n{wrapped}\n</summary>" in first.text


def test_a_summary_that_stopped_at_its_output_limit_is_not_in_force() -> None:
    history = History().start("Look around.")
    history.request()
    cut = history.reply(TextPart("Looked.")).seq
    history.summarized(cut, TextPart("Cut off."), reason="max_output")
    assert built_of(history).messages == rebuild_messages(history.events)


def test_a_reply_saved_before_the_newest_reduction_loses_only_its_reasoning() -> None:
    history = History().start("Look.")
    made = call("call_a")
    signed_step(history, THOUGHT, TextPart("First."), made)
    history.ran(made)
    history.trimmed(1)
    signed_step(history, THOUGHT, TextPart("Second."))
    replies = [m for m in built_of(history).messages if m.role == "assistant"]
    assert replies == [
        Message("assistant", (TextPart("First."), made)),
        Message("assistant", (THOUGHT, TextPart("Second."))),
    ]


THOUGHT = ReasoningPart("Thinking.", "made-up", {"id": 1})
# What `built_of` shows the history under.
UNDER = built_under(FRONT, CONTEXT, LIMIT)


def signed_step(
    history: History, *parts: Part, under: str | None = UNDER, answers: bool = True
) -> None:
    """A step whose request names its hash, and a reply that answers it."""
    history.step = (history.step or 0) + 1
    payload: dict[str, Any] = {"deadline_ms": 1}
    if under is not None:
        payload["built_under"] = under
    asked = history.add("model_request", payload)
    reason = "tool_calls" if any(isinstance(p, ToolCallPart) for p in parts) else "end"
    reply = history.reply(*parts, reason=reason)
    cause = asked.event_id if answers else None
    history.events[-1] = dataclasses.replace(reply, cause=cause)


def thoughts_of(built: Built) -> list[str]:
    """Give the texts of the replies that go back with their reasoning."""
    return [
        part.text
        for message in built.messages
        if any(isinstance(other, ReasoningPart) for other in message.parts)
        for part in message.parts
        if isinstance(part, TextPart)
    ]


@pytest.mark.parametrize(
    "first_under",
    [
        built_under(Front(FRONT.tools, ("Made-up older help.",)), CONTEXT, LIMIT),
        built_under(FRONT, CONTEXT, LIMIT // 2),
        built_under(FRONT, dataclasses.replace(CONTEXT, result_permille=100), LIMIT),
        None,
    ],
    ids=["another_front", "another_limit", "another_setting", "no_hash"],
)
def test_a_reply_made_under_another_hash_goes_back_without_its_reasoning(
    first_under: str | None,
) -> None:
    history = History().start("Look.")
    made = call("call_a")
    signed_step(history, THOUGHT, TextPart("First."), made, under=first_under)
    history.ran(made)
    signed_step(history, THOUGHT, TextPart("Second."))
    assert thoughts_of(built_of(history)) == ["Second."]


def test_the_same_front_settings_and_limit_keep_every_replys_reasoning() -> None:
    history = History().start("Look.")
    made = call("call_a")
    signed_step(history, THOUGHT, TextPart("First."), made)
    history.ran(made)
    signed_step(history, THOUGHT, TextPart("Second."))
    assert thoughts_of(built_of(history)) == ["First.", "Second."]


def test_a_reply_whose_request_is_not_in_the_log_goes_back_without_reasoning() -> None:
    history = History().start("Look.")
    made = call("call_a")
    signed_step(history, THOUGHT, TextPart("First."), made, answers=False)
    history.ran(made)
    signed_step(history, THOUGHT, TextPart("Second."))
    assert thoughts_of(built_of(history)) == ["Second."]


def test_under_a_summary_a_new_run_keeps_the_last_runs_reasoning() -> None:
    history = History().start("Look.")
    signed_step(history, TextPart("Looked."))
    history.summarized(history.events[-1].seq, TextPart("Looked once."))
    signed_step(history, THOUGHT, TextPart("First run."))
    history.end()
    history.start("Look again.", "m2", "run-2")
    signed_step(history, THOUGHT, TextPart("Second run."))
    # The new run changes nothing of what the first run's reply answered.
    assert thoughts_of(built_of(history)) == ["First run.", "Second run."]


def test_a_reply_of_a_repair_run_goes_back_without_its_reasoning_later() -> None:
    history = History().start("Look.")
    signed_step(history, THOUGHT, TextPart("First run."))
    history.end()
    history.start("Repair it.", "m2", "run-2", trigger="repair")
    signed_step(history, THOUGHT, TextPart("Repaired."))
    history.end()
    history.start("Thanks. And now?", "m3", "run-3")
    signed_step(history, THOUGHT, TextPart("Third run."))
    # The repair's request started at the repair, and this one does not.
    assert thoughts_of(built_of(history)) == ["Third run."]


def test_a_new_run_leaves_the_message_of_a_summary_as_it_was() -> None:
    history = History()
    # The older message fits the share by itself, and not beside the open
    # run's, so at the compaction it is left out.
    history.start("a" * 8_000, "m1", "run-1")
    history.step_with(TextPart("One."), reason="end")
    history.end()
    history.start("b" * 24_000, "m2", "run-2")
    cut = history.step_with(TextPart("Two."), reason="end").seq + 1
    history.summarized(cut, TextPart("Both were answered."))
    before = built_of(history).messages[0]
    history.step_with(TextPart("Three."), reason="end")
    history.end()
    history.start("c" * 100, "m3", "run-3")
    assert built_of(history).messages[0] == before


def test_no_summary_form_sends_reasoning() -> None:
    history = History().start("Look.")
    made = call("call_a")
    signed_step(history, THOUGHT, TextPart("First."), made)
    history.ran(made)
    signed_step(history, THOUGHT, TextPart("Second."))
    cut = history.events[-1].seq + 1
    found = reductions_in_force(history.events)
    plain = HistoryRules(found, found.cut)
    shorter = HistoryRules(
        dataclasses.replace(found, trim_upto=cut), found.cut, stub_over=None
    )
    asked = [
        summary_request(history.events, FRONT, CONTEXT, MODEL, LIMIT, rules, cut)
        for rules in (plain, shorter)
    ]
    for built in asked:
        assert not isinstance(built, Failure)
        assert "First." in logged(built) and "Second." in logged(built)
        assert THOUGHT.text not in logged(built)


def test_a_result_over_its_share_of_the_room_is_cut_with_the_saved_note() -> None:
    history = History().start("Look.")
    text = "y" * 20_000
    one_result(history, text)
    built = built_of(history, 10_000)
    (shown,) = results_of(built)
    room = room_of(FRONT, CONTEXT, 10_000)
    assert len(shown.encode("utf-8")) <= room * 250 // 1_000 * 2
    dropped = re.search(r"\n\n\[The output was 20000 characters long and (\d+)", shown)
    assert dropped is not None
    note = harness_texts.saved_note(20_000, int(dropped.group(1)), blob_id(text))
    assert shown.endswith(f"\n\n{note}")
    assert [named.text for named in built.named] == [text]


def test_the_answer_that_describes_an_account_s_tools_is_always_shown_whole() -> None:
    # Nothing else tells the model of them, and the room was checked before.
    described = "z" * 20_000
    history = History().start("Look.")
    made = call("call_a", "open_notes"), call("call_b")
    history.request()
    history.reply(*made, reason="tool_calls")
    for each, text in zip(made, (described, "y" * 20_000), strict=True):
        history.intent(each)
        history.result(each, text)
    alone = History().start("Look.")
    one_result(alone, "y" * 20_000)
    opened, beside = results_of(built_of(history, 10_000))
    assert opened == described
    # It takes nothing of the share of the results beside it.
    assert [beside] == results_of(built_of(alone, 10_000))
    history.trimmed(len(history.events) + 1)
    trimmed, stub = results_of(built_of(history, 10_000))
    assert trimmed == described
    assert stub == harness_texts.stub("wait", 20_000, blob_id("y" * 20_000))


def test_a_tainted_result_is_cut_inside_its_wrapper() -> None:
    history = History().start("Fetch it.")
    made = call("call_a", "web_fetch")
    history.request()
    history.reply(made, reason="tool_calls")
    history.intent(made)
    text = json.dumps({"outside_text": "z" * 20_000, "note": "From a page."})
    history.add(
        "tool_result",
        {"call_id": "call_a", "text": text, "is_error": False, "tainted": True},
    )
    (shown,) = results_of(built_of(history, 10_000))
    loaded = json.loads(shown)
    assert set(loaded) == {"outside_text", "note"}
    assert 0 < len(loaded["outside_text"]) < 20_000
    assert loaded["note"].startswith("From a page.\n\n[The output was")


def test_a_message_of_yours_is_never_cut_in_the_step_s_request() -> None:
    history = History().start("w" * 20_000)
    assert texts_of(built_of(history, 10_000)) == ["w" * 20_000]


def test_the_places_for_a_cut_are_whole_replies_and_the_first_message_of_a_run() -> (
    None
):
    history = History().start("Look.")
    first_message = history.events[-1].seq
    history.request()
    empty = history.reply()
    made = call("call_a")
    history.request()
    reply = history.reply(made, reason="tool_calls")
    history.ran(made)
    history.said("And this.", "m2")
    history.request()
    last = history.reply(TextPart("Done."))
    assert built_of(history).places == (first_message, reply.seq, last.seq)
    assert empty.seq not in built_of(history).places


def summary_rules(history: History, **more: Any) -> HistoryRules:
    return dataclasses.replace(rules_in_force(history.events), **more)


def test_the_summary_request_is_one_message_under_the_summarizer_text() -> None:
    history = History().start("Look.")
    made = call("call_a")
    history.request()
    history.reply(made, reason="tool_calls")
    history.ran(made)
    history.request()
    cut = history.reply(TextPart("Done.")).seq
    asked = summary_request(
        history.events, FRONT, CONTEXT, MODEL, LIMIT, summary_rules(history), cut
    )
    assert not isinstance(asked, Failure)
    assert asked.front == Front(tools=(), system=(harness_texts.SUMMARIZER_SYSTEM,))
    (only,) = asked.messages
    assert only.role == "user" and only.parts[1:] == summary_asked(LIMIT)
    blocks = blocks_of(asked)
    assert blocks[0] == {"from": "user", "text": "Look."}
    assert blocks[1] == {"from": "assistant", "call": "wait", "arguments": WAIT}
    assert blocks[2].keys() == {"from", "result"} and blocks[2]["from"] == "wait"
    assert len(blocks) == 3
    # Its size is that of what is sent: the summarizer's front and the message.
    sent = front_bytes((), (harness_texts.SUMMARIZER_SYSTEM,))
    assert asked.size_bytes == sent + messages_bytes(asked.messages)


def test_a_summary_request_asks_for_no_cache() -> None:
    history = History().start("Look.")
    history.request()
    cut = history.reply(TextPart("Done.")).seq
    hinted = dataclasses.replace(
        MODEL, profile=dataclasses.replace(MODEL.profile, cache_hints=4)
    )
    rules = summary_rules(history)
    asked = summary_request(history.events, FRONT, CONTEXT, hinted, LIMIT, rules, cut)
    assert not isinstance(asked, Failure) and asked.cache_hints == ()


def test_a_summary_request_logs_a_reply_before_its_cut() -> None:
    history = History().start("Look.")
    history.request()
    history.reply(TextPart("Done."))
    history.end()
    history.start("Again.", "m2", "run-2")
    cut = history.events[-1].seq
    asked = summary_request(
        history.events, FRONT, CONTEXT, MODEL, LIMIT, summary_rules(history), cut
    )
    assert not isinstance(asked, Failure)
    assert {"from": "assistant", "text": "Done."} in blocks_of(asked)
    assert "Again." not in logged(asked)


def test_the_shorter_form_stubs_every_result_and_cuts_your_messages() -> None:
    history = History().start("w" * 20_000)
    one_result(history, "short", harness="interrupted")
    one_result(history, "tiny", "load_skill")
    history.request()
    cut = history.reply(TextPart("Done.")).seq
    rules = summary_rules(history, stub_over=None, cut_yours=True)
    rules = dataclasses.replace(
        rules, reductions=dataclasses.replace(rules.reductions, trim_upto=cut)
    )
    asked = summary_request(history.events, FRONT, CONTEXT, MODEL, 10_000, rules, cut)
    assert not isinstance(asked, Failure)
    blocks = blocks_of(asked)
    results = [block for block in blocks if block["from"] not in ROLES]
    # The wait was interrupted, so its result is an error.
    assert results == [
        {"from": "wait", "error": harness_texts.stub("wait", 5, blob_id("short"))},
        {
            "from": "load_skill",
            "result": harness_texts.stub("load_skill", 4, blob_id("tiny")),
        },
    ]
    # Your message is cut, with the note that names where it was saved.
    assert blocks[0]["from"] == "user" and blocks[0]["text"].startswith("w")
    assert "w" * 20_000 not in logged(asked)
    assert blob_id("w" * 20_000) in logged(asked)


def test_the_shortest_form_leaves_out_the_history_below_its_start() -> None:
    history = History().start("Look.")
    made = call("call_a")
    history.request()
    first = history.reply(made, reason="tool_calls")
    history.ran(made)
    history.request()
    cut = history.reply(TextPart("Done.")).seq
    rules = summary_rules(history, start=first.seq)
    asked = summary_request(history.events, FRONT, CONTEXT, MODEL, LIMIT, rules, cut)
    assert not isinstance(asked, Failure)
    assert blocks_of(asked)[0] == {
        "from": "assistant",
        "call": "wait",
        "arguments": WAIT,
    }
    assert "Look." not in logged(asked)
    rules = summary_rules(history, start=cut)
    asked = summary_request(history.events, FRONT, CONTEXT, MODEL, LIMIT, rules, cut)
    assert not isinstance(asked, Failure)
    assert blocks_of(asked) == []


def test_a_summary_request_reads_the_newest_count_of_either_kind_as_a_rate() -> None:
    history = History().start("What time is it?")
    history.step = 1
    asked = history.add(
        "model_request",
        {"deadline_ms": 1, "model_name": MODEL.name, "size_bytes": 5_000},
    )
    made = call("call_a")
    reply = history.reply(made, reason="tool_calls", usage=Usage(5_000, 0, 0, 5))
    history.events[-1] = dataclasses.replace(reply, cause=asked.event_id)
    history.ran(made)
    # A summary that stopped at its limit is not in force, but its request
    # was counted, at no tokens a byte.
    history.summarized(reply.seq, reason="max_output", usage=Usage(0, 0, 0, 5))
    rules = summary_rules(history)
    built = summary_request(
        history.events, FRONT, CONTEXT, MODEL, LIMIT, rules, reply.seq
    )
    assert not isinstance(built, Failure)
    # Read as extending the step's request, at a token a byte, it would be
    # more than the fixed rate gives.
    assert built.size_bytes < 5_000
    assert built.estimate == -(-built.size_bytes // 2)


def test_with_a_summary_in_force_a_new_run_does_not_grow_from_the_last_run() -> None:
    history = History().start("w" * 3_000)
    cut = history.step_with(TextPart("Looked."), reason="end").seq
    history.summarized(cut, TextPart("Looked."))
    history.step = 2
    asked = history.add(
        "model_request",
        {"deadline_ms": 1, "model_name": MODEL.name, "size_bytes": 1_000},
    )
    reply = history.reply(TextPart("Done."), usage=Usage(1, 0, 0, 5))
    history.events[-1] = dataclasses.replace(reply, cause=asked.event_id)
    history.end()
    # The new run's message joins the open run's part of the pinned part,
    # and may push an older one out of it, so the request may not hold the
    # last one whole.
    history.start("x" * 3_000, "m2", "run-2")
    built = built_of(history)
    assert built.size_bytes > 1_000
    assert built.estimate == -(-built.size_bytes // 2)


def test_a_bad_payload_below_a_summary_s_cut_is_refused_as_fatal() -> None:
    history = History().start("Look.")
    history.add("user_message", {"text": 3})
    history.request()
    cut = history.reply(TextPart("Seen.")).seq
    history.summarized(cut, TextPart("Looked."))
    built = build_request(history.events, FRONT, CONTEXT, MODEL, LIMIT)
    assert isinstance(built, Failure)
    assert built.kind == "fatal"
