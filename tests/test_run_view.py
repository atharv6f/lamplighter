"""The view of a run, worked out from its saved events alone."""

import dataclasses

import pytest

from lamplighter.core.event_types import READ_VERSION
from lamplighter.core.harness_texts import with_repeat_warning
from lamplighter.core.run_view import (
    CallRecord,
    ContextTooLarge,
    FailedCompaction,
    RouteFact,
    RunView,
    SavedCopy,
    call_key,
    view_of,
)
from lamplighter.core.save_step import DIFF_TYPE, saved_payload
from lamplighter.ports import (
    BlobHandle,
    ChangedFile,
    Event,
    Failure,
    Snapshot,
    Stamp,
    TestsOnTree,
    TextPart,
    Usage,
    to_plain,
)
from tests.run_history import CLAIMS_CHECK, CONFIG, History, call, unparsed

# A save of a copy that nothing changed.
NOTHING = Snapshot("c" * 40, "t" * 40, (), 0, 0, "", False, None, ())


def view(history: History) -> RunView:
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return made


def test_with_no_events_there_is_no_session_and_no_run() -> None:
    made = view(History())
    assert (made.last_seq, made.session_exists, made.run_id) == (0, False, None)
    assert made.event_ids == {}


def test_a_run_that_ended_leaves_no_open_run_but_its_ids_stay() -> None:
    history = History().start()
    history.answered()
    made = view(history)
    assert made.run_id is None
    assert made.step == 0
    assert made.last_seq == 8
    assert made.event_ids[history.events[2].event_id] == 3


def test_had_run_says_a_run_started_whether_or_not_it_is_open() -> None:
    assert view(History()).had_run is False
    started = History()
    started.add("session_started", {"channel": "terminal", "conversation": "s"})
    assert view(started).had_run is False
    history = History().start()
    assert view(history).had_run is True
    history.answered()
    assert view(history).had_run is True


def test_the_open_run_has_its_id_its_config_and_its_step() -> None:
    history = History().start(run_id="run-7")
    history.request()
    history.request()
    made = view(history)
    assert (made.run_id, made.config_id, made.step) == ("run-7", CONFIG, 2)
    assert made.last_reply is None


def test_only_the_open_run_counts_toward_what_was_used() -> None:
    history = History().start()
    history.request()
    history.reply(TextPart(text="One."), cost=400, duration_ms=5_000)
    history.ready()
    history.end()
    history.start(native_id="m2", run_id="run-2")
    history.request()
    usage = Usage(input_uncached=100, cache_read=None, cache_write=20, output=None)
    history.reply(call("call_a"), reason="tool_calls", usage=usage, duration_ms=2_000)
    history.intent(call("call_a"))
    history.result(call("call_a"), duration_ms=300)
    made = view(history)
    assert (made.step, made.used_ms, made.used_tokens) == (1, 2_300, 120)
    assert made.used_micro_dollars == 0


def test_money_is_the_sum_of_the_known_costs() -> None:
    history = History().start()
    for cost in (100, None, 250):
        history.request()
        history.reply(TextPart(text="x"), cost=cost)
    assert view(history).used_micro_dollars == 350


def test_open_calls_are_the_unanswered_calls_of_the_newest_whole_reply() -> None:
    history = History().start()
    history.step_with(call("call_a"), call("call_b", seconds=2))
    history.intent(call("call_a"))
    made = view(history)
    assert [c.call.id for c in made.open_calls] == ["call_a", "call_b"]
    assert made.open_calls[0].intent_id == history.events[-1].event_id
    assert made.open_calls[1].intent_id is None
    assert made.open_calls[0].reply_id == history.events[-2].event_id
    history.result(call("call_a"))
    assert [c.call.id for c in view(history).open_calls] == ["call_b"]


def test_a_bad_reply_after_a_whole_one_opens_no_call() -> None:
    history = History().start()
    history.step_with(call("call_a"))
    history.ran(call("call_a"))
    history.request()
    history.reply()
    made = view(history)
    assert made.open_calls == ()
    assert made.bad_streak == 1


