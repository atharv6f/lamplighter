"""The move table and "what a reply leads to", one row at a time, as tables."""

import dataclasses
from collections.abc import Mapping
from typing import Any

import pytest

from lamplighter.core.day_tally import NONE_REACHED, CapsReached
from lamplighter.core.harness_texts import (
    CONFIG_CHANGED_NOTICE,
    EMPTY_REPLY_NOTICE,
    GOES_IN_CIRCLES_NOTICE,
    REFUSED_NOTICE,
    SHADOW_BUDGET_NOTICE,
    STOPPED_NOTICE,
    SUMMARY_CALLED_A_TOOL,
    SUMMARY_CUT_OFF,
    SUMMARY_EMPTY,
    compaction_failed_notice,
    context_too_large_notice,
    limit_notice,
    repeated_call_notice,
    reply_cut_notice,
)
from lamplighter.core.limits import MOST_CALLS_OF_A_REPLY, LimitHit
from lamplighter.core.next_move import (
    AnswerCall,
    CallModel,
    CloseRun,
    DropStops,
    DropTakenBack,
    EndRun,
    Escalate,
    FinishRouting,
    Idle,
    Move,
    RunCall,
    RunCheck,
    SettleEffect,
    StartRun,
    TakeMessages,
    next_move,
)
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.shadow_report import SHADOW_BUDGET
from lamplighter.ports import (
    Failure,
    InboxEntry,
    Part,
    TextPart,
    ToolEntry,
    Usage,
)
from tests.ladder_kit import (
    DEFAULT_ROUTE,
    FRONTIER,
    LADDER,
    LOCAL,
    PRIVATE_ROUTE,
    kept_here,
)
from tests.model_samples import REASONING
from tests.run_history import (
    AT,
    SPEC,
    TOOLS,
    History,
    call,
    inbound,
    row,
    stop,
    unparsed,
)

TIMEOUT = Failure(kind="timeout", effect="none", message="Too slow.", source="m")
BROKEN = Failure(kind="transient", effect="none", message="Cut.", source="m")
DENIED = Failure(kind="denied", effect="none", message="Refused key.", source="m")
STOPPED_CALL = Failure(kind="cancelled", effect="none", message="Stopped.", source="m")
TOO_LARGE = Failure(kind="too_large", effect="none", message="Too long.", source="m")


def view(history: History) -> RunView:
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return made


def move(
    history: History,
    rows: tuple[InboxEntry, ...] = (),
    spec: RunSpec = SPEC,
    entries: Mapping[str, ToolEntry] = TOOLS,
    now: str = AT,
    caps: CapsReached = NONE_REACHED,
    keep_here: bool = False,
) -> Move:
    made = view(history)
    return next_move(made, rows, spec, entries, now, caps, frozenset(), keep_here)


def interrupted(answered: Move, call_id: str = "call_a") -> bool:
    return (
        isinstance(answered, AnswerCall)
        and answered.harness == "interrupted"
        and answered.call.call.id == call_id
    )


def read_cut_off(**reply: Any) -> History:
    """A run whose read of `wait` has one intent and no result."""
    history = History().start(config_id=reply.pop("config_id", SPEC.config_id))
    history.request()
    history.reply(call("call_a"), reason="tool_calls", **reply)
    history.intent(call("call_a"), "read")
    return history


def ended(reason: str, detail: str, text: str, limit: LimitHit | None = None) -> EndRun:
    kind = "reply" if reason == "done" else "notice"
    return EndRun(reason, detail, kind, text, limit)  # type: ignore[arg-type]


def opened() -> History:
    """A run that has started and has its message in the log."""
    return History().start()


def first_open(history: History) -> object:
    return view(history).open_calls[0]


# A pending message that is already in the log.


def test_a_message_already_in_the_log_is_routed_to_its_seq() -> None:
    history = opened()
    assert move(history, (row(7, inbound("m1")),)) == FinishRouting(((7, 3),))


def test_routing_comes_before_a_stop_and_before_starting_anything() -> None:
    history = opened()
    history.answered()
    rows = (row(7, stop("s1")), row(8, inbound("m1")), row(9, inbound("m2")))
    assert move(history, rows) == FinishRouting(((8, 3),))


# No open run: idle, drop the stops, or start a run.


def test_with_no_run_and_no_row_there_is_nothing_to_do() -> None:
    assert move(History()) == Idle()
    done = opened()
    done.answered()
    assert move(done) == Idle()


def test_with_no_run_the_stops_at_the_front_are_dropped() -> None:
    rows = (
        row(1, stop("s1")),
        row(2, stop("s2")),
        row(3, inbound("m3")),
        row(4, stop("s4")),
    )
    assert move(History(), rows) == DropStops(rows[:2], new_session=True)
    done = opened()
    done.answered()
    assert move(done, rows) == DropStops(rows[:2], new_session=False)


def taken_back(entry: InboxEntry) -> InboxEntry:
    return dataclasses.replace(entry, taken_back=True)


def test_messages_you_took_back_are_used_up_before_any_other_row() -> None:
    rows = (
        row(1, stop("s1")),
        taken_back(row(2, inbound("m2"))),
        row(3, inbound("m3")),
        taken_back(row(4, inbound("m4"))),
    )
    used = (rows[1], rows[3])
    assert move(History(), rows) == DropTakenBack(used, new_session=True)
    done = opened()
    done.answered()
    assert move(done, rows) == DropTakenBack(used, new_session=False)
    # An open run never takes one into its next request.
    assert move(opened(), rows) == DropTakenBack(used, new_session=False)


