"""The sum of a session's newest run, which agrees with the day report."""

import re
from typing import Any, cast

from lamplighter.core import DayReport, TokenCounts, run_summary
from lamplighter.ports import Event, Failure, TextPart, ToolCallPart, Usage
from tests.run_history import History
from tests.span_kit import MadeUpLog, tool_call

TIMEOUT = Failure(kind="timeout", effect="unknown", message="Made up.", source="t")
DAY = "2026-11-26"


def three_runs() -> MadeUpLog:
    log = MadeUpLog()
    first = log.run("sess-a", "run-1")
    first.start()
    note, other = tool_call("c1", "note", n=1), tool_call("c2", "note", n=2)
    first.request()
    first.reply(note, other, reason="tool_calls", usage=Usage(300, 120, 30, 60))
    first.ran(note)
    first.ran(other)
    first.request()
    first.reply(TextPart(text="All done."), cost=1_000)
    first.end()
    second = log.run("sess-a", "run-2")
    second.start()
    second.request()
    second.reply(usage=None, cost=None, error=TIMEOUT, reported=None)
    second.end("failed", "model_timeout")
    log.run("sess-b", "run-3").start()
    return log


def load_skill(call_id: str, skill: str) -> ToolCallPart:
    # Built whole, since the skill's argument is called "name" like the tool.
    return ToolCallPart(id=call_id, name="load_skill", arguments={"name": skill})


def report_line(events: list[Event], start: str) -> str:
    counts = DayReport(DAY, None)
    for event in events:
        counts.count(event)
    return next(line for line in counts.lines() if line.startswith(start))


def test_the_newest_run_of_a_session_is_summed() -> None:
    events = [event for event in three_runs().events if event.session_id == "sess-a"]
    summary = run_summary(events)
    assert summary is not None
    assert (summary.run_id, summary.reason, summary.detail) == (
        "run-2",
        "failed",
        "model_timeout",
    )
    assert (summary.steps, summary.tool_calls, summary.micro_dollars) == (1, 0, None)
    assert summary.tokens == TokenCounts(0, 0, 0, 0)


def test_the_counts_of_a_run_equal_those_of_the_day_report() -> None:
    log = three_runs()
    first = [event for event in log.events if event.run_id in (None, "run-1")]
    summary = run_summary(first)
    assert summary is not None and summary.reason == "done"
    tokens = summary.tokens
    assert report_line(first, "Steps: ") == f"Steps: {summary.steps}"
    assert report_line(first, "Tool calls: ") == f"Tool calls: {summary.tool_calls}"
    assert report_line(first, "Tokens in: ") == (
        f"Tokens in: {tokens.input} ({tokens.uncached} not cached, {tokens.read}"
        f" read from the cache, {tokens.written} written to the cache)"
    )
    assert report_line(first, "Tokens out: ") == f"Tokens out: {tokens.output}"
    cost = re.fullmatch(r"Cost: \$(\d+)\.(\d{6})", report_line(first, "Cost: "))
    assert cost is not None
    assert int(cost.group(1)) * 1_000_000 + int(cost.group(2)) == summary.micro_dollars
    assert (summary.steps, summary.tool_calls) == (2, 2)


def test_a_summary_call_is_a_step_and_its_reply_is_summed() -> None:
    log = MadeUpLog()
    run = log.run("sess-a", "run-1")
    run.start()
    run.request()
    run.reply(usage=Usage(300, 120, 30, 60), cost=1_000)
    run.summary(cut=3)
    run.request()
    run.reply(TextPart(text="All done."), usage=Usage(10, 20, 0, 5), cost=500)
    run.end()
    summary = run_summary(log.events)
    assert summary is not None
    assert summary.steps == 3
    assert summary.micro_dollars == 1_000 + 1_234 + 500
    assert summary.tokens == TokenCounts(
        300 + 100 + 10, 120 + 40 + 20, 30 + 10, 60 + 20 + 5
    )
    assert report_line(log.events, "Steps: ") == "Steps: 3"
    assert report_line(log.events, "Tokens out: ") == (
        f"Tokens out: {summary.tokens.output}"
    )


def test_a_run_that_has_not_ended_has_no_reason() -> None:
    summary = run_summary(
        [event for event in three_runs().events if event.session_id == "sess-b"]
    )
    assert summary is not None and summary.run_id == "run-3"
    assert (summary.reason, summary.detail, summary.steps) == (None, None, 0)
    assert summary.micro_dollars == 0


def test_events_with_no_run_give_nothing() -> None:
    assert run_summary([]) is None


def asked(history: History, name: str) -> None:
    history.add("model_request", {"deadline_ms": 600_000, "model_name": name})