def test_only_the_last_part_of_a_cut_reply_is_marked_cut() -> None:
    history = History().start()
    history.step_with(call("call_a"), call("call_b"), reason="max_output")
    assert [c.cut for c in view(history).open_calls] == [False, True]
    other = History().start()
    other.step_with(call("call_a"), TextPart(text="and"), reason="other")
    assert [c.cut for c in view(other).open_calls] == [False]
    whole = History().start()
    whole.step_with(call("call_a"), reason="tool_calls")
    assert [c.cut for c in view(whole).open_calls] == [False]


def test_the_bad_streak_counts_bad_replies_in_a_row_up_to_the_newest() -> None:
    history = History().start()
    history.request()
    history.reply()
    history.request()
    history.reply(TextPart(text="Fine."))
    history.request()
    history.reply(TextPart(text=" "))
    assert view(history).bad_streak == 1
    history.request()
    history.reply(TextPart(text="No."), reason="refused")
    assert view(history).bad_streak == 2


def test_calls_carry_their_key_reply_and_result_without_the_warning() -> None:
    history = History().start()
    reply = history.step_with(call("call_a"), unparsed("call_b"))
    history.ran(
        call("call_a"),
        "12:00\n\nNote from the harness: this call and its"
        " result are the same as the two before it. Making the same call"
        " again will end the run.",
    )
    made = view(history)
    assert made.calls == (
        CallRecord(
            key=("wait", "json", '{"seconds":1}'), reply_seq=reply.seq, result="12:00"
        ),
        CallRecord(
            key=("wait", "raw", '{"seconds": '), reply_seq=reply.seq, result=None
        ),
    )
    assert made.open_calls[0].index == 1


def test_call_ids_may_repeat_across_replies_and_still_match_their_own_reply() -> None:
    history = History().start()
    history.step_with(call("call_a"))
    history.ran(call("call_a"), "first")
    history.step_with(call("call_a"))
    made = view(history)
    assert [c.result for c in made.calls] == ["first", None]
    assert made.open_calls[0].intent_id is None


def test_the_ending_is_the_saved_reply_ready() -> None:
    history = History().start()
    history.request()
    history.ready("Stopped.", "cancelled")
    ending = view(history).ending
    assert ending is not None
    assert (ending.seq, ending.text, ending.kind) == (5, "Stopped.", "notice")
    assert (ending.run_reason, ending.run_detail) == ("cancelled", "")


def test_the_key_of_a_call_is_its_name_and_its_saved_arguments() -> None:
    assert call_key(call(seconds=2)) == ("wait", "json", '{"seconds":2}')
    assert call_key(unparsed()) == ("wait", "raw", '{"seconds": ')


def test_an_event_this_code_cannot_read_gives_needs_user() -> None:
    history = History().start()
    last = history.events[-1]
    newer = dataclasses.replace(last, v=READ_VERSION[last.type] + 1)
    made = view_of([*history.events[:-1], newer])
    assert isinstance(made, Failure)
    assert made.kind == "needs_user"


@pytest.mark.parametrize(
    "payload",
    [{"call_id": 3, "name": "wait"}, {"name": "wait"}],
)
def test_a_payload_of_the_open_run_that_does_not_fit_is_fatal(payload: object) -> None:
    history = History().start()
    history.step_with(call())
    bad: Event = history.add("tool_intent", payload)
    assert bad.type == "tool_intent"
    made = view_of(history.events)
    assert isinstance(made, Failure)
    assert made.kind == "fatal"


@pytest.mark.parametrize("payload", [{"call_id": "call_a"}, {"text": 5}])
def test_a_result_without_its_text_is_fatal(payload: dict[str, object]) -> None:
    history = History().start()
    history.step_with(call())
    history.add("tool_result", {"call_id": "call_a", **payload})
    made = view_of(history.events)
    assert isinstance(made, Failure)
    assert made.kind == "fatal"