def test_with_no_run_the_messages_at_the_front_start_one() -> None:
    rows = (
        row(1, inbound("n1")),
        row(2, inbound("n2")),
        row(3, stop("s3")),
        row(4, inbound("n4")),
    )
    assert move(History(), rows) == StartRun(rows[:2], new_session=True)
    done = opened()
    done.answered()
    assert move(done, rows) == StartRun(rows[:2], new_session=False)


# A run with an ending is closed.


def test_a_saved_ending_closes_the_run_and_uses_up_every_pending_stop() -> None:
    history = opened()
    history.request()
    history.reply(TextPart(text="Hi."))
    history.ready("Hi.")
    rows = (row(1, stop("s1")), row(2, inbound("m2")), row(3, stop("s3")))
    closed = move(history, rows)
    assert isinstance(closed, CloseRun)
    assert closed.ending.text == "Hi."
    assert closed.ending.seq == 6
    assert closed.stops == (rows[0], rows[2])


# A call that was in flight when a process died.


def test_a_call_with_an_intent_and_no_result_is_answered_interrupted() -> None:
    history = opened()
    history.step_with(call("call_a"), call("call_b", seconds=2))
    history.intent(call("call_a"))
    answered = move(history)
    assert isinstance(answered, AnswerCall)
    assert answered.harness == "interrupted"
    assert answered.call.call.id == "call_a"


def test_a_read_with_one_intent_is_run_once_more() -> None:
    history = read_cut_off()
    again = move(history)
    assert isinstance(again, RunCall)
    assert again.call.call.id == "call_a"
    assert [i.action_class for i in again.call.intents] == ["read"]


def test_a_read_with_two_intents_is_answered_interrupted() -> None:
    history = read_cut_off()
    history.intent(call("call_a"), "read")
    assert interrupted(move(history))


def test_an_intent_with_no_class_is_answered_interrupted() -> None:
    history = opened()
    history.step_with(call("call_a"))
    history.intent(call("call_a"))
    assert interrupted(move(history))


def test_a_read_is_not_run_again_with_a_stop_pending() -> None:
    assert interrupted(move(read_cut_off(), (row(2, stop("s2")),)))


def test_a_read_is_not_run_again_under_changed_settings() -> None:
    assert interrupted(move(read_cut_off(config_id="d" * 64)))


def test_a_read_is_not_run_again_once_the_time_is_up() -> None:
    assert interrupted(move(read_cut_off(duration_ms=1_200_000)))


def test_a_read_is_not_run_again_when_the_tool_is_now_a_change() -> None:
    changed = {
        **TOOLS,
        "wait": dataclasses.replace(TOOLS["wait"], action_class="irreversible"),
    }
    assert interrupted(move(read_cut_off(), entries=changed))


def test_a_read_is_not_run_again_when_the_tool_is_gone() -> None:
    gone = {name: entry for name, entry in TOOLS.items() if name != "wait"}
    assert interrupted(move(read_cut_off(), entries=gone))


def change_cut_off(**reply: Any) -> History:
    """A run whose change of `wait`, as it was listed then, has an intent."""
    history = History().start(config_id=reply.pop("config_id", SPEC.config_id))
    history.request()
    history.reply(call("call_a"), reason="tool_calls", **reply)
    history.intent(call("call_a"), "irreversible")
    return history


def settled(answered: Move) -> bool:
    return isinstance(answered, SettleEffect) and answered.call.call.id == "call_a"


def test_a_change_with_its_intent_saved_is_settled() -> None:
    assert settled(move(change_cut_off()))


def test_a_change_is_settled_before_a_stop() -> None:
    assert settled(move(change_cut_off(), (row(2, stop("s2")),)))


def test_a_change_is_settled_before_changed_settings_and_the_time_limit() -> None:
    history = change_cut_off(config_id="d" * 64, duration_ms=1_300_000)
    assert settled(move(history))


def test_a_change_is_settled_when_its_tool_is_no_longer_listed() -> None:
    gone = {name: entry for name, entry in TOOLS.items() if name != "wait"}
    assert settled(move(change_cut_off(), entries=gone))


# No call is open, and the newest reply ended the run.


def test_a_whole_text_reply_ends_the_run_done_with_its_visible_text() -> None:
    history = opened()
    history.request()
    history.reply(
        TextPart(text="One."), REASONING, TextPart(text=" "), TextPart(text="Two.")
    )
    assert move(history) == RunCheck(ended("done", "", "One.\n\nTwo."), False, True)
    history.checked()
    assert move(history) == ended("done", "", "One.\n\nTwo.")


def test_a_reply_given_back_to_the_model_leads_to_the_next_model_call() -> None:
    history = opened()
    history.request()
    history.reply(TextPart(text="I've saved it."))
    history.add("reply_sent_back", {"note": "You haven't."})
    assert move(history) == CallModel()
    history.request()
    history.reply(TextPart(text="It isn't saved."))
    # The next reply is sent whatever it says.
    assert move(history) == RunCheck(ended("done", "", "It isn't saved."), False, False)


def test_a_text_reply_that_stopped_for_no_named_reason_says_it_may_be_cut() -> None:
    history = opened()
    history.request()
    history.reply(TextPart(text="Half"), reason="other")
    history.checked()
    assert move(history) == ended(
        "done", "", "Half\n\n[The reply was cut off before the model finished.]"
    )


@pytest.mark.parametrize("cut", [TextPart(text="Half"), REASONING])
def test_a_reply_cut_at_the_output_limit_asks_again_until_the_third(
    cut: Part,
) -> None:
    history = opened()
    for _ in range(2):
        history.request()
        history.reply(cut, reason="max_output")
        assert move(history) == CallModel()
    history.request()
    history.reply(cut, reason="max_output")
    text = "Half" if isinstance(cut, TextPart) else ""
    assert move(history) == ended("failed", "reply_cut", reply_cut_notice(text))