def markup_failure() -> Failure:
    return Failure(
        kind="transient",
        effect="none",
        message="Made up.",
        source="openai_chat",
        detail={"model_output": "call_markup"},
    )


def test_the_models_asked_are_named_once_each_in_order() -> None:
    history = History().start()
    history.chose("local")
    asked(history, "local")
    history.reply(TextPart(text="Thinking."), reason="tool_calls")
    asked(history, "local")
    history.chose("frontier", 1, "model_failed")
    asked(history, "frontier")
    history.reply(TextPart(text="Done."))
    history.end()
    summary = run_summary(history.events)
    assert summary is not None
    assert summary.models_called == ("local", "frontier")
    assert summary.escalated


def test_a_model_asked_only_for_a_summary_is_named_and_counts_as_a_move() -> None:
    history = History().start()
    history.chose("local")
    asked(history, "local")
    history.chose("frontier", 1, "model_failed")
    history.add("compaction_request", {"cut": 1, "model_name": "frontier"})
    history.end("failed", "compaction_failed")
    summary = run_summary(history.events)
    assert summary is not None
    assert summary.models_called == ("local", "frontier")
    assert summary.escalated


def test_a_choice_on_a_signal_with_no_request_after_it_is_no_escalation() -> None:
    history = History().start()
    history.chose("local")
    asked(history, "local")
    history.chose("frontier", 1, "too_large")
    history.end("failed", "model_unavailable")
    summary = run_summary(history.events)
    assert summary is not None
    assert summary.models_called == ("local",)
    assert not summary.escalated


def test_a_model_skipped_at_the_start_is_no_escalation() -> None:
    history = History().start()
    history.chose("frontier", 1, "skipped")
    asked(history, "frontier")
    history.end()
    summary = run_summary(history.events)
    assert summary is not None and not summary.escalated


def test_a_later_escalation_is_found_after_an_earlier_request() -> None:
    history = History().start()
    history.chose("local")
    asked(history, "local")
    history.chose("middle", 1, "empty_reply")
    asked(history, "local")
    asked(history, "middle")
    summary = run_summary(history.events)
    assert summary is not None and summary.escalated


def test_the_backup_took_over_when_the_last_model_asked_is_not_the_first() -> None:
    history = History().start()
    history.chose("local")
    asked(history, "local")
    history.chose("frontier", 1, "model_failed")
    before = run_summary(history.events)
    asked(history, "frontier")
    after = run_summary(history.events)
    assert before is not None and before.took_over is None
    assert after is not None and after.took_over == "frontier"


def test_the_backup_took_over_when_the_main_model_was_skipped() -> None:
    history = History().start()
    history.chose("frontier", 1, "skipped")
    history.add("compaction_request", {"cut": 1, "model_name": "frontier"})
    summary = run_summary(history.events)
    assert summary is not None and summary.took_over == "frontier"


def test_no_model_took_over_from_one_the_run_went_back_to() -> None:
    history = History().start()
    history.chose("frontier", 1, "skipped")
    asked(history, "frontier")
    history.chose("local")
    asked(history, "local")
    summary = run_summary(history.events)
    assert summary is not None and summary.took_over is None


def test_the_last_reply_s_output_fault_is_kept() -> None:
    history = History().start()
    history.chose("local")
    asked(history, "local")
    history.reply(error=markup_failure())
    history.end("failed", "model_transient")
    summary = run_summary(history.events)
    assert summary is not None and summary.output_fault == "call_markup"
    history = History().start()
    asked(history, "local")
    history.reply(error=markup_failure())
    asked(history, "local")
    history.reply(TextPart(text="Done."))
    summary = run_summary(history.events)
    assert summary is not None and summary.output_fault is None
    history = History().start()
    asked(history, "local")
    history.reply(error=TIMEOUT)
    summary = run_summary(history.events)
    assert summary is not None and summary.output_fault is None


def test_a_summary_s_output_fault_is_kept_and_a_later_step_clears_it() -> None:
    history = History().start()
    asked(history, "local")
    cut = history.reply(TextPart(text="Looked.")).seq
    history.summarized(cut, error=markup_failure())
    history.end("failed", "compaction_failed")
    summary = run_summary(history.events)
    assert summary is not None and summary.output_fault == "call_markup"
    history = History().start()
    asked(history, "local")
    cut = history.reply(error=markup_failure()).seq
    history.summarized(cut)
    asked(history, "local")
    history.reply(TextPart(text="Done."))
    summary = run_summary(history.events)
    assert summary is not None and summary.output_fault is None


