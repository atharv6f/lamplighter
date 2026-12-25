"""The plan of the context step: each row, with a session built by hand for each."""

import dataclasses
from typing import Any

from lamplighter.core import harness_texts
from lamplighter.core.context_build import (
    built_under,
    room_of,
    summary_share,
    summary_words,
)
from lamplighter.core.context_plan import (
    Compact,
    Count,
    Plan,
    PlanInput,
    Send,
    TooLarge,
    Trim,
    plan_context,
    plan_counted,
)
from lamplighter.core.prompt_front import Front
from lamplighter.ports import (
    Failure,
    ReasoningPart,
    TextPart,
    ToolResultPart,
    ToolSpec,
)
from tests.planned import planned
from tests.run_history import CONTEXT, SPEC, History, call
from tests.summary_log import log_lines, texts_from

FRONT = Front(
    (ToolSpec("wait", "Wait a while.", {"type": "object"}),),
    ("You are a made-up helper.",),
)
MODEL = SPEC.models[0]
LIMIT = 4_000
TOO_LARGE = Failure(kind="too_large", effect="none", message="Too long.", source="t")


def given(limit: int = LIMIT, window: int = 200_000) -> PlanInput:
    profile = dataclasses.replace(MODEL.profile, window=window)
    model = dataclasses.replace(MODEL, profile=profile)
    return PlanInput(FRONT, CONTEXT, model, limit, 1_000)


def step(history: History, result: str, said: str = "Looking.") -> int:
    """Add a step whose reply says `said` and calls a tool, and give the reply's seq."""
    made = call(f"call_{len(history.events)}")
    history.request()
    reply = history.reply(TextPart(said), made, reason="tool_calls")
    history.ran(made, result)
    return reply.seq


def answered(history: History, text: str = "Done.") -> int:
    history.request()
    return history.reply(TextPart(text)).seq


def log_of(plan: object) -> list[dict[str, Any]]:
    """Give the lines of the log a compaction's request shows the history as."""
    assert isinstance(plan, Compact), plan
    return log_lines(plan.request.messages)


def results(plan: object) -> list[str]:
    assert isinstance(plan, Send | Trim), plan
    return [
        part.text
        for message in plan.built.messages
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]


def test_a_request_that_seems_too_large_is_counted_before_anything_is_taken() -> None:
    history = History().start("Look.")
    for n in range(12):
        step(history, f"{n:04d}" * 250)
    asked = plan_context(history.events, given())
    assert isinstance(asked, Count) and asked.built.estimate > LIMIT
    sent = plan_counted(history.events, given(), asked, LIMIT)
    assert isinstance(sent, Send)
    # The request is the one counted, and the log gets the model's count.
    assert sent.built.messages == asked.built.messages
    assert sent.built.estimate == LIMIT
    assert isinstance(plan_counted(history.events, given(), asked, LIMIT + 1), Trim)


def counted_as(permille: int, window: int = 200_000) -> Plan | Failure:
    """Plan a long run whose request the model counts as a share of its estimate.

    The estimate takes the front alone for the whole limit, as it can take
    the tools of a job's accounts.
    """
    wide = Front(FRONT.tools, ("x" * 2 * LIMIT,))
    wide_given = dataclasses.replace(given(window=window), front=wide)
    history = History().start("Look.")
    for n in range(30):
        step(history, f"{n:04d}" * 250)
    asked = plan_context(history.events, wide_given)
    assert isinstance(asked, Count)
    tokens = asked.built.estimate * permille // 1_000
    return plan_counted(history.events, wide_given, asked, tokens)


def test_what_makes_room_is_judged_by_the_model_s_count_too() -> None:
    assert isinstance(counted_as(1_000), TooLarge)
    assert isinstance(counted_as(500), Compact)
    assert isinstance(counted_as(400), Trim)