def test_a_whole_reply_after_cut_ones_ends_done_with_its_own_text() -> None:
    history = opened()
    for _ in range(2):
        history.request()
        history.reply(TextPart(text="Half"), reason="max_output")
    history.request()
    history.reply(TextPart(text="All of it."))
    history.checked()
    assert move(history) == ended("done", "", "All of it.")


def test_a_cut_reply_with_a_call_is_not_counted_as_cut() -> None:
    history = opened()
    for _ in range(3):
        history.step_with(call("call_a"), reason="max_output")
        history.ran(call("call_a"))
    assert move(history) == CallModel()


def test_a_whole_reply_whose_calls_all_have_results_calls_the_model() -> None:
    history = opened()
    history.step_with(call("call_a"))
    history.ran(call("call_a"))
    assert move(history) == CallModel()


def test_a_refused_reply_ends_the_run() -> None:
    history = opened()
    history.request()
    history.reply(TextPart(text="No."), reason="refused")
    assert move(history) == ended("failed", "refused", REFUSED_NOTICE)


def test_a_first_empty_reply_asks_again_and_a_second_ends_the_run() -> None:
    history = opened()
    history.request()
    history.reply(REASONING)
    assert move(history) == CallModel()
    history.request()
    history.reply(TextPart(text="  "))
    assert move(history) == ended("failed", "empty_reply", EMPTY_REPLY_NOTICE)


def test_a_time_out_at_the_time_limit_is_reported_as_the_limit() -> None:
    history = opened()
    history.request()
    history.reply(error=TIMEOUT, duration_ms=1_200_000)
    hit = LimitHit("seconds", 1_200, 1_200)
    assert move(history) == ended(
        "limit", "seconds", limit_notice("seconds", 1_200), hit
    )


def test_a_time_out_before_the_time_limit_is_a_failure() -> None:
    history = opened()
    history.request()
    history.reply(error=TIMEOUT, duration_ms=600_000)
    notice = "Too slow."
    assert move(history) == ended("failed", "model_timeout", notice)


@pytest.mark.parametrize("kind", ["transient", "throttled", "timeout", "unavailable"])
def test_a_call_that_broke_after_a_part_arrived_is_asked_once_more(kind: str) -> None:
    history = opened()
    history.request()
    history.reply(TextPart(text="Hal"), error=dataclasses.replace(BROKEN, kind=kind))  # type: ignore[arg-type]
    assert move(history) == CallModel()


def test_a_call_a_stop_cut_ends_the_run_stopped_after_a_kill_too() -> None:
    # The kill came after the reply was saved and its stop used up.
    history = opened()
    history.request()
    history.reply(TextPart(text="Half a"), error=STOPPED_CALL)
    assert move(history) == EndRun("cancelled", "", "reply", "Half a")


def test_a_second_broken_reply_in_a_row_ends_the_run() -> None:
    history = opened()
    history.request()
    history.reply(TextPart(text="Hal"), error=BROKEN)
    history.request()
    history.reply(TextPart(text="Hal"), error=BROKEN)
    notice = "Cut."
    assert move(history) == ended("failed", "model_transient", notice)


def test_a_failed_call_with_no_part_ends_the_run_at_once() -> None:
    history = opened()
    history.request()
    history.reply(error=BROKEN)
    notice = "Cut."
    assert move(history) == ended("failed", "model_transient", notice)


def test_a_failure_a_retry_cannot_fix_ends_the_run_even_after_a_part() -> None:
    history = opened()
    history.request()
    history.reply(TextPart(text="Hal"), error=DENIED)
    notice = "Refused key."
    assert move(history) == ended("failed", "model_denied", notice)


def test_a_broken_reply_then_an_empty_one_ends_with_empty_reply() -> None:
    history = opened()
    history.request()
    history.reply(TextPart(text="Hal"), error=BROKEN)
    history.request()
    history.reply()
    assert move(history) == ended("failed", "empty_reply", EMPTY_REPLY_NOTICE)


def test_a_refused_key_on_the_last_allowed_step_is_the_failure_not_the_limit() -> None:
    history = opened()
    spec = dataclasses.replace(SPEC, max_steps=1)
    history.request()
    history.reply(error=DENIED)
    notice = "Refused key."
    assert move(history, spec=spec) == ended("failed", "model_denied", notice)


def test_a_lost_model_call_is_asked_again() -> None:
    history = opened()
    history.request()
    assert move(history) == CallModel()


# Changed settings, a pending stop, and the time limit with a call open.


def test_a_run_opened_under_other_settings_ends_config_changed() -> None:
    history = History().start(config_id="d" * 64)
    assert move(history) == ended("failed", "config_changed", CONFIG_CHANGED_NOTICE)


def test_a_pending_stop_ends_the_run_cancelled() -> None:
    history = opened()
    history.step_with(call("call_a"))
    assert move(history, (row(2, stop("s2")),)) == ended(
        "cancelled", "", STOPPED_NOTICE
    )


def test_an_open_call_with_the_time_used_up_ends_the_run_on_the_limit() -> None:
    history = opened()
    history.request()
    history.reply(call("call_a"), reason="tool_calls", duration_ms=1_200_000)
    hit = LimitHit("seconds", 1_200, 1_200)
    assert move(history) == ended(
        "limit", "seconds", limit_notice("seconds", 1_200), hit
    )


# The first open call: a repeat, a cut, bad arguments, no such tool, or run it.


def test_an_open_call_made_after_the_warning_ends_the_run() -> None:
    history = opened()
    for _ in range(3):
        history.step_with(call("call_a"))
        history.ran(call("call_a"), "same")
    history.step_with(call("call_a"))
    notice = repeated_call_notice("wait")
    assert move(history) == ended("failed", "repeated_call", notice)


