"""The daily report: every line on a made-up day, and the edges of a day."""

from datetime import datetime, timedelta
from typing import Any

from lamplighter.core import DayReport
from lamplighter.core.harness_texts import CHECK_NOT_RUN
from lamplighter.ports import Event, Failure, TextPart, ToolCallPart
from tests.span_kit import START, MadeUpLog, MadeUpRun, tool_call

DAY = "2026-11-26"
TIMEOUT = Failure(kind="timeout", effect="unknown", message="Made up.", source="t")


def made_up_day() -> MadeUpLog:
    """Three runs: one that went well, one whose call timed out, one cut short."""
    log = MadeUpLog()
    first = log.run("sess-a", "run-1")
    first.start()
    note, broken = tool_call("c1", "note", n=1), tool_call("c2", "note", n=2)
    first.request()
    first.reply(note, broken, reason="tool_calls", duration_ms=1_200)
    first.ran(note)
    first.intent(broken)
    first.result(broken, is_error=True)
    first.request()
    first.reply(TextPart(text="All done."), duration_ms=2_000)
    first.end()
    second = log.run("sess-a", "run-2")
    second.start()
    second.request()
    second.reply(
        usage=None, cost=None, error=TIMEOUT, reported=None, duration_ms=600_000
    )
    second.end("failed", "model_timeout")
    third = log.run("sess-b", "run-3")
    third.start()
    # A request saved before the model was saved on it.
    third.request(model=None, provider=None)
    third.reply(TextPart(text="Old."), cost=None, reported="made-up-0")
    third.request()
    third.end("limit", "seconds")
    return log


def report(events: list[Event], day: str = DAY, audit: str | None = None) -> list[str]:
    counts = DayReport(day, audit)
    for event in events:
        counts.count(event)
    return counts.lines()


def test_a_made_up_day_gives_every_line_of_the_report() -> None:
    assert report(made_up_day().events) == [
        "Day 2026-11-26, 00:00 to 24:00 UTC",
        "Runs ended: 3 (1 done, 1 failed, 1 limit)",
        "Steps: 5",
        "Tool calls: 2",
        "Context: 0 trims, 0 compactions, 0 too large.",
        "Tokens in: 450 (300 not cached, 120 read from the cache,"
        " 30 written to the cache)",
        "Tokens out: 60",
        "Cache hit rate: 26.7%",
        "Cost: $0.002468 (2 calls with no price)",
        "By model:",
        "  made-up-0: 1 call, 0.1 s, in 100 + 40 read + 10 written, out 20, no price",
        "  made-up-1: 3 calls, 603.2 s, in 200 + 80 read + 20 written, out 40,"
        " $0.002468 (1 call with no price)",
        "Model calls with no saved reply: 1. The provider may have billed them."
        " They are in no sum above. A call that is running right now is counted"
        " here too.",
        "Replies with a token count missing: 1. They are in no token sum above.",
        "Errors by kind:",
        "  model timeout: 1",
        "  run failed: model_timeout: 1",
        "  run limit: seconds: 1",
        "  tool tool_error: 1",
        "Questions and refusals: none",
        "Checks: none",
        "Runs:",
        "  07:35:13 done, 2 steps, 2 tool calls, cache 26.7%, $0.002468,"
        " session sess-a run run-1",
        "  07:35:13 failed: model_timeout, 1 step, 0 tool calls, cache none,"
        " no price, session sess-a run run-2",
        "  07:35:14 limit: seconds, 2 steps, 0 tool calls, cache 26.7%,"
        " no price, session sess-b run run-3",
    ]


def test_a_day_with_no_events_says_so_on_every_line() -> None:
    assert report(made_up_day().events, "2026-11-27") == [
        "Day 2026-11-27, 00:00 to 24:00 UTC",
        "Runs ended: 0",
        "Steps: 0",
        "Tool calls: 0",
        "Context: 0 trims, 0 compactions, 0 too large.",
        "Tokens in: 0 (0 not cached, 0 read from the cache, 0 written to the cache)",
        "Tokens out: 0",
        "Cache hit rate: none",
        "Cost: $0.000000",
        "By model: none",
        "Errors by kind: none",
        "Questions and refusals: none",
        "Checks: none",
        "Runs: none",
    ]