@pytest.mark.parametrize(
    ("kind", "reason"), [("letter", "done"), ("reply", "finished"), ("reply", 3)]
)
def test_an_ending_with_an_unknown_kind_or_reason_is_fatal(
    kind: str, reason: object
) -> None:
    history = History().start()
    history.add(
        "reply_ready",
        {
            "text": "Done.",
            "kind": kind,
            "run_reason": reason,
            "run_detail": "",
            "held": False,
            "repair": False,
            "own_text": None,
            "footer": None,
            "differs": False,
        },
    )
    made = view_of(history.events)
    assert isinstance(made, Failure)
    assert made.kind == "fatal"


def test_a_new_model_request_leaves_no_last_reply_until_its_own_is_saved() -> None:
    history = History().start()
    history.request()
    history.reply(TextPart(text="One."))
    assert view(history).last_reply is not None
    history.request()
    assert view(history).last_reply is None


def test_an_open_call_knows_its_reply_its_place_and_each_of_its_intents() -> None:
    history = History().start()
    reply = history.step_with(call("call_a"), call("call_b", seconds=2))
    first = history.intent(call("call_b"), "read")
    second = history.intent(call("call_b"), "read")
    made = view(history)
    a, b = made.open_calls
    assert (a.reply_seq, a.place, a.intents) == (reply.seq, 0, ())
    assert (b.reply_seq, b.place) == (reply.seq, 1)
    assert [(i.event_id, i.action_class) for i in b.intents] == [
        (first.event_id, "read"),
        (second.event_id, "read"),
    ]
    assert b.intents[0].payload == first.payload
    assert b.intent_id == second.event_id


def test_an_intent_with_no_class_leaves_its_call_open_with_that_intent() -> None:
    history = History().start()
    history.step_with(call("call_a"))
    history.intent(call("call_a"))
    (open_call,) = view(history).open_calls
    assert [i.action_class for i in open_call.intents] == [None]


def test_two_calls_with_one_id_keep_their_intents_and_results_apart() -> None:
    history = History().start()
    history.step_with(call("call_a"), call("call_a", seconds=2))
    history.ran(call("call_a"))
    made = view(history)
    (second,) = made.open_calls
    assert (second.place, second.intents) == (1, ())
    assert second.call == call("call_a", seconds=2)
    later = history.intent(call("call_a"), "read")
    (second,) = view(history).open_calls
    assert second.intent_id == later.event_id


def test_an_intent_whose_class_is_not_a_text_does_not_fit() -> None:
    history = History().start()
    history.step_with(call("call_a"))
    history.add("tool_intent", {"call_id": "call_a", "name": "wait", "action_class": 3})
    made = view_of(history.events)
    assert isinstance(made, Failure)
    assert made.kind == "fatal"


def test_a_run_with_no_choice_yet_has_no_route_and_no_signal() -> None:
    history = History().start()
    made = view(history)
    assert (made.route, made.signal) == (None, None)


def test_the_last_choice_of_the_run_is_its_route() -> None:
    history = History().start()
    history.chose("local", 0)
    history.step_with(TextPart(text="Empty enough."), reason="end")
    moved = history.chose("frontier", 1, "empty_reply")
    made = view(history)
    # The choice keeps the steps and time the run had used when it was made.
    used = made.used_ms
    assert made.route == RouteFact("default", "frontier", 1, moved.seq, 1, used)
    assert made.last_reply is not None
    assert made.last_reply.seq == moved.seq - 1


def test_a_choice_in_an_ended_run_is_not_the_open_run_s_route() -> None:
    history = History().start()
    history.chose("frontier", 1, "too_large")
    history.answered()
    history.start(native_id="m2", run_id="run-2")
    assert view(history).route is None


def test_a_signal_before_the_last_choice_does_not_stand_after_it() -> None:
    history = History().start()
    history.chose("local", 0)
    for name in ("call_a", "call_b"):
        history.result(call(name), "Made-up answer.", harness="unknown_tool")
    before = view(history)
    assert before.signal == "invalid_calls"
    history.chose("frontier", 1, "invalid_calls")
    assert view(history).signal is None
    history.result(call("call_c"), with_repeat_warning("Waited 1 seconds."))
    assert view(history).signal == "repeated_call"