def test_a_call_that_begins_an_eleventh_round_of_the_same_calls_ends_the_run() -> None:
    history = opened()
    pair = (call("call_a", seconds=1), call("call_b", seconds=2))
    for _ in range(10):
        history.step_with(*pair)
        for made in pair:
            history.ran(made, "same")
    history.step_with(*pair)
    assert move(history) == ended("failed", "repeated_call", GOES_IN_CIRCLES_NOTICE)


def test_the_last_call_of_a_cut_reply_is_answered_cut_off() -> None:
    history = opened()
    history.step_with(call("call_a"), call("call_b"), reason="max_output")
    first = move(history)
    assert isinstance(first, RunCall)
    assert first.call.call.id == "call_a"
    history.ran(call("call_a"))
    second = move(history)
    assert isinstance(second, AnswerCall)
    assert (second.call.call.id, second.harness) == ("call_b", "cut_off")


def test_only_the_first_calls_of_one_reply_are_run() -> None:
    history = opened()
    made = [call(f"call_{n}", seconds=n) for n in range(MOST_CALLS_OF_A_REPLY + 1)]
    history.step_with(*made)
    for each in made[:-1]:
        assert isinstance(move(history), RunCall)
        history.ran(each)
    answered = move(history)
    assert isinstance(answered, AnswerCall)
    assert (answered.call.call, answered.harness) == (made[-1], "over_the_most")
    # The next reply starts its own count.
    history.result(made[-1], "Not run.", harness="over_the_most")
    history.step_with(call("call_next", seconds=99))
    assert isinstance(move(history), RunCall)


def test_a_call_whose_arguments_did_not_parse_is_answered_so() -> None:
    history = opened()
    history.step_with(unparsed())
    answered = move(history)
    assert isinstance(answered, AnswerCall)
    assert answered.harness == "arguments_unparsed"


def test_a_call_to_a_tool_that_does_not_exist_is_answered_so() -> None:
    history = opened()
    history.step_with(call(name="fly"))
    answered = move(history)
    assert isinstance(answered, AnswerCall)
    assert answered.harness == "unknown_tool"


def test_a_call_whose_arguments_do_not_fit_the_schema_is_answered_so() -> None:
    history = opened()
    history.step_with(call(seconds="5"))
    answered = move(history)
    assert isinstance(answered, AnswerCall)
    assert answered.harness == "arguments_invalid"


def test_arguments_that_do_not_fit_a_tool_that_does_not_exist_are_unknown_tool() -> (
    None
):
    history = opened()
    history.step_with(call(name="fly", seconds="5"))
    answered = move(history)
    assert isinstance(answered, AnswerCall)
    assert answered.harness == "unknown_tool"


def test_arguments_that_do_not_fit_with_a_stop_pending_end_the_run() -> None:
    history = opened()
    history.step_with(call(seconds="5"))
    assert move(history, (row(2, stop("s2")),)) == ended(
        "cancelled", "", STOPPED_NOTICE
    )


def test_an_open_call_is_run() -> None:
    history = opened()
    history.step_with(call("call_a"))
    ran = move(history)
    assert isinstance(ran, RunCall)
    assert ran.call.call == call("call_a")


# Nothing open: a limit, the pending messages, or the model.


def test_a_limit_ends_the_run_before_another_model_call() -> None:
    history = opened()
    spec = dataclasses.replace(SPEC, max_steps=1)
    history.step_with(call("call_a"))
    history.ran(call("call_a"))
    hit = LimitHit("steps", 1, 1)
    assert move(history, spec=spec) == ended(
        "limit", "steps", limit_notice("steps", 1), hit
    )


@pytest.mark.parametrize(
    ("usage", "cost", "spec", "hit"),
    [
        (
            Usage(input_uncached=600, cache_read=None, cache_write=0, output=400),
            None,
            dataclasses.replace(SPEC, max_tokens=1_000),
            LimitHit("tokens", 1_000, 1_000),
        ),
        (
            None,
            250_000,
            dataclasses.replace(SPEC, max_micro_dollars=250_000),
            LimitHit("micro_dollars", 250_000, 250_000),
        ),
    ],
    ids=["tokens", "micro_dollars"],
)
def test_the_token_and_money_limits_end_the_run(
    usage: Usage | None, cost: int | None, spec: RunSpec, hit: LimitHit
) -> None:
    history = opened()
    history.request()
    history.reply(call("call_a"), reason="tool_calls", usage=usage, cost=cost)
    history.ran(call("call_a"))
    assert move(history, spec=spec) == ended(
        "limit", hit.limit, limit_notice(hit.limit, hit.allowed), hit
    )


def test_a_waiting_message_joins_the_run_before_the_next_model_call() -> None:
    history = opened()
    history.step_with(call("call_a"))
    history.ran(call("call_a"))
    rows = (row(4, inbound("m4")), row(5, inbound("m5")))
    assert move(history, rows) == TakeMessages(rows)


def test_with_nothing_else_to_do_the_model_is_called() -> None:
    assert move(opened()) == CallModel()


# Pairs of rows whose order matters


def test_an_interrupted_call_is_answered_before_a_stop() -> None:
    history = opened()
    history.step_with(call("call_a"))
    history.intent(call("call_a"))
    answered = move(history, (row(2, stop("s2")),))
    assert isinstance(answered, AnswerCall)
    assert answered.harness == "interrupted"


def test_an_interrupted_call_is_answered_before_changed_settings_and_the_time() -> None:
    history = History().start(config_id="d" * 64)
    history.request()
    history.reply(call("call_a"), reason="tool_calls", duration_ms=1_300_000)
    history.intent(call("call_a"))
    answered = move(history)
    assert isinstance(answered, AnswerCall)
    assert answered.harness == "interrupted"