def at(text: str) -> int:
    """Give a time of day in UTC as ms after the kit's start."""
    moment = datetime.fromisoformat(text + "+00:00")
    return (moment - START) // timedelta(milliseconds=1)


def across_midnight() -> MadeUpLog:
    """A run from before midnight to after it, with a call that spans it."""
    log = MadeUpLog()
    run = log.run()
    run.start(at_ms=at("2026-11-25T23:59:58"))
    run.request(at_ms=at("2026-11-25T23:59:58.500"))
    run.reply(TextPart(text="Before."), at_ms=at("2026-11-25T23:59:59"))
    run.request(at_ms=at("2026-11-25T23:59:59.500"))
    run.reply(TextPart(text="After."), cost=5_000, at_ms=at("2026-11-26T00:00:01"))
    run.end(at_ms=at("2026-11-26T00:00:02"))
    return log


def test_a_run_line_counts_the_whole_run_and_the_day_only_its_own_events() -> None:
    lines = report(across_midnight().events)

    assert "Steps: 0" in lines
    assert "Cost: $0.005000" in lines
    assert lines[-2:] == [
        "Runs:",
        "  00:00:02 done, 2 steps, 0 tool calls, cache 26.7%, $0.006234,"
        " session sess-a run run-1",
    ]


def test_a_call_across_midnight_is_a_step_of_one_day_and_a_reply_of_the_next() -> None:
    first = report(across_midnight().events, "2026-11-25")
    second = report(across_midnight().events, "2026-11-26")

    assert "Steps: 2" in first
    assert [line for line in first if line.startswith("  made-up-1")] == [
        "  made-up-1: 1 call, 0.1 s, in 100 + 40 read + 10 written, out 20, $0.001234"
    ]
    # Its reply came, so it is no call with no saved reply on either day.
    assert not any(line.startswith("Model calls with no") for line in first + second)
    assert [line for line in second if line.startswith("  made-up-1")] == [
        "  made-up-1: 1 call, 0.1 s, in 100 + 40 read + 10 written, out 20, $0.005000"
    ]
    assert "Runs: none" in first


def test_days_in_a_row_count_as_one_day_of_them_all() -> None:
    counts = DayReport("2026-11-25", None, "2026-11-26")
    for event in across_midnight().events:
        counts.count(event)
    lines = counts.lines()
    assert lines[0] == "Days 2026-11-25 to 2026-11-26, 00:00 to 24:00 UTC"
    # The call is a step of the first day and its reply of the second, so
    # over both it is one whole call.
    assert "Steps: 2" in lines
    assert "Cost: $0.006234" in lines


def one_run(log: MadeUpLog) -> MadeUpRun:
    run = log.run()
    run.start()
    return run


def test_a_day_whose_replies_all_lack_a_cost_says_no_price() -> None:
    log = MadeUpLog()
    run = one_run(log)
    for _ in range(2):
        run.request()
        run.reply(TextPart(text="Free."), cost=None)
    run.end()

    lines = report(log.events)
    assert "Cost: no price" in lines
    row = "  made-up-1: 2 calls, 0.2 s, in 200 + 80 read + 20 written, out 40, no price"
    assert row in lines


def test_a_day_whose_replies_all_have_a_cost_gives_the_dollars_alone() -> None:
    log = MadeUpLog()
    run = one_run(log)
    run.request()
    run.reply(TextPart(text="Paid."), cost=2_500_000)
    run.end()

    assert "Cost: $2.500000" in report(log.events)