def test_a_summary_reads_the_results_whole_where_they_fit_by_the_count() -> None:
    # By the estimate only the form with every result stubbed would fit.
    roomy, narrow = counted_as(450), counted_as(450, window=8_000)
    assert isinstance(roomy, Compact) and isinstance(narrow, Compact)
    assert narrow.request.messages == roomy.request.messages


def test_a_request_the_model_refused_is_not_counted() -> None:
    history = History().start("Look.")
    for n in range(12):
        step(history, f"{n:04d}" * 250)
    history.request()
    history.reply(error=TOO_LARGE)
    assert isinstance(plan_context(history.events, given()), Compact)


def test_a_request_within_the_limit_is_sent() -> None:
    history = History().start("Look.")
    step(history, "Seen.")
    plan = planned(history.events, given())
    assert isinstance(plan, Send)
    assert plan.built.estimate <= LIMIT


def test_a_request_over_the_limit_is_trimmed_up_to_the_recent_part() -> None:
    history = History().start("Look.")
    places = [step(history, f"{n}" * 1_800) for n in range(6)]
    plan = planned(history.events, given())
    # Each step is over the recent part's share, so the cut is the newest place.
    assert isinstance(plan, Trim) and plan.upto == places[-1]
    shown = results(plan)
    assert shown[-1] == "5" * 1_800
    assert all(text.startswith("[This result of wait") for text in shown[:-1])
    room = room_of(FRONT, CONTEXT, LIMIT)
    assert plan.built.estimate <= LIMIT - room // 2


def test_the_recent_part_keeps_every_step_that_fits_its_share() -> None:
    history = History().start("Look.")
    for n in range(4):
        step(history, f"{n}" * 1_800)
    # Three small steps fit the share, about 990 tokens, together.
    small = [step(history, "s" * 501) for _ in range(3)]
    plan = planned(history.events, given())
    assert isinstance(plan, Trim) and plan.upto == small[0]
    assert results(plan)[-3:] == ["s" * 501] * 3


def test_after_a_reduction_and_nothing_new_the_request_is_too_large() -> None:
    history = History().start("Look.")
    for n in range(6):
        step(history, f"{n}" * 1_800)
    # A trim that stubbed nothing still counts: no second reduction follows
    # until a reply or a message of yours comes.
    history.trimmed(3)
    plan = planned(history.events, given())
    assert isinstance(plan, TooLarge) and plan.limit == LIMIT
    assert plan.estimate > LIMIT
    history.said("And this.", "m2")
    assert isinstance(planned(history.events, given()), Trim)


def test_with_no_place_above_the_cut_the_request_is_too_large() -> None:
    history = History().start("w" * 20_000)
    plan = planned(history.events, given())
    assert isinstance(plan, TooLarge)
    assert plan.estimate > LIMIT


def test_a_message_in_the_middle_of_a_run_is_never_a_place_for_a_cut() -> None:
    history = History().start("Look.")
    # Steps, then a long message of yours inside the run: the newest place
    # is the last step's reply, below the message, and never the message.
    replies = [step(history, "r" * 500) for _ in range(14)]
    history.said("w" * 20_000, "m2")
    plan = planned(history.events, given(limit=13_000, window=40_000))
    assert isinstance(plan, Compact) and plan.cut == replies[-1]


def test_a_trim_that_leaves_too_much_gives_way_to_a_compaction() -> None:
    history = History().start("Look.")
    # Results of 500 characters are never stubbed, so a trim saves nothing.
    places = [step(history, "r" * 500) for _ in range(30)]
    plan = planned(history.events, given())
    assert isinstance(plan, Compact)
    assert plan.cut in places
    # The step's own allowance, which the window holds: a model that
    # reasons spends part of it before the summary's text.
    assert plan.max_output == 1_000
    words = summary_words(FRONT, CONTEXT, LIMIT)
    assert plan.request.messages[-1].parts[-2:] == (
        TextPart(harness_texts.summary_length(words)),
        TextPart(harness_texts.SUMMARY_INSTRUCTION),
    )