def test_a_saved_final_reply_wins_over_a_stop_and_changed_settings() -> None:
    history = History().start(config_id="d" * 64)
    history.request()
    history.reply(TextPart(text="Here it is."))
    # The check runs first: the reply is whole, so the stop waits for it.
    stopped = (row(2, stop("s2")),)
    assert move(history, stopped) == RunCheck(
        ended("done", "", "Here it is."), True, False
    )
    history.checked()
    assert move(history, stopped) == ended("done", "", "Here it is.")


def test_a_saved_ending_with_a_stop_pending_closes_with_no_second_ending() -> None:
    history = opened()
    history.request()
    history.ready("Stopped.", "cancelled")
    assert isinstance(move(history, (row(2, stop("s2")),)), CloseRun)


def test_a_limit_ends_the_run_and_a_waiting_message_stays_pending() -> None:
    history = opened()
    spec = dataclasses.replace(SPEC, max_steps=1)
    history.step_with(call("call_a"))
    history.ran(call("call_a"))
    ending = move(history, (row(4, inbound("m4")),), spec)
    assert isinstance(ending, EndRun)
    assert ending.reason == "limit"


def test_at_the_step_limit_the_calls_of_the_last_reply_still_run() -> None:
    history = opened()
    spec = dataclasses.replace(SPEC, max_steps=1)
    history.step_with(call("call_a"), call("call_b", seconds=2))
    history.ran(call("call_a"))
    ran = move(history, spec=spec)
    assert isinstance(ran, RunCall)
    assert ran.call.call.id == "call_b"


def test_changed_settings_win_over_a_stop() -> None:
    history = History().start(config_id="d" * 64)
    assert move(history, (row(2, stop("s2")),)) == ended(
        "failed", "config_changed", CONFIG_CHANGED_NOTICE
    )


def test_when_steps_and_tokens_are_both_reached_steps_is_named() -> None:
    history = opened()
    spec = dataclasses.replace(SPEC, max_steps=1, max_tokens=10)
    history.request()
    usage = Usage(input_uncached=10, cache_read=0, cache_write=0, output=5)
    history.reply(call("call_a"), reason="tool_calls", usage=usage)
    history.ran(call("call_a"))
    ending = move(history, spec=spec)
    assert isinstance(ending, EndRun)
    assert ending.limit == LimitHit("steps", 1, 1)


# A row the intake never lets in


def test_a_command_other_than_stop_is_a_bug() -> None:
    odd = dataclasses.replace(stop("s1"), command="pause")
    with pytest.raises(ValueError, match="not a message, a stop or a press"):
        move(opened(), (row(1, odd),))


def test_used_seconds_on_the_limit_are_rounded_down() -> None:
    history = opened()
    history.request()
    history.reply(call("call_a"), reason="tool_calls", duration_ms=1_200_999)
    hit = LimitHit("seconds", 1_200, 1_200)
    assert move(history) == ended(
        "limit", "seconds", limit_notice("seconds", 1_200), hit
    )


# A run on a ladder of two models moves up on an ending reply, when it may.

REFUSED_ENDING = ended("failed", "refused", REFUSED_NOTICE)


def on_ladder(
    model: str = LOCAL, position: int = 0, kept_here: bool = False
) -> History:
    """A run that chose a model, then got a refusal from it."""
    history = History().start(kept_here=kept_here)
    history.chose(model, position, route_id="private" if kept_here else "default")
    history.request()
    history.reply(TextPart(text="No."), reason="refused")
    return history


def test_an_ending_reply_below_the_top_moves_the_run_up() -> None:
    assert move(on_ladder(), spec=LADDER) == Escalate("refused", REFUSED_ENDING)


@pytest.mark.parametrize(
    ("failure", "signal"),
    [(DENIED, "model_failed"), (TIMEOUT, "model_failed")],
)
def test_a_failed_reply_below_the_top_moves_the_run_up_with_its_signal(
    failure: Failure, signal: str
) -> None:
    history = History().start()
    history.chose(LOCAL, 0)
    history.request()
    history.reply(error=failure)
    made = move(history, spec=LADDER)
    assert isinstance(made, Escalate)
    assert (made.signal, made.end.detail) == (signal, f"model_{failure.kind}")


def test_a_prompt_refused_as_too_large_is_compacted_once_before_the_run_moves_up() -> (
    None
):
    history = History().start()
    history.chose(LOCAL, 0)
    history.request()
    history.reply(error=TOO_LARGE)
    # The first refusal forces a compaction, which the next model call makes.
    assert move(history, spec=LADDER) == CallModel()
    # Once it is made, the step is made again.
    history.summarized(3)
    assert move(history, spec=LADDER) == CallModel()
    # Refused again after that compaction, the run moves up as before.
    history.request()
    history.reply(error=TOO_LARGE)
    made = move(history, spec=LADDER)
    assert isinstance(made, Escalate)
    assert (made.signal, made.end.detail) == ("too_large", "model_too_large")


def test_a_second_empty_reply_below_the_top_moves_the_run_up() -> None:
    history = History().start()
    history.chose(LOCAL, 0)
    history.step_with(reason="end")
    history.step_with(reason="end")
    assert move(history, spec=LADDER) == Escalate(
        "empty_reply", ended("failed", "empty_reply", EMPTY_REPLY_NOTICE)
    )


def test_a_third_cut_reply_below_the_top_moves_the_run_up() -> None:
    history = History().start()
    history.chose(LOCAL, 0)
    for _ in range(3):
        history.step_with(TextPart(text="Half"), reason="max_output")
    assert move(history, spec=LADDER) == Escalate(
        "model_failed", ended("failed", "reply_cut", reply_cut_notice("Half"))
    )