def test_a_run_with_no_saved_reply_has_no_price_and_its_day_costs_nothing() -> None:
    log = MadeUpLog()
    run = one_run(log)
    run.request()
    run.end("failed", "model_timeout")

    lines = report(log.events)
    assert "Cost: $0.000000" in lines
    [run_line] = [line for line in lines if " session " in line]
    assert ", 1 step, 0 tool calls, cache none, no price, session " in run_line


def test_a_reported_name_that_fails_the_check_is_shown_as_unknown() -> None:
    marker = "made up; rm -rf"
    log = MadeUpLog()
    run = one_run(log)
    run.request(model=None, provider=None)
    run.reply(TextPart(text="Old."), reported=marker)
    run.end()

    lines = report(log.events)
    assert any(line.startswith("  unknown: 1 call,") for line in lines)
    assert not any(marker in line for line in lines)


def test_a_failed_reply_that_reports_no_model_is_in_its_requested_models_row() -> None:
    log = MadeUpLog()
    run = one_run(log)
    run.request()
    run.reply(TextPart(text="Fine."))
    run.request()
    run.reply(error=TIMEOUT, reported=None, usage=None, cost=None)
    run.end("failed", "model_timeout")

    rows = [line for line in report(log.events) if line.startswith("  made-up-1")]
    assert rows == [
        "  made-up-1: 2 calls, 0.2 s, in 100 + 40 read + 10 written, out 20,"
        " $0.001234 (1 call with no price)"
    ]


def test_a_summary_call_is_a_step_and_each_reduction_is_on_the_context_line() -> None:
    log = MadeUpLog()
    run = log.run("sess-a", "run-1")
    run.start()
    read = tool_call("c1", "read_file", path="/made/up")
    run.request()
    run.reply(read, reason="tool_calls")
    run.ran(read)
    run.trimmed(5)
    run.summary(5)
    run.request()
    run.reply(TextPart(text="All done."))
    run.too_large(130_000, 100_000)
    run.end("failed", "context_too_large")
    lines = report(log.events)
    assert "Steps: 3" in lines
    assert "Context: 1 trim, 1 compaction, 1 too large." in lines
    # The summary call's tokens and cost are with the replies'.
    assert "Tokens out: 60" in lines
    assert "Cost: $0.003702" in lines


# The questions you were asked, how each ended, and the calls refused.


def asked(run: MadeUpRun, approval_id: str, rule_id: str, **more: Any) -> None:
    run.add("approval_asked", {"approval_id": approval_id, "rule_id": rule_id}, **more)


def closed(run: MadeUpRun, kind: str, approval_id: str, **fields: str) -> None:
    run.add(kind, {"approval_id": approval_id, **fields})


def refused(run: MadeUpRun, call_id: str, rule_id: str) -> None:
    payload = {"call_id": call_id, "text": "Refused.", "is_error": True}
    run.add("tool_result", {**payload, "harness": "denied", "rule_id": rule_id})


def questions_day() -> MadeUpLog:
    """Seven questions, one of each ending and one the bench answered, and refusals."""
    log = MadeUpLog()
    run = log.run()
    run.start()
    run.request()
    run.reply(TextPart(text="Asking."))
    asked(run, "ap-1", "no_rule")
    closed(run, "approval_answered", "ap-1", answer="yes", answered_by="you")
    asked(run, "ap-2", "no_rule")
    closed(run, "approval_answered", "ap-2", answer="no", answered_by="you")
    asked(run, "ap-3", "tainted_outward")
    closed(run, "approval_expired", "ap-3")
    asked(run, "ap-4", "no_rule")
    closed(run, "approval_superseded", "ap-4", by="message")
    asked(run, "ap-5", "ask_put")
    closed(run, "approval_superseded", "ap-5", by="run_end")
    asked(run, "ap-6", "no_rule")
    asked(run, "ap-7", "tainted_outward")
    closed(run, "approval_answered", "ap-7", answer="no", answered_by="bench")
    refused(run, "c1", "deny_put")
    refused(run, "c2", "protected_path")
    refused(run, "c3", "deny_put")
    run.end()
    return log