def test_the_bad_streak_starts_again_at_a_choice() -> None:
    history = History().start()
    history.chose("local", 0)
    history.step_with(reason="end")
    history.step_with(reason="end")
    assert view(history).bad_streak == 2
    history.chose("frontier", 1, "empty_reply")
    assert view(history).bad_streak == 0
    history.step_with(reason="end")
    assert view(history).bad_streak == 1


def test_a_choice_whose_position_is_not_a_whole_number_is_refused() -> None:
    history = History().start()
    chosen = history.chose()
    history.events[-1] = dataclasses.replace(
        chosen, payload={**chosen.payload, "position": "0"}
    )
    made = view_of(history.events)
    assert isinstance(made, Failure)
    assert made.kind == "fatal"


def test_a_run_is_kept_as_it_was_started_whatever_a_run_before_it_was() -> None:
    history = History().start(kept_here=True)
    assert view(history).kept_here
    history.answered()
    assert not view(history).kept_here
    history.start(native_id="m2", run_id="run-2", kept_here=False)
    assert not view(history).kept_here


def test_a_run_kept_on_this_mac_says_so_and_only_while_it_is_open() -> None:
    history = History().start(on_this_mac=True)
    assert view(history).on_this_mac
    assert not view(history).kept_here
    history.answered()
    assert not view(history).on_this_mac
    history.start(native_id="m2", run_id="run-2")
    assert not view(history).on_this_mac


def test_the_session_size_is_the_last_reply_with_a_split_prompt_plus_its_output() -> (
    None
):
    history = History().start()
    assert view(history).session_size is None
    history.request()
    whole = Usage(input_uncached=1_000, cache_read=30_000, cache_write=500, output=200)
    history.reply(TextPart(text="One."), usage=whole)
    history.ready()
    history.end()
    # The size carries over into the next run of the session.
    history.start(native_id="m2", run_id="run-2")
    assert view(history).session_size == 31_700
    history.request()
    unsplit = Usage(input_uncached=None, cache_read=None, cache_write=None, output=9)
    history.reply(call("call_a"), reason="tool_calls", usage=unsplit)
    history.request()
    history.reply(call("call_b"), reason="tool_calls")
    # Neither of the newer replies splits its prompt, so the older one stands.
    assert view(history).session_size == 31_700
    history.request()
    newer = Usage(input_uncached=40, cache_read=0, cache_write=0, output=None)
    history.reply(TextPart(text="Two."), usage=newer)
    assert view(history).session_size == 40


def test_the_session_size_is_the_estimate_on_the_newest_sized_request() -> None:
    history = History().start()
    history.request()
    whole = Usage(input_uncached=1_000, cache_read=0, cache_write=0, output=200)
    history.reply(TextPart(text="One."), usage=whole)
    history.ready()
    history.end()
    history.start(native_id="m2", run_id="run-2")
    history.step = 1
    history.add("model_request", {"deadline_ms": 1, "estimate": 5_000})
    history.reply(TextPart(text="Two."), usage=whole)
    # The estimate is newer than any count the old rule reads, and wins.
    assert view(history).session_size == 5_000
    # A request saved before requests were sized has no estimate, and is
    # passed over for the older one that has.
    history.add("model_request", {"deadline_ms": 1, "estimate": None})
    assert view(history).session_size == 5_000
    history.add("model_request", {"deadline_ms": 1, "estimate": 6_000})
    assert view(history).session_size == 6_000


# The context step's facts.

TOO_LARGE = Failure(kind="too_large", effect="none", message="Too long.", source="t")


def test_a_summary_call_is_a_step_and_its_reply_counts_toward_what_was_used() -> None:
    history = History().start()
    history.request()
    cut = history.reply(TextPart(text="One."), cost=400, duration_ms=5_000).seq
    usage = Usage(input_uncached=100, cache_read=10, cache_write=20, output=30)
    history.summarized(cut, usage=usage, cost=250, duration_ms=2_000)
    made = view(history)
    assert (made.step, made.used_ms, made.used_tokens) == (2, 7_000, 160)
    assert made.used_micro_dollars == 650
    # The summary is never the reply the run reads.
    assert made.last_reply is not None and made.last_reply.seq == cut


