"""The reductions in force, read from the log, and when a compaction is forced."""

import pytest

from lamplighter.core.reductions import (
    Reductions,
    forced_compaction,
    reductions_in_force,
)
from lamplighter.ports import Failure, ReasoningPart, StopReason, TextPart
from tests.run_history import History, call, reply_payload

TOO_LARGE = Failure(kind="too_large", effect="none", message="Too long.", source="t")
TIMEOUT = Failure(kind="timeout", effect="unknown", message="Slow.", source="t")


def worked() -> History:
    history = History().start("Look around.")
    for name in ("call_a", "call_b"):
        made = call(name)
        history.request()
        history.reply(made, reason="tool_calls")
        history.ran(made)
    return history


def test_with_no_reduction_event_nothing_is_in_force() -> None:
    assert reductions_in_force(worked().events) == Reductions()


def test_a_whole_summary_is_in_force_with_its_cut() -> None:
    history = worked()
    done = history.summarized(5, TextPart("Looked at two files."))
    assert reductions_in_force(history.events) == Reductions(
        cut=5, summary="Looked at two files.", newest=done.seq
    )


def test_the_summary_is_its_visible_texts_joined_and_reasoning_is_not_in_it() -> None:
    history = worked()
    history.summarized(
        5,
        ReasoningPart("Thinking.", "made-up", {}),
        TextPart("First."),
        TextPart("  "),
        TextPart("Second."),
    )
    assert reductions_in_force(history.events).summary == "First.\n\nSecond."


@pytest.mark.parametrize(
    ("reason", "error"),
    [("max_output", None), ("tool_calls", None), ("end", TIMEOUT)],
)
def test_a_summary_that_did_not_stop_at_its_end_is_not_in_force(
    reason: StopReason, error: Failure | None
) -> None:
    history = worked()
    history.summarized(5, TextPart("Cut off."), reason=reason, error=error)
    assert reductions_in_force(history.events) == Reductions()


def test_a_summary_that_calls_a_tool_is_not_in_force() -> None:
    history = worked()
    history.summarized(5, TextPart("Let me look."), call("call_x"))
    assert reductions_in_force(history.events) == Reductions()


# Made-up replies that carried the work on: a call in a local server's
# tags after some text, two calls in a row, and a call in the work log's
# own way of writing one.
WRITTEN_CALLS = (
    "The totals are in.\n\n<tool_call>\n<function=bash>\n<parameter=command>\n"
    "ls\n</parameter>\n</function>\n</tool_call>",
    "<tool_call>\n<function=read_file>\n</function>\n</tool_call>\n<tool_call>\n"
    "<function=read_file>\n</function>\n</tool_call>",
    '[call read_file {"path": "notes.txt"}]',
)


@pytest.mark.parametrize("text", WRITTEN_CALLS)
def test_a_summary_that_writes_a_call_as_text_is_not_in_force(text: str) -> None:
    history = worked()
    history.summarized(5, TextPart(text))
    assert reductions_in_force(history.events) == Reductions()


def test_a_summary_that_only_tells_of_a_call_is_in_force() -> None:
    told = "The agent made a call to read_file, [call it a check], and found two."
    history = worked()
    history.summarized(5, TextPart(told))
    assert reductions_in_force(history.events).summary == told


def test_a_summary_with_no_visible_text_is_not_in_force() -> None:
    history = worked()
    history.summarized(5, ReasoningPart("Only thinking.", "made-up", {}))
    assert reductions_in_force(history.events) == Reductions()


def test_the_newest_summary_in_force_wins_and_a_later_failure_changes_nothing() -> None:
    history = worked()
    history.summarized(3, TextPart("Older."))
    newer = history.summarized(5, TextPart("Newer."))
    history.summarized(7, TextPart("Cut."), reason="max_output")
    found = reductions_in_force(history.events)
    assert (found.cut, found.summary, found.newest) == (5, "Newer.", newer.seq)