def test_a_trim_must_bring_the_request_to_the_after_mark_not_just_the_limit() -> None:
    history = History().start("Look.")
    for n in range(3):
        step(history, f"{n}" * 1_800)
    for _ in range(10):
        step(history, "r" * 500)
    room = room_of(FRONT, CONTEXT, LIMIT)
    trimmed = planned([*history.events], given())
    # Stubbing the three large results would bring it under the limit, but
    # not to the front plus half the room, so it compacts.
    assert isinstance(trimmed, Compact)
    history.trimmed(trimmed.cut)
    sent = planned(history.events, given())
    assert isinstance(sent, Send)
    assert LIMIT - room // 2 < sent.built.estimate <= LIMIT


def test_the_recent_part_is_measured_without_the_reasoning_it_will_lose() -> None:
    history = History().start("Look.")
    for n in range(4):
        step(history, f"{n}" * 1_800)
    thought = ReasoningPart("t" * 1_800, "made-up", {})
    under = built_under(FRONT, CONTEXT, LIMIT)
    places: list[int] = []
    for _ in range(3):
        made = call(f"call_{len(history.events)}")
        history.step = (history.step or 0) + 1
        asked = history.add("model_request", {"deadline_ms": 1, "built_under": under})
        reply = history.reply(thought, made, reason="tool_calls")
        # The reply answers a request built under the plan's own hash, so
        # the step's request sends its reasoning.
        history.events[-1] = dataclasses.replace(reply, cause=asked.event_id)
        places.append(reply.seq)
        history.ran(made, "Seen.")
    plan = planned(history.events, given())
    # With their reasoning the three steps are over the share; without it,
    # as they will be sent after the reduction, they all fit.
    assert isinstance(plan, Trim) and plan.upto <= places[0]


def test_when_no_form_of_the_summary_fits_the_window_the_request_is_too_large() -> None:
    history = History().start("w" * 20_000)
    cut = step(history, "Seen.")
    history.summarized(cut, TextPart("Read your long message."))
    for _ in range(3):
        step(history, "r" * 500)
    # The open run's message is pinned whole, in every form of the summary
    # request too, and it alone is over the window.
    plan = planned(history.events, given(window=8_000))
    assert isinstance(plan, TooLarge)


def test_a_summary_request_that_fits_only_in_its_shorter_form() -> None:
    history = History().start("Look.")
    old_cut = step(history, "Seen.", said="First look.")
    history.summarized(old_cut, TextPart("Looked once."))
    answered(history)
    history.end()
    history.start("w" * 30_000, "m2", "run-2")
    answered(history)
    history.end()
    history.start("Go on.", "m3", "run-3")
    for _ in range(3):
        step(history, "r" * 500)
    plan = planned(history.events, given(window=12_000))
    log = log_of(plan)
    # The history starts at the cut in force, so no step is left out, and
    # the old message of yours is cut to a result's share.
    yours = texts_from(log, "user")
    assert yours[0].startswith(harness_texts.SUMMARY_NOTE)
    assert "First look." in texts_from(log, "assistant")
    (long,) = [text for text in yours if text.startswith("w")]
    assert len(long) < 30_000 and "[The output was 30000 characters long" in long


def test_a_summary_request_that_fits_only_in_its_shortest_form() -> None:
    history = History().start("Look.")
    for n in range(10):
        step(history, "Seen.", said=f"{n}" * 3_000)
    plan = planned(history.events, given(window=12_000))
    assert isinstance(plan, Compact)
    said = texts_from(log_of(plan), "assistant")
    # The oldest steps are left out until the rest fits the window.
    assert "0" * 3_000 not in said
    assert "8" * 3_000 in said
    assert plan.request.estimate + plan.max_output <= 12_000
    # The call gets what the window leaves, up to the step's own, and that
    # holds at least the summary's share.
    assert plan.max_output == min(1_000, 12_000 - plan.request.estimate)
    share = summary_share(FRONT, CONTEXT, LIMIT)
    assert plan.max_output >= min(share, 1_000)