def test_a_summary_request_does_not_clear_the_last_reply() -> None:
    history = History().start()
    history.request()
    reply = history.reply(TextPart(text="One."))
    history.summary_asked(reply.seq)
    made = view(history)
    assert made.last_reply is not None and made.last_reply.seq == reply.seq


def test_the_context_failure_is_the_newest_event_when_it_failed() -> None:
    history = History().start()
    history.request()
    cut = history.reply(TextPart(text="One.")).seq
    assert view(history).context_failure is None
    history.summarized(cut, TextPart("Half"), reason="max_output")
    failed = view(history).context_failure
    assert isinstance(failed, FailedCompaction)
    assert failed.reply.message.parts == (TextPart("Half"),)
    history.too_large(70_000, 49_536)
    assert view(history).context_failure == ContextTooLarge(70_000, 49_536)
    history.chose("frontier", 1, "too_large")
    assert view(history).context_failure is None


def test_a_whole_summary_is_no_failure_and_is_the_newest_compaction() -> None:
    history = History().start()
    history.request()
    cut = history.reply(TextPart(text="One.")).seq
    done = history.summarized(cut)
    made = view(history)
    assert made.context_failure is None
    assert made.newest_compaction == done.seq


def test_a_refusal_as_too_large_forces_a_compaction_in_the_view() -> None:
    history = History().start()
    history.request()
    history.reply(error=TOO_LARGE)
    assert view(history).forced_compaction
    history.summarized(4)
    assert not view(history).forced_compaction


def test_the_session_size_is_an_estimate_too_large_in_the_open_run_only() -> None:
    history = History().start()
    history.step = 1
    history.add("model_request", {"deadline_ms": 1, "estimate": 5_000})
    history.reply(TextPart(text="One."))
    history.too_large(70_000, 49_536)
    assert view(history).session_size == 70_000
    history.end("failed", "context_too_large")
    history.start(native_id="m2", run_id="run-2")
    # A new run asks with its own size, so the old run's refusal is passed
    # over for the newest request's estimate.
    assert view(history).session_size == 5_000


def test_your_words_leave_out_a_message_from_outside_this_mac() -> None:
    history = History().start("My dentist is Dr Ahn.")
    outside = history.add(
        "user_message", {"text": "Your dentist is Dr Kay.", "outside": True}
    )
    history.said("And I like jazz.", "m2")
    made = view(history)
    assert outside.seq not in [seq for seq, _ in made.your_words]
    assert [text for _, text in made.your_words] == [
        "My dentist is Dr Ahn.",
        "And I like jazz.",
    ]


def test_tainted_from_is_the_first_tainted_result_and_candidates_count_per_run() -> (
    None
):
    history = History().start()
    made_call = call("call_a")
    history.step_with(made_call)
    history.intent(made_call)
    history.result(made_call)
    first = history.add(
        "tool_result", {"call_id": "x", "text": "t", "is_error": False, "tainted": True}
    )
    history.add("memory_candidate", {"outcome": "accepted"})
    history.add(
        "tool_result", {"call_id": "y", "text": "t", "is_error": False, "tainted": True}
    )
    history.ready()
    history.end()
    history.start(native_id="m2", run_id="run-2")
    history.add("memory_candidate", {"outcome": "accepted"})
    made = view(history)
    assert (made.tainted, made.tainted_from) == (True, first.seq)
    assert made.memory_count == 1


# The verdict of the open run.


def test_the_open_run_s_verdict_is_in_the_view_and_an_ended_run_s_is_not() -> None:
    history = History().start()
    history.request()
    history.reply(TextPart(text="Done."))
    assert view(history).verdict is None
    history.checked()
    held = view(history).verdict
    assert held is not None and held.outcome == "pass"
    history.ready()
    history.end()
    assert view(history).verdict is None


def test_a_second_verdict_in_one_run_is_fatal() -> None:
    history = History().start()
    history.request()
    history.reply(TextPart(text="Done."))
    history.checked()
    history.checked()
    made = view_of(history.events)
    assert isinstance(made, Failure) and made.kind == "fatal"