def test_the_trim_reaches_as_far_as_its_furthest_and_the_newest_is_its_seq() -> None:
    history = worked()
    history.trimmed(6)
    last = history.trimmed(4)
    found = reductions_in_force(history.events)
    assert (found.trim_upto, found.newest) == (6, last.seq)


def test_the_newest_reduction_is_the_later_of_a_trim_and_a_summary() -> None:
    history = worked()
    trim = history.trimmed(4)
    history.summarized(5, TextPart("Later."), reason="max_output")
    assert reductions_in_force(history.events).newest == trim.seq
    done = history.summarized(5, TextPart("Later."))
    assert reductions_in_force(history.events).newest == done.seq
    again = history.trimmed(8)
    assert reductions_in_force(history.events).newest == again.seq


def test_a_tainted_result_below_the_cut_taints_the_summary() -> None:
    history = History().start("Fetch it.")
    made = call("call_a", "web_fetch")
    history.request()
    history.reply(made, reason="tool_calls")
    history.intent(made)
    tainted = history.add(
        "tool_result",
        {
            "call_id": made.id,
            "text": '{"outside_text": "A page."}',
            "is_error": False,
            "tainted": True,
        },
    )
    above = tainted.seq + 1
    history.request()
    history.reply(TextPart("Read it."))
    history.summarized(tainted.seq, TextPart("Fetched a page."))
    assert not reductions_in_force(history.events).tainted
    history.summarized(above, TextPart("Fetched a page."))
    assert reductions_in_force(history.events).tainted


@pytest.mark.parametrize(
    "payload", [{"upto": -1, "blobs": []}, {"upto": "4", "blobs": []}, {"blobs": []}]
)
def test_a_trim_with_no_whole_reach_is_refused(payload: dict[str, object]) -> None:
    history = worked()
    history.add("context_trimmed", payload)
    with pytest.raises(ValueError, match="upto"):
        reductions_in_force(history.events)


def test_a_summary_with_no_whole_cut_is_refused() -> None:
    history = worked()
    shown = (TextPart("A made-up summary."),)
    history.add(
        "compaction", {**reply_payload(shown, "end", None, None, None), "cut": True}
    )
    with pytest.raises(ValueError, match="cut"):
        reductions_in_force(history.events)


def refused(history: History) -> None:
    history.request()
    history.reply(error=TOO_LARGE)


def test_a_refusal_as_too_large_forces_one_compaction() -> None:
    history = worked()
    assert not forced_compaction(history.events)
    refused(history)
    assert forced_compaction(history.events)
    history.summarized(9)
    assert not forced_compaction(history.events)


def test_a_failed_compaction_after_the_refusal_still_ends_the_force() -> None:
    history = worked()
    refused(history)
    history.summarized(9, TextPart("Cut."), reason="max_output")
    assert not forced_compaction(history.events)


def test_a_second_refusal_after_its_compaction_is_not_forced_again() -> None:
    history = worked()
    refused(history)
    history.summarized(9)
    refused(history)
    assert not forced_compaction(history.events)


def test_a_compaction_before_the_run_s_earlier_reply_does_not_count() -> None:
    history = worked()
    history.summarized(3)
    history.request()
    history.reply(TextPart("Still going."))
    refused(history)
    assert forced_compaction(history.events)


def test_a_refusal_as_the_first_reply_after_a_compaction_is_not_forced() -> None:
    history = History().start("Look around.")
    history.summarized(2)
    refused(history)
    assert not forced_compaction(history.events)


def test_another_failure_forces_nothing() -> None:
    history = worked()
    history.request()
    history.reply(error=TIMEOUT)
    assert not forced_compaction(history.events)


def test_a_refusal_in_a_run_that_has_ended_forces_nothing() -> None:
    history = worked()
    refused(history)
    history.end("failed", "model_too_large")
    assert not forced_compaction(history.events)
    history.start("Go on.", "m2", "run-2")
    assert not forced_compaction(history.events)
    refused(history)
    assert forced_compaction(history.events)


def test_a_move_to_another_model_after_the_refusal_forces_nothing() -> None:
    history = worked()
    refused(history)
    history.chose(position=1)
    assert not forced_compaction(history.events)