QUESTIONS = [
    "Questions and refusals:",
    "  Questions asked: 7 (yes 1, no 2, no answer 1, set aside 2, still open 1)",
    "  Asked by rule: ask_put 1, no_rule 4, tainted_outward 2",
    "  Answered by the bench: 1",
    "  Refused by rule: deny_put 2, protected_path 1",
]


def section(lines: list[str]) -> list[str]:
    start = next(n for n, line in enumerate(lines) if line.startswith("Questions"))
    end = next(n for n, line in enumerate(lines) if line.startswith("Checks"))
    return lines[start:end]


def skipped(run: MadeUpRun, call_id: str, rule_id: str) -> None:
    payload = {"call_id": call_id, "text": "Skipped.", "is_error": True}
    run.add(
        "tool_result",
        {
            **payload,
            "harness": "shadow_skipped",
            "decision": "skipped",
            "rule_id": rule_id,
        },
    )


def declined(run: MadeUpRun, call_id: str, approval_id: str) -> None:
    payload = {"call_id": call_id, "text": "Declined.", "is_error": True}
    run.add(
        "tool_result", {**payload, "harness": "declined", "approval_id": approval_id}
    )


def test_a_rehearsal_s_questions_and_skipped_actions_are_counted_apart() -> None:
    log = questions_day()
    run = log.run()
    run.start()
    run.request()
    run.reply(TextPart(text="Rehearsing."))
    asked(run, "ap-8", "no_rule")
    closed(run, "approval_answered", "ap-8", answer="no", answered_by="shadow")
    declined(run, "c7", "ap-8")
    asked(run, "ap-9", "tainted_outward")
    closed(run, "approval_answered", "ap-9", answer="no", answered_by="shadow")
    declined(run, "c8", "ap-9")
    skipped(run, "c4", "shadow_run")
    skipped(run, "c5", "shadow_run")
    skipped(run, "c6", "deny_put")
    # Your own no to a question of the day before is still counted.
    declined(run, "c9", "ap-2")
    run.end()
    lines = report(log.events)
    # The questions put to you, the bench's and the refusals are as before.
    assert section(lines) == [
        *QUESTIONS,
        "  Answered no in rehearsals: 2",
        "  Skipped in rehearsals by rule: deny_put 1, shadow_run 2",
    ]
    assert not any("shadow_skipped" in line for line in lines)
    assert "  tool declined: 1" in lines
    assert "  tool denied: 3" in lines


def test_a_call_that_waits_for_a_look_after_a_late_yes_is_no_error() -> None:
    log = questions_day()
    before = report(log.events)
    run = log.run()
    run.start()
    run.request()
    run.reply(TextPart(text="Looking again."))
    payload = {"call_id": "c4", "text": "Look first.", "is_error": True}
    run.add("tool_result", {**payload, "harness": "late_yes", "approval_id": "ap-1"})
    run.end()
    lines = report(log.events)
    assert not any("late_yes" in line for line in lines)
    assert section(lines) == section(before)


def test_the_questions_add_up_by_ending_and_rule_with_the_refusals() -> None:
    lines = report(questions_day().events)
    assert section(lines) == QUESTIONS
    assert "  tool denied: 3" in lines


def test_a_question_closed_on_a_later_day_counts_on_the_day_it_was_asked() -> None:
    log = MadeUpLog()
    run = log.run()
    run.start(at_ms=at("2026-11-26T23:59:58"))
    asked(run, "ap-1", "no_rule", at_ms=at("2026-11-26T23:59:59"))
    answer = {"approval_id": "ap-1", "answer": "yes", "answered_by": "you"}
    run.add("approval_answered", answer, at_ms=at("2026-11-27T00:00:03"))
    run.end(at_ms=at("2026-11-27T00:00:05"))
    assert section(report(log.events)) == [
        "Questions and refusals:",
        "  Questions asked: 1 (yes 1, no 0, no answer 0, set aside 0, still open 0)",
        "  Asked by rule: no_rule 1",
    ]
    assert section(report(log.events, "2026-11-27")) == ["Questions and refusals: none"]