def test_a_reply_with_no_price_leaves_the_cost_unknown_but_not_the_least() -> None:
    # A call that failed before it was billed has no price. The run's cost is
    # then not known, but what its other replies cost was still spent, and
    # the day report shows that same sum with the call it could not price.
    log = MadeUpLog()
    run = log.run("sess-a", "run-1")
    run.start()
    run.request()
    run.reply(TextPart(text="Partly."), cost=2_500)
    run.request()
    run.reply(usage=None, cost=None, error=TIMEOUT, reported=None)
    run.end("failed", "model_timeout")
    summary = run_summary(log.events)
    assert summary is not None
    assert (summary.micro_dollars, summary.least_micro_dollars) == (None, 2_500)
    assert report_line(log.events, "Cost: ") == "Cost: $0.002500 (1 call with no price)"


def test_each_skill_a_load_skill_call_loaded_is_named_once_in_order() -> None:
    log = MadeUpLog()
    run = log.run()
    run.start()
    notes, rules = (
        load_skill("c1", "notes"),
        load_skill("c2", "house-rules"),
    )
    run.request()
    run.reply(notes, rules, reason="tool_calls")
    run.ran(notes, '<skill_content name="notes">Made up.</skill_content>')
    run.ran(rules, '<skill_content name="house-rules">Made up.</skill_content>')
    again = load_skill("c1", "notes")
    run.request()
    run.reply(again, reason="tool_calls")
    run.ran(again)
    run.end()
    summary = run_summary(log.events)
    assert summary is not None
    assert summary.skills_loaded == ("notes", "house-rules")


def test_a_skill_is_not_loaded_by_an_error_a_reference_another_tool_or_no_result() -> (
    None
):
    log = MadeUpLog()
    run = log.run()
    run.start()
    missing = load_skill("c1", "no-such-skill")
    refused = load_skill("c2", "refused")
    # A file the run read can hold what a loaded skill's result holds.
    read = tool_call("c3", "read_file", path="notes.md")
    unanswered = load_skill("c4", "unanswered")
    reference = ToolCallPart(
        id="c5", name="load_skill", arguments={"name": "notes", "file": "a.md"}
    )
    run.request()
    run.reply(missing, refused, read, unanswered, reference, reason="tool_calls")
    run.result(missing, "There is no skill named no-such-skill.", is_error=True)
    run.result(refused, "Refused.", harness="refused")
    run.ran(read, '<skill_content name="read">Made up.</skill_content>')
    run.ran(reference, '<skill_reference skill="notes" file="a.md">x</skill_reference>')
    run.end("failed", "made_up")
    summary = run_summary(log.events)
    assert summary is not None and summary.skills_loaded == ()


def test_a_result_counts_only_for_a_call_of_the_newest_whole_reply() -> None:
    log = MadeUpLog()
    run = log.run()
    run.start()
    earlier, refused = load_skill("c1", "earlier"), load_skill("c2", "refused")
    run.request()
    run.reply(earlier, reason="tool_calls")
    run.request()
    # A refused reply is not whole, so its call is never waited on.
    run.reply(refused, reason="refused")
    run.ran(refused)
    later = load_skill("c3", "later")
    run.request()
    run.reply(later, reason="tool_calls")
    # A result for a call of an older reply, and one for no call at all.
    run.ran(earlier)
    run.ran(load_skill("c9", "stray"))
    run.end("failed", "made_up")
    summary = run_summary(log.events)
    assert summary is not None and summary.skills_loaded == ()


def _saved(*replies: dict[str, int]) -> int | None:
    """Give what the cache saved on a run of replies saved with these costs."""
    log = MadeUpLog()
    run = log.run()
    run.start()
    for costs in replies:
        run.request()
        reply = run.reply(TextPart(text="Made up."), cost=None)
        cast(dict[str, Any], reply.payload).update(costs)
    run.end()
    summary = run_summary(log.events)
    assert summary is not None
    return summary.cache_saved


def test_what_the_cache_saved_is_summed_over_the_replies() -> None:
    # The first call stores more than it reuses, so it costs more than it would.
    first = {"cost_micro_dollars": 120, "cost_with_no_cache": 100}
    second = {"cost_micro_dollars": 30, "cost_with_no_cache": 200}
    assert _saved(first) == -20
    assert _saved(first, second) == 150


def test_a_reply_saved_before_leaves_what_the_cache_saved_unknown() -> None:
    known = {"cost_micro_dollars": 30, "cost_with_no_cache": 200}
    assert _saved(known, {"cost_micro_dollars": 30}) is None
    assert _saved(known, {"cost_with_no_cache": 200}) is None