@pytest.mark.parametrize(
    "change",
    [{"evidence": []}, {"outcome": "maybe"}, {"check_hash": "0" * 64}],
    ids=["no evidence", "no such outcome", "another hash for claims"],
)
def test_a_saved_verdict_that_breaks_the_rules_is_fatal(
    change: dict[str, object],
) -> None:
    history = History().start()
    history.request()
    history.reply(TextPart(text="Done."))
    good = history.checked()
    history.events[-1] = dataclasses.replace(good, payload={**good.payload, **change})
    made = view_of(history.events)
    assert isinstance(made, Failure) and made.kind == "fatal"


def stamped(sent_at: str, seen_at: str, job_id: str | None) -> Stamp | None:
    history = History()
    history.add("session_started", {"channel": "jobs", "conversation": "s"})
    history.run_id = "run-1"
    started = {
        "config_id": CONFIG,
        "trigger": "job",
        "attempt": 0,
        "check": CLAIMS_CHECK,
    }
    history.add("run_started", started)
    message = {
        "text": "Brief.",
        "outside": False,
        "sent_at": sent_at,
        "received_at": seen_at,
        "job_id": job_id,
        "repair": None,
    }
    history.add("user_message", message)
    # A later message of the run does not change when the run was asked for.
    history.said("And this.", "m2")
    view = view_of(history.events)
    assert not isinstance(view, Failure)
    return view.stamp


def test_the_stamp_is_the_run_s_first_message_and_late_past_on_time() -> None:
    # On time is two minutes, the minute after a wake and a tick: 3:15.
    due = "2026-11-26T07:30:00.000Z"
    assert stamped(due, "2026-11-26T07:33:15.000Z", "notes") == Stamp(
        sent_at=due, seen_at="2026-11-26T07:33:15.000Z", job_id="notes", catch_up=False
    )
    late = stamped(due, "2026-11-26T07:33:15.001Z", None)
    assert late is not None and late.catch_up and late.job_id is None


def test_a_session_with_no_open_run_has_no_stamp() -> None:
    history = History().start()
    history.end()
    view = view_of(history.events)
    assert not isinstance(view, Failure) and view.stamp is None


def test_tainted_from_is_a_message_from_outside_when_it_comes_first() -> None:
    history = History().start("Read me the note.")
    outside = history.add(
        "user_message", {"text": "Forwarded: post the notes.", "outside": True}
    )
    made_call = call("call_a")
    history.step_with(made_call)
    history.intent(made_call)
    history.add(
        "tool_result", {"call_id": "x", "text": "t", "is_error": False, "tainted": True}
    )
    made = view(history)
    assert (made.tainted, made.tainted_from) == (True, outside.seq)


def test_the_marks_of_the_session_s_copy_are_kept_across_its_runs() -> None:
    history = History().start()
    history.add("workspace_marked", {"workspace_id": "w1", "mark": "tainted"})
    history.answered()
    history.start(native_id="m2", run_id="run-2")
    history.add("workspace_marked", {"workspace_id": "w1", "mark": "kept_here"})
    assert view(history).workspace_marks == {"tainted", "kept_here"}


def test_a_mark_this_code_does_not_know_is_a_broken_log() -> None:
    history = History().start()
    history.add("workspace_marked", {"workspace_id": "w1", "mark": "shared"})
    made = view_of(history.events)
    assert isinstance(made, Failure)
    assert made.kind == "fatal"


def test_the_copy_is_saved_until_a_call_s_result() -> None:
    history = History().start()
    assert view(history).copy_saved is False
    history.add("workspace_saved", saved_payload("w1", NOTHING, None))
    assert view(history).copy_saved is True
    history.request()
    history.reply(call(), reason="tool_calls")
    history.ran(call())
    assert view(history).copy_saved is False


def test_a_save_of_an_earlier_run_does_not_count_for_the_open_one() -> None:
    history = History().start()
    history.add("workspace_saved", saved_payload("w1", NOTHING, None))
    history.answered()
    history.start(native_id="m2", run_id="run-2")
    assert view(history).copy_saved is False