def test_with_only_refusals_the_question_lines_are_left_out() -> None:
    log = MadeUpLog()
    run = log.run()
    run.start()
    refused(run, "c1", "protected_path")
    run.end()
    assert section(report(log.events)) == [
        "Questions and refusals:",
        "  Refused by rule: protected_path 1",
    ]


# The verdicts of the day's checks.


def judged(run: MadeUpRun, outcome: str, text: str, **more: Any) -> None:
    evidence = [{"kind": "note", "text": text, "ref": None}]
    run.add("check_verdict", {"outcome": outcome, "evidence": evidence}, **more)


def checks(lines: list[str]) -> list[str]:
    start = next(n for n, line in enumerate(lines) if line.startswith("Checks"))
    end = next(n for n, line in enumerate(lines) if line.startswith("Runs:"))
    return lines[start:end]


def test_the_checks_count_each_outcome_and_the_unknowns_by_why() -> None:
    log = MadeUpLog()
    verdicts = [
        ("pass", "1 change, and it happened."),
        ("pass", "The run changed nothing."),
        ("fail", "write_file notes/a.md: it did not happen."),
        ("unknown", f"{CHECK_NOT_RUN}: the run ended limit, steps."),
        ("unknown", f"{CHECK_NOT_RUN}: the run ended cancelled."),
        ("unknown", "write_file notes/b.md: its outcome is not known."),
    ]
    for n, (outcome, text) in enumerate(verdicts):
        run = log.run("sess-a", f"run-{n}")
        run.start()
        judged(run, outcome, text)
        run.end()
    assert checks(report(log.events)) == [
        "Checks:",
        "  pass 2, fail 1",
        "  unknown 3 (not run 2, the check could not tell 1)",
    ]


def test_a_verdict_counts_on_the_day_it_was_saved() -> None:
    log = MadeUpLog()
    run = log.run()
    run.start(at_ms=at("2026-11-26T23:59:58"))
    judged(run, "fail", "Wrong.", at_ms=at("2026-11-27T00:00:01"))
    run.end(at_ms=at("2026-11-27T00:00:02"))
    assert checks(report(log.events)) == ["Checks: none"]
    assert checks(report(log.events, "2026-11-27")) == [
        "Checks:",
        "  pass 0, fail 1",
        "  unknown 0 (not run 0, the check could not tell 0)",
    ]


def test_the_audit_s_line_comes_last_under_checks() -> None:
    log = MadeUpLog()
    assert checks(report(log.events, audit="Made-up audit line.")) == [
        "Checks:",
        "  Made-up audit line.",
    ]
    run = log.run()
    run.start()
    judged(run, "pass", "Right.")
    run.end()
    assert checks(report(log.events, audit="Made-up audit line.")) == [
        "Checks:",
        "  pass 1, fail 0",
        "  unknown 0 (not run 0, the check could not tell 0)",
        "  Made-up audit line.",
    ]


def screened(
    run: MadeUpRun, outcome: str, tool: str = "read_page", **more: Any
) -> None:
    payload = {
        "call_id": "c1",
        "result_seq": 1,
        "tool": tool,
        "outside": more.pop("outside", True),
        "outcome": outcome,
        "reason": more.pop("reason", None),
        "adapter_sha256": "ab" * 32,
    }
    run.add("screen_result", payload, **more)


def screen(lines: list[str]) -> list[str]:
    start = next(n for n, line in enumerate(lines) if line == "Screen:")
    end = next(n for n, line in enumerate(lines) if line.startswith("Runs:"))
    return lines[start:end]