def test_an_ending_reply_at_the_top_ends_the_run() -> None:
    assert move(on_ladder(FRONTIER, 1), spec=LADDER) == REFUSED_ENDING


def test_a_kept_run_has_nothing_above_its_model_on_this_mac() -> None:
    history = on_ladder(kept_here=True)
    assert move(history, spec=kept_here()) == REFUSED_ENDING
    # The same when the run falls to the default route: the veto strikes
    # the model above.
    only_default = dataclasses.replace(kept_here(), routes=(DEFAULT_ROUTE,))
    history = on_ladder(kept_here=True)
    history.events[3] = dataclasses.replace(
        history.events[3], payload={**history.events[3].payload, "route_id": "default"}
    )
    assert move(history, spec=only_default) == REFUSED_ENDING


def test_a_run_started_kept_has_nothing_above_under_a_spec_that_is_not() -> None:
    history = History().start(kept_here=True)
    history.chose(LOCAL, 0, route_id="private")
    history.request()
    history.reply(TextPart(text="No."), reason="refused")
    assert move(history, spec=LADDER) == REFUSED_ENDING


def test_an_ending_reply_ends_the_run_with_a_stop_waiting() -> None:
    history = on_ladder()
    assert move(history, (row(2, stop("s1")),), spec=LADDER) == REFUSED_ENDING


def test_an_ending_reply_ends_the_run_under_other_settings() -> None:
    other = dataclasses.replace(LADDER, config_id="d" * 64)
    assert move(on_ladder(), spec=other) == REFUSED_ENDING


def test_an_ending_reply_ends_the_run_at_a_limit() -> None:
    at_limit = dataclasses.replace(LADDER, max_steps=1)
    assert move(on_ladder(), spec=at_limit) == REFUSED_ENDING


def test_a_run_with_no_choice_ends_on_an_ending_reply_as_before() -> None:
    history = History().start()
    history.request()
    history.reply(TextPart(text="No."), reason="refused")
    assert move(history, spec=LADDER) == REFUSED_ENDING


def test_a_reply_older_than_the_last_choice_leads_to_nothing() -> None:
    history = on_ladder()
    history.chose(FRONTIER, 1, "refused")
    assert move(history, spec=LADDER) == CallModel()
    # The rows after it run as after a whole reply: a stop ends the run.
    assert move(history, (row(2, stop("s1")),), spec=LADDER) == ended(
        "cancelled", "", STOPPED_NOTICE
    )


# The rows after the context step.


def summed_up(**reply: Any) -> History:
    """A run whose one step was followed by a summary call, with its reply."""
    history = opened()
    history.request()
    cut = history.reply(call("call_a"), reason="tool_calls").seq
    history.ran(call("call_a"))
    history.summarized(cut, *reply.pop("parts", ()), **reply)
    return history


@pytest.mark.parametrize(
    ("reply", "why"),
    [
        ({"error": TIMEOUT}, "Too slow."),
        ({"parts": (TextPart("Half a sum"),), "reason": "max_output"}, SUMMARY_CUT_OFF),
        ({"parts": (TextPart("Look."), call("call_x"))}, SUMMARY_CALLED_A_TOOL),
        ({"parts": (REASONING,)}, SUMMARY_EMPTY),
    ],
)
def test_a_failed_summary_ends_the_run_with_why_it_failed(
    reply: dict[str, Any], why: str
) -> None:
    assert move(summed_up(**reply)) == ended(
        "failed", "compaction_failed", compaction_failed_notice(why)
    )


def test_a_failed_summary_below_the_top_moves_the_run_up() -> None:
    history = History().start()
    history.chose(LOCAL, 0)
    history.request()
    cut = history.reply(call("call_a"), reason="tool_calls").seq
    history.ran(call("call_a"))
    history.summarized(cut, error=TIMEOUT)
    assert move(history, spec=LADDER) == Escalate(
        "model_failed",
        ended("failed", "compaction_failed", compaction_failed_notice("Too slow.")),
    )


def test_a_whole_summary_leads_to_the_next_model_call() -> None:
    assert move(summed_up()) == CallModel()


def test_a_failed_summary_with_a_stop_pending_still_ends_as_failed() -> None:
    history = summed_up(error=TIMEOUT)
    assert move(history, (row(9, stop("m9")),)) == ended(
        "failed", "compaction_failed", compaction_failed_notice("Too slow.")
    )


def test_a_summary_call_cut_by_the_run_s_own_time_ends_as_the_limit() -> None:
    history = summed_up(error=TIMEOUT, duration_ms=1_200_000)
    # The step's second and the summary's 1,200.
    hit = LimitHit("seconds", 1_201, 1_200)
    assert move(history) == ended(
        "limit", "seconds", limit_notice("seconds", 1_200), hit
    )


def test_a_later_event_clears_the_failed_summary() -> None:
    history = summed_up(error=TIMEOUT)
    history.said("Try again.", "m2")
    assert move(history) == CallModel()


def test_a_request_too_large_for_the_limit_ends_the_run_with_the_numbers() -> None:
    history = opened()
    history.too_large(70_000, 49_536)
    assert move(history) == ended(
        "failed", "context_too_large", context_too_large_notice(49_536, 70_000)
    )