def test_a_refusal_as_too_large_forces_one_compaction_whatever_the_estimate() -> None:
    history = History().start("Look.")
    step(history, "Seen.")
    step(history, "Seen again.")
    history.request()
    history.reply(error=TOO_LARGE)
    plan = planned(history.events, given(limit=100_000))
    assert isinstance(plan, Compact)
    history.summarized(plan.cut)
    assert isinstance(planned(history.events, given(limit=100_000)), Send)


def test_the_recent_part_is_measured_without_the_stubs_of_an_earlier_trim() -> None:
    history = History().start("Look.")
    for n in range(4):
        step(history, f"{n}" * 1_950)
    kept = step(history, "Seen.")
    history.trimmed(kept)
    step(history, "Seen again.")
    history.request()
    history.reply(error=TOO_LARGE)
    plan = planned(history.events, given())
    # Stubbed, the four old results would fit the share, and the cut would
    # go back past them. The recent part is kept word for word, so it is
    # measured whole, and the cut stops above them.
    assert isinstance(plan, Compact) and plan.cut == kept


def test_a_refusal_in_a_run_that_has_ended_forces_nothing_in_the_next() -> None:
    history = History().start("Look.")
    step(history, "Seen.")
    history.request()
    history.reply(error=TOO_LARGE)
    history.end("failed", "model_too_large")
    history.start("Again.", "m2", "run-2")
    assert isinstance(planned(history.events, given(limit=100_000)), Send)


def test_after_a_run_ended_too_large_a_new_message_is_cut_at_and_then_sent() -> None:
    history = History().start("Look.")
    for n in range(3):
        step(history, f"{n}" * 1_800)
    history.trimmed(len(history.events))
    for n in range(3, 8):
        step(history, f"{n}" * 1_800)
    # The last step's result is under a result's share, but with the run's
    # end it is over the recent part's.
    step(history, "8" * 1_950)
    history.too_large(5_000, LIMIT)
    history.end("failed", "context_too_large")
    message = history.start("Go on.", "m2", "run-2").events[-1].seq
    plan = planned(history.events, given())
    assert isinstance(plan, Trim) and plan.upto == message
    history.trimmed(plan.upto)
    assert isinstance(planned(history.events, given()), Send)


def test_a_log_the_builder_cannot_read_is_its_failure() -> None:
    history = History().start("Look.")
    history.add("user_message", {"text": 3})
    plan = planned(history.events, given())
    assert isinstance(plan, Failure) and plan.kind == "fatal"


def test_a_reduction_event_that_does_not_fit_is_fatal() -> None:
    history = History().start("Look.")
    history.add("context_trimmed", {"upto": -1, "blobs": []})
    plan = planned(history.events, given())
    assert isinstance(plan, Failure) and plan.kind == "fatal"


def test_no_summary_request_asks_to_sum_up_nothing() -> None:
    # Your long message is in every form, so the only form that fits the
    # window would hold the instruction alone.
    history = History().start("Look.")
    step(history, "Seen.", said="x" * 30_000)
    step(history, "Seen.", said="ok")
    step(history, "Seen.", said="ok")
    plan = planned(history.events, given(window=12_000))
    assert isinstance(plan, TooLarge)


def test_with_a_summary_in_force_the_last_form_carries_that_summary_alone() -> None:
    history = History().start("Look.")
    old_cut = step(history, "Seen.")
    history.summarized(old_cut, TextPart("Looked once."))
    step(history, "Seen.", said="x" * 30_000)
    step(history, "Seen.", said="ok")
    step(history, "Seen.", said="ok")
    plan = planned(history.events, given(window=12_000))
    assert isinstance(plan, Compact)
    shown = [p for m in plan.request.messages for p in m.parts]
    assert len(shown) == 3
    assert isinstance(shown[0], TextPart) and "Looked once." in shown[0].text
    assert shown[2] == TextPart(harness_texts.SUMMARY_INSTRUCTION)