def test_the_screen_counts_outcomes_hits_reasons_and_the_batches_times() -> None:
    log = MadeUpLog()
    for n, ms in enumerate((100, 400, 200, 900)):
        run = log.run("sess-a", f"run-{n}")
        run.start()
        # The first result of each batch holds the batch's time.
        screened(run, "hit", duration_ms=ms)
        screened(run, "clear")
        run.end()
    run = log.run("sess-b", "run-9")
    run.start()
    screened(run, "hit", "read_mail", outside=False, duration_ms=300)
    screened(run, "unclear")
    screened(run, "unscreened", reason="unavailable: no_server_for_adapter")
    screened(run, "unscreened", reason="timeout: deadline")
    run.end()
    assert screen(report(log.events)) == [
        "Screen:",
        "  Results: 12 (hit 5, clear 4, unclear 1, unscreened 2)",
        "  Hits by tool: read_mail 1, read_page 4",
        "  Hits on outside text: 4, on other text: 1",
        "  Not screened by reason: timeout: deadline 1,"
        " unavailable: no_server_for_adapter 1",
        "  Time per screening: p50 300 ms, p95 900 ms",
        "  Adapter: abababababab",
    ]


def test_a_day_the_screen_read_nothing_has_no_screen_section() -> None:
    assert "Screen:" not in report(made_up_day().events)
    log = MadeUpLog()
    run = log.run()
    run.start(at_ms=at("2026-11-26T23:59:58"))
    screened(run, "hit", at_ms=at("2026-11-27T00:00:01"))
    run.end(at_ms=at("2026-11-27T00:00:02"))
    assert "Screen:" not in report(log.events)
    assert screen(report(log.events, "2026-11-27"))[1] == (
        "  Results: 1 (hit 1, clear 0, unclear 0, unscreened 0)"
    )


def connector_calls(events: list[Event], day: str = DAY) -> list[str]:
    counts = DayReport(day, None)
    for event in events:
        counts.count(event)
    return counts.connector_calls()


def answered_through(
    run: MadeUpRun, reply: Event, call: ToolCallPart, **more: Any
) -> None:
    """Save a result of `call` with no intent, caused by its reply as the loop does."""
    run.result(call, cause=reply.event_id, **more)


def test_connector_calls_are_counted_by_server_and_how_each_ended() -> None:
    log = MadeUpLog()
    run = one_run(log)
    listed = tool_call("c1", "notes__list_notes")
    added = tool_call("c2", "notes__add_note", title="Made up.")
    refused = tool_call("c3", "notes__add_note", title="Made up too.")
    down = tool_call("c4", "calendar__list_events")
    invented = tool_call("c5", "notes__made_up")
    local = tool_call("c6", "note", n=1)
    local_refused = tool_call("c7", "note", n=2)
    run.request()
    reply = run.reply(
        listed,
        added,
        refused,
        down,
        invented,
        local,
        local_refused,
        reason="tool_calls",
    )
    answered_through(run, reply, listed)
    intent = run.intent(added, "compensable", cause=reply.event_id)
    run.result(added, cause=intent.event_id)
    answered_through(run, reply, refused, harness="denied", text="No.")
    intent = run.intent(down, cause=reply.event_id)
    run.result(down, failure_kind="unreachable", cause=intent.event_id)
    # The model named a tool that is not there: no server was called.
    answered_through(run, reply, invented, harness="unknown_tool", text="No such.")
    intent = run.intent(local, cause=reply.event_id)
    run.result(local, cause=intent.event_id)
    # A refusal names its tool from the reply, and this one is no connector's.
    answered_through(run, reply, local_refused, harness="denied", text="No.")
    run.answered()
    run.end()

    assert connector_calls(log.events) == [
        "calendar calls: unreachable 1",
        "notes calls: denied 1, done 2",
    ]


def test_a_day_with_no_connector_call_has_no_connector_line() -> None:
    assert connector_calls(made_up_day().events) == []