def test_a_job_whose_accounts_do_not_fit_its_model_says_so_before_it_starts() -> None:
    job = dataclasses.replace(SPEC, for_job=True, preloaded_sets=("notes.read",))
    history = opened()
    history.too_large(18_000, 16_768)
    said = (
        "This job couldn't start. Its accounts and instructions need about 18,000"
        " tokens, and its model can hold 16,768. Turn off an account for this job, or"
        " pick a larger model."
    )
    assert move(history, spec=job) == ended("failed", "context_too_large", said)
    # With no account it is the instructions, and later in the run what it read.
    usual = context_too_large_notice(16_768, 18_000)
    without = dataclasses.replace(job, preloaded_sets=())
    assert move(history, spec=without) == ended("failed", "context_too_large", usual)
    history = opened()
    history.request()
    history.reply(call("call_a"), reason="tool_calls")
    history.ran(call("call_a"), "x")
    history.too_large(18_000, 16_768)
    assert move(history, spec=job) == ended("failed", "context_too_large", usual)


def test_too_large_below_the_top_moves_the_run_to_a_larger_window() -> None:
    history = History().start()
    history.chose(LOCAL, 0)
    history.too_large(70_000, 49_536)
    made = move(history, spec=LADDER)
    assert made == Escalate(
        "too_large",
        ended("failed", "context_too_large", context_too_large_notice(49_536, 70_000)),
    )


def test_a_refusal_with_nothing_to_reduce_ends_as_the_refusal_would_have() -> None:
    history = opened()
    history.request()
    history.reply(error=TOO_LARGE)
    # The estimate fits, so only the server's refusal asked for a reduction.
    history.too_large(900, 49_536)
    assert move(history) == ended("failed", "model_too_large", "Too long.")


def test_a_stop_comes_before_a_forced_compaction() -> None:
    history = opened()
    history.request()
    history.reply(error=TOO_LARGE)
    assert move(history) == CallModel()
    assert move(history, (row(9, stop("m9")),)) == ended(
        "cancelled", "", STOPPED_NOTICE
    )


# The daily caps, read before every model call.

SPENT = CapsReached(micro_dollars=3_000_000, runs=None, half_spent=True)
TOO_MANY = CapsReached(micro_dollars=None, runs=100, half_spent=False)
SPEND_NOTICE = (
    "Today's spend has reached your limit of $3.00, so the run stopped"
    " before its next model call. It resets at 00:00 UTC."
)
RUNS_NOTICE = (
    "Today's runs have reached your limit of 100, so this run did not"
    " start. It resets at 00:00 UTC."
)


def test_the_spend_cap_ends_a_new_run_before_its_first_model_call() -> None:
    assert move(opened(), caps=SPENT) == ended("limit", "daily_cap", SPEND_NOTICE)


def test_the_spend_cap_ends_a_run_part_way_before_its_next_model_call() -> None:
    history = opened()
    history.step_with(call("call_a"))
    history.ran(call("call_a"))
    assert move(history, caps=SPENT) == ended("limit", "daily_cap", SPEND_NOTICE)


def test_a_waiting_message_is_taken_before_the_cap_ends_the_run() -> None:
    history = opened()
    history.step_with(call("call_a"))
    history.ran(call("call_a"))
    rows = (row(4, inbound("m4")),)
    assert move(history, rows, caps=SPENT) == TakeMessages(rows)


def test_the_cap_does_not_hold_back_a_tool_call_of_the_reply() -> None:
    history = opened()
    history.step_with(call("call_a"))
    made = move(history, caps=SPENT)
    assert isinstance(made, RunCall)


def test_the_runs_cap_ends_a_run_that_has_not_called_the_model() -> None:
    assert move(opened(), caps=TOO_MANY) == ended("limit", "daily_cap", RUNS_NOTICE)


def test_the_runs_cap_leaves_a_run_that_has_called_the_model_going() -> None:
    history = opened()
    history.step_with(call("call_a"))
    history.ran(call("call_a"))
    assert move(history, caps=TOO_MANY) == CallModel()


def test_a_day_that_turns_at_your_midnight_names_your_zone() -> None:
    spent = dataclasses.replace(SPENT, zone="Asia/Kolkata")
    too_many = dataclasses.replace(TOO_MANY, zone="Asia/Kolkata")
    yours = "It resets at midnight, Asia/Kolkata time."
    spend = SPEND_NOTICE.replace("It resets at 00:00 UTC.", yours)
    runs = RUNS_NOTICE.replace("It resets at 00:00 UTC.", yours)
    assert move(opened(), caps=spent) == ended("limit", "daily_cap", spend)
    assert move(opened(), caps=too_many) == ended("limit", "daily_cap", runs)


def test_the_spend_cap_does_not_end_a_run_kept_on_this_mac() -> None:
    assert move(History().start(on_this_mac=True), caps=SPENT) == CallModel()


def test_the_spend_cap_does_not_end_a_run_of_a_kept_session() -> None:
    assert move(History().start(kept_here=True), caps=SPENT) == CallModel()


# The other way round from LADDER: the paid model first, then the one here.
PAID_ROUTE = dataclasses.replace(DEFAULT_ROUTE, models=(FRONTIER, LOCAL))
PAID_FIRST = dataclasses.replace(LADDER, routes=(PRIVATE_ROUTE, PAID_ROUTE))
SPENT_ENDING = ended("limit", "daily_cap", SPEND_NOTICE)


def on_model(model: str, position: int) -> History:
    """A run that chose the model, asked it and has a tool's result to send it."""
    history = History().start()
    history.chose(model, position)
    history.step_with(call("call_a"))
    history.ran(call("call_a"))
    return history


def test_the_spend_cap_lets_a_run_that_begins_on_this_mac_start() -> None:
    # It asks no paid model from here on, and says how it ends without one.
    free = CallModel(spent=SPENT_ENDING)
    assert move(opened(), spec=LADDER, caps=SPENT) == free
    assert move(opened(), spec=PAID_FIRST, caps=SPENT) == SPENT_ENDING