def test_the_summary_request_shows_the_results_whole_when_that_fits() -> None:
    history = History().start("Look.")
    for n in range(3):
        step(history, f"{n}" * 1_800)
    for _ in range(10):
        step(history, "r" * 500)
    plan = planned(history.events, given())
    lines = log_of(plan)
    for n in range(3):
        assert {"from": "wait", "result": str(n) * 1_800} in lines


def many_at_once(history: History, count: int, size: int) -> int:
    """Add a step whose one reply makes `count` calls, each with a result of `size`."""
    made = [call(f"call_{len(history.events)}_{n}") for n in range(count)]
    history.request()
    reply = history.reply(TextPart("Reading them all."), *made, reason="tool_calls")
    for n, each in enumerate(made):
        history.ran(each, f"{n % 10}" * size)
    return reply.seq


def test_the_results_of_one_reply_share_one_results_room() -> None:
    history = History().start("Look.")
    step(history, "Seen.")
    # Twelve results of 900 characters: each fits a result's share alone,
    # and all twelve are far over the limit together.
    many_at_once(history, 12, 900)
    plan = planned(history.events, given())
    assert isinstance(plan, Send), plan
    room = room_of(FRONT, CONTEXT, LIMIT)
    share_bytes = room * CONTEXT.result_permille // 1_000 * 2
    shown = results(plan)[-12:]
    assert all(text != f"{n % 10}" * 900 for n, text in enumerate(shown))
    assert sum(len(text) for text in shown) <= share_bytes + 12 * 200


def test_a_reply_with_one_call_keeps_the_whole_results_share() -> None:
    history = History().start("Look.")
    room = room_of(FRONT, CONTEXT, LIMIT)
    fits = room * CONTEXT.result_permille // 1_000 * 2 - 10
    step(history, "r" * fits)
    plan = planned(history.events, given())
    assert isinstance(plan, Send)
    assert results(plan)[-1] == "r" * fits


def test_no_summary_is_asked_for_when_what_stays_cannot_fit_beside_it() -> None:
    history = History().start("Look.")
    for _ in range(30):
        step(history, "r" * 500)
    # The newest step's own text, kept word for word, is over the limit.
    history.request()
    history.reply(TextPart("w" * 9_000), call("call_last"), reason="tool_calls")
    history.ran(call("call_last"), "Seen.")
    plan = planned(history.events, given())
    assert isinstance(plan, TooLarge), plan


def test_no_summary_is_asked_for_when_your_own_message_cannot_fit_beside_it() -> None:
    # A message of the open run is kept word for word beside the summary, so
    # the estimate after one must count it.
    history = History().start("Look. " + "m" * 9_000)
    for _ in range(30):
        step(history, "r" * 500)
    plan = planned(history.events, given())
    assert isinstance(plan, TooLarge), plan


def test_small_results_of_a_reply_leave_their_room_to_a_large_one() -> None:
    history = History().start("Look.")
    room = room_of(FRONT, CONTEXT, LIMIT)
    share_bytes = room * CONTEXT.result_permille // 1_000 * 2
    made = [call(f"call_{n}") for n in range(4)]
    history.request()
    history.reply(TextPart("Reading them all."), *made, reason="tool_calls")
    for each in made[:3]:
        history.ran(each, "small")
    # Under a quarter each, this one would be cut. The small ones use
    # little, so it keeps what they leave and stays whole.
    history.ran(made[3], "L" * (share_bytes - 200))
    plan = planned(history.events, given())
    assert isinstance(plan, Send), plan
    assert results(plan)[-4:] == ["small"] * 3 + ["L" * (share_bytes - 200)]