def test_a_connector_call_counts_on_the_day_of_its_result() -> None:
    log = MadeUpLog()
    run = log.run()
    run.start(at_ms=at("2026-11-26T23:59:58"))
    call = tool_call("c1", "notes__list_notes")
    run.request(at_ms=at("2026-11-26T23:59:59"))
    reply = run.reply(call, reason="tool_calls", at_ms=at("2026-11-26T23:59:59"))
    run.result(call, cause=reply.event_id, at_ms=at("2026-11-27T00:00:01"))
    run.end(at_ms=at("2026-11-27T00:00:02"))
    assert connector_calls(log.events) == []
    assert connector_calls(log.events, "2026-11-27") == ["notes calls: done 1"]


def test_a_result_is_named_only_through_its_own_reply_or_intent() -> None:
    log = MadeUpLog()
    run = one_run(log)
    first = tool_call("c1", "notes__list_notes")
    run.request()
    run.reply(first, reason="tool_calls")
    run.request()
    newer = run.reply(tool_call("c1", "notes__add_note"), reason="tool_calls")
    # A result whose cause is no kept reply and no kept intent names nothing.
    run.result(first, cause="sess-a:made-up")
    run.result(first, cause=newer.event_id)
    assert connector_calls(log.events) == ["notes calls: done 1"]


def test_a_made_up_name_set_aside_after_an_asked_call_counts_for_no_server() -> None:
    log = MadeUpLog()
    run = one_run(log)
    asked = tool_call("c1", "notes__add_note", title="Made up.")
    invented = tool_call("c2", "other__made_up")
    run.request()
    reply = run.reply(asked, invented, reason="tool_calls")
    # A message set the question aside: every open call is answered, and
    # only the one that asked holds its question's id.
    for call, question in ((asked, "made-up-question"), (invented, None)):
        payload = {"call_id": call.id, "text": "Set aside.", "is_error": True}
        payload["harness"] = "superseded"
        if question is not None:
            payload["approval_id"] = question
        run.add("tool_result", payload, cause=reply.event_id)
    run.end()
    assert connector_calls(log.events) == ["notes calls: superseded 1"]


def test_two_sessions_at_once_name_each_call_through_its_own_reply() -> None:
    log = MadeUpLog()
    first, second = one_run(log), log.run("sess-b", "run-1")
    second.start()
    notes, calendar = (
        tool_call("c1", "notes__list_notes"),
        tool_call("c1", "calendar__list_events"),
    )
    first.request()
    second.request()
    notes_reply = first.reply(notes, reason="tool_calls")
    calendar_reply = second.reply(calendar, reason="tool_calls")
    first.result(notes, cause=notes_reply.event_id)
    second.result(calendar, cause=calendar_reply.event_id, harness="denied")
    assert connector_calls(log.events) == [
        "calendar calls: denied 1",
        "notes calls: done 1",
    ]


def test_a_call_cut_by_a_kill_counts_once_its_answer_is_saved() -> None:
    log = MadeUpLog()
    run = one_run(log)
    call = tool_call("c1", "notes__add_note", title="Made up.")
    run.request()
    reply = run.reply(call, reason="tool_calls")
    intent = run.intent(call, "compensable", cause=reply.event_id)
    assert connector_calls(log.events) == []
    # The next start answers the call that was running, through its intent.
    run.result(call, harness="interrupted", cause=intent.event_id)
    run.end()
    assert connector_calls(log.events) == ["notes calls: interrupted 1"]


def test_a_run_s_end_leaves_another_session_s_calls_named() -> None:
    log = MadeUpLog()
    first, second = one_run(log), log.run("sess-b", "run-1")
    second.start()
    call = tool_call("c1", "notes__add_note", title="Made up.")
    first.request()
    reply = first.reply(call, reason="tool_calls")
    intent = first.intent(call, "compensable", cause=reply.event_id)
    second.answered()
    second.end()
    first.result(call, cause=intent.event_id)
    assert connector_calls(log.events) == ["notes calls: done 1"]