def test_the_spend_cap_goes_by_the_model_a_run_is_on() -> None:
    free = CallModel(spent=SPENT_ENDING)
    assert move(on_model(LOCAL, 0), spec=LADDER, caps=SPENT) == free
    # It moved up before the money was used, so its next call would cost some.
    assert move(on_model(FRONTIER, 1), spec=LADDER, caps=SPENT) == SPENT_ENDING


def test_the_spend_cap_does_not_end_a_run_while_you_keep_all_work_on_this_mac() -> None:
    assert move(opened(), spec=PAID_FIRST, caps=SPENT, keep_here=True) == CallModel()


def test_half_the_spend_lets_a_rehearsal_that_begins_on_this_mac_start() -> None:
    assert move(opened(), spec=SHADOW_LADDER, caps=HALF) == CallModel(
        spent=BUDGET_ENDING
    )


def test_the_runs_cap_still_ends_a_new_run_kept_on_this_mac() -> None:
    kept = History().start(on_this_mac=True)
    assert move(kept, caps=TOO_MANY) == ended("limit", "daily_cap", RUNS_NOTICE)


def test_with_both_caps_reached_the_spend_is_named() -> None:
    both = CapsReached(micro_dollars=3_000_000, runs=100, half_spent=True)
    assert move(opened(), caps=both) == ended("limit", "daily_cap", SPEND_NOTICE)


def test_the_spend_cap_keeps_a_run_from_moving_up() -> None:
    assert move(on_ladder(), spec=LADDER, caps=SPENT) == REFUSED_ENDING
    assert move(on_ladder(), spec=LADDER, caps=TOO_MANY) == Escalate(
        "refused", REFUSED_ENDING
    )


# A rehearsal is held to half of the dollars cap, and to nothing else of the day.

SHADOW = dataclasses.replace(SPEC, kind="shadow")
HALF = CapsReached(micro_dollars=None, runs=None, half_spent=True)
BUDGET_ENDING = ended("limit", SHADOW_BUDGET, SHADOW_BUDGET_NOTICE)


def test_half_the_spend_ends_a_rehearsal_before_its_first_model_call() -> None:
    assert move(opened(), spec=SHADOW, caps=HALF) == BUDGET_ENDING


def test_half_the_spend_ends_a_rehearsal_part_way_before_its_next_model_call() -> None:
    history = opened()
    history.step_with(call("call_a"))
    history.ran(call("call_a"))
    assert move(history, spec=SHADOW, caps=HALF) == BUDGET_ENDING


def test_half_the_spend_leaves_a_run_that_is_not_a_rehearsal_going() -> None:
    assert move(opened(), caps=HALF) == CallModel()


def test_a_rehearsal_below_half_the_spend_is_never_stopped_by_the_runs_cap() -> None:
    assert move(opened(), spec=SHADOW, caps=TOO_MANY) == CallModel()


def test_a_rehearsal_with_the_whole_cap_spent_ends_on_its_own_budget() -> None:
    both = CapsReached(micro_dollars=3_000_000, runs=100, half_spent=True)
    assert move(opened(), spec=SHADOW, caps=both) == BUDGET_ENDING


SHADOW_LADDER = dataclasses.replace(LADDER, kind="shadow")


def test_a_rehearsal_half_the_spend_keeps_from_moving_up_ends_on_the_budget() -> None:
    # Not on the model's refusal, which the shadow report would hold against
    # the candidate.
    assert move(on_ladder(), spec=SHADOW_LADDER, caps=HALF) == BUDGET_ENDING
    assert move(on_ladder(), spec=SHADOW_LADDER, caps=SPENT) == BUDGET_ENDING


def test_a_rehearsal_at_the_top_keeps_its_own_ending_whatever_was_spent() -> None:
    top = on_ladder(FRONTIER, 1)
    assert move(top, spec=SHADOW_LADDER, caps=HALF) == REFUSED_ENDING


def test_a_rehearsal_below_half_the_spend_moves_up() -> None:
    assert move(on_ladder(), spec=SHADOW_LADDER) == Escalate("refused", REFUSED_ENDING)


def test_half_the_spend_leaves_a_run_that_is_not_a_rehearsal_moving_up() -> None:
    assert move(on_ladder(), spec=LADDER, caps=HALF) == Escalate(
        "refused", REFUSED_ENDING
    )


# A whole reply may go back to the model only while the run could call it again.


def may_go_back(history: History, **read: Any) -> bool:
    history.request()
    history.reply(TextPart(text="Here it is."))
    checked = move(history, **read)
    assert isinstance(checked, RunCheck)
    return checked.may_send_back


def test_a_whole_reply_may_go_back_while_the_run_can_call_the_model() -> None:
    assert may_go_back(opened())
    # The runs cap holds back only a run that has made no call.
    assert may_go_back(opened(), caps=TOO_MANY)
    assert may_go_back(History().start(kept_here=True), caps=SPENT)
    assert may_go_back(opened(), spec=SHADOW, caps=TOO_MANY)
    # A model on this Mac is called for free once the day's money is spent.
    assert may_go_back(opened(), spec=LADDER, caps=SPENT)
    assert may_go_back(opened(), spec=PAID_FIRST, caps=SPENT, keep_here=True)


def test_a_whole_reply_never_goes_back_where_the_run_would_end_first() -> None:
    assert not may_go_back(opened(), rows=(row(2, stop("s2")),))
    assert not may_go_back(opened(), caps=SPENT)
    assert not may_go_back(opened(), spec=SHADOW, caps=HALF)
    assert not may_go_back(opened(), spec=dataclasses.replace(SPEC, max_steps=1))
    assert not may_go_back(History().start(config_id="d" * 64))