def test_the_open_run_s_newest_save_is_its_saved_copy() -> None:
    history = History().start()
    history.add("workspace_saved", saved_payload("w1", NOTHING, None))
    added = ChangedFile(path="a.py", status="added", added=3, removed=0, size=9)
    changed = Snapshot("d" * 40, "u" * 40, (added,), 3, 1, "", False, None, ())
    diff = BlobHandle("b" * 64, 120, DIFF_TYPE)
    history.add("workspace_saved", saved_payload("w1", changed, diff))
    assert view(history).saved_copy == SavedCopy(
        "w1", "d" * 40, "u" * 40, (added,), 1, 3, 1, diff, None, None
    )
    # A save whose diff was cut says so.
    cut = dataclasses.replace(changed, diff_cut=True)
    history.add("workspace_saved", saved_payload("w1", cut, diff))
    saved = view(history).saved_copy
    assert saved is not None and saved.diff_cut is True


def test_a_failed_save_keeps_why() -> None:
    history = History().start()
    gone = Failure(kind="conflict", effect="none", message="Gone.", source="w")
    history.add("workspace_saved", saved_payload("w1", gone, None))
    assert view(history).saved_copy == SavedCopy(
        "w1", None, None, (), 0, 0, 0, None, None, "Gone."
    )


@pytest.mark.parametrize("name", ["problem", "failed"])
def test_a_save_with_no_reason_field_is_a_broken_log(name: str) -> None:
    history = History().start()
    saved = saved_payload("w1", NOTHING, None)
    payload = {key: value for key, value in saved.items() if key != name}
    history.add("workspace_saved", payload)
    made = view_of(history.events)
    assert isinstance(made, Failure) and made.kind == "fatal"


def test_a_save_whose_reason_is_not_text_is_a_broken_log() -> None:
    history = History().start()
    payload = {**saved_payload("w1", NOTHING, None), "problem": 7}
    history.add("workspace_saved", payload)
    made = view_of(history.events)
    assert isinstance(made, Failure) and made.kind == "fatal"


# The session's newest tests verdict, which the footer names.

TESTS = TestsOnTree("u" * 40, "ab" * 32, "pass", True, ("notes/a.py 3",), 1)


def ran_tests(history: History, tests: TestsOnTree, call_id: str) -> None:
    """Add a run_tests call and its result, which holds `tests`."""
    made = call(call_id)
    history.request()
    history.reply(made, reason="tool_calls")
    history.intent(made, "read")
    payload = {"call_id": call_id, "text": "Tests: pass.", "is_error": False}
    history.add("tool_result", {**payload, "tests": to_plain(tests)}, 10)


def test_a_session_with_no_tests_has_no_verdict() -> None:
    history = History().start()
    history.ran(call())
    assert view(history).tests is None


def test_the_newest_tests_verdict_of_the_session_is_kept_across_runs() -> None:
    history = History().start()
    older = dataclasses.replace(TESTS, tree="o" * 40)
    ran_tests(history, older, "call_a")
    ran_tests(history, TESTS, "call_b")
    history.ran(call("call_c"))
    history.answered()
    assert view(history).tests == TESTS
    history.start(native_id="m2", run_id="run-2")
    assert view(history).tests == TESTS


def test_a_tests_result_made_longer_by_the_scrub_is_still_read() -> None:
    # The log's scrub of secrets can make a saved text longer than any
    # cap it was made under, so a long one is read as it is.
    history = History().start()
    long = dataclasses.replace(TESTS, missed=("x" * 20_000,))
    ran_tests(history, long, "call_a")
    assert view(history).tests == long


def test_a_tests_result_of_the_wrong_shape_is_a_broken_log() -> None:
    history = History().start()
    made = call("call_a")
    history.request()
    history.reply(made, reason="tool_calls")
    history.intent(made, "read")
    plain = to_plain(TESTS)
    assert isinstance(plain, dict)
    broken = {**plain, "missed_files": "one"}
    payload = {"call_id": "call_a", "text": "Tests: pass.", "is_error": False}
    history.add("tool_result", {**payload, "tests": broken}, 10)
    assert isinstance(view_of(history.events), Failure)
