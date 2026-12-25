"""A repair's model reads only its own run, the last reply and the evidence."""

import asyncio
import dataclasses
import json

import pytest

from lamplighter.adapters import FakeCheck, HeldCheck, ScriptedReply
from lamplighter.core import harness_texts, run_turn
from lamplighter.core.check_step import verdict_payload
from lamplighter.core.context_build import build_with, rules_in_force
from lamplighter.core.context_plan import Compact
from lamplighter.core.job_runs import Repair, job_inbound, repair_inbound, settle
from lamplighter.core.repair_context import repair_shown, shown_events
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import (
    CheckVerdict,
    Evidence,
    Failure,
    ModelRequest,
    NewEvent,
    TextPart,
    ToolResultPart,
)
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest
from tests.planned import planned
from tests.run_history import CONTEXT, SESSION, History, call
from tests.summary_log import log_lines, texts_from
from tests.test_context_build import FRONT, LIMIT, MODEL
from tests.test_context_plan import TOO_LARGE, given
from tests.test_repairs import (
    REPAIRING,
    ROW,
    SCRIPT_HASH,
    TIDY,
    events_of,
    of_type,
    said,
    turn,
)
from tests.waiting_clock import JumpingClock

NOTHING_DONE = "Already done by the earlier attempts, and still in place:\nNothing."
EVIDENCE = ("Only 9 of 12 headings.", "notes/release.md was written.")
HELD = "First try.\n\n[Check failed, notes-tidy: made up.]"
# A result long enough that a trim would stub it.
LONG = "Waited. " * 100


def repaired(*results: str) -> History:
    """A job's attempt whose check failed, and the open repair run after it.

    The attempt calls `wait` once for each of `results`, before its reply.
    """
    history = History(SESSION).start("Brief zero.", trigger="job")
    for result in results:
        made = call("call_a")
        history.request()
        history.reply(made, reason="tool_calls")
        history.ran(made, result)
    history.request()
    history.reply(TextPart("First try."))
    verdict = CheckVerdict(
        outcome="fail",
        strength="necessary_only",
        measured="none",
        evidence=tuple(Evidence("note", text) for text in EVIDENCE),
        check_id=TIDY.name,
        check_hash=TIDY.hash,
        tainted=False,
    )
    judged = history.add("check_verdict", verdict_payload(verdict, 0, None))
    history.ready(HELD, held=True, repair=True)
    own(history, "First try.")
    history.end()
    history.start("[Repair 1 of 2.]\nBrief.", "m2", "run-2", trigger="repair")
    repair = {"attempt": 1, "verdict_seq": judged.seq}
    first = history.events[-1]
    history.events[-1] = dataclasses.replace(
        first, payload={**first.payload, "repair": repair}
    )
    return history


def own(history: History, text: str) -> None:
    """Give the last `reply_ready` its own text, apart from what is shown under it."""
    ready = history.events[-1]
    payload = {**ready.payload, "own_text": text}
    history.events[-1] = dataclasses.replace(ready, payload=payload)


def wrapped(text: str) -> str:
    return json.dumps({"from": "check", "outside_text": text}, ensure_ascii=False)


def test_a_repair_is_told_the_held_reply_and_each_line_of_evidence() -> None:
    history = repaired()
    shown = repair_shown(history.events)
    assert shown is not None
    assert (shown.start, shown.first_message) == (
        history.events[-2].seq,
        history.events[-1].seq,
    )
    assert shown.check_message == wrapped(
        # The reply's own text, without the footer under it.
        "The last attempt's reply:\nFirst try.\n\nThe check's evidence:\n"
        "Only 9 of 12 headings.\nnotes/release.md was written.\n\n"
        f"{NOTHING_DONE}"
    )
    assert shown.evidence == (
        f"{harness_texts.PINNED_EVIDENCE_LINE}\n"
        + wrapped(
            f"Only 9 of 12 headings.\nnotes/release.md was written.\n\n{NOTHING_DONE}"
        )
    )


def test_only_an_open_repair_run_is_shown_anything() -> None:
    history = repaired()
    attempt = [e for e in history.events if e.run_id != "run-2"]
    assert repair_shown(attempt) is None
    history.answered()
    history.end()
    assert repair_shown(history.events) is None
    # A run of yours after the repair is no repair.
    history.start("And this.", "m3", "run-3")
    assert repair_shown(history.events) is None


def test_a_repair_that_names_no_saved_verdict_is_a_broken_log() -> None:
    history = repaired()
    first = history.events[-1]
    repair = {"attempt": 1, "verdict_seq": 2}
    history.events[-1] = dataclasses.replace(
        first, payload={**first.payload, "repair": repair}
    )
    with pytest.raises(ValueError, match="no saved verdict"):
        repair_shown(history.events)


def test_after_a_compaction_the_evidence_is_pinned_and_the_attempt_is_not() -> None:
    history = repaired()
    history.request()
    cut = history.reply(TextPart("Looked again.")).seq
    history.summarized(cut, TextPart("Looked once more."))
    shown = repair_shown(history.events)
    assert shown is not None
    seen = [e for e in history.events if e.seq >= shown.start]
    rules = dataclasses.replace(rules_in_force(seen), repair=shown)
    built = build_with(seen, FRONT, CONTEXT, MODEL, LIMIT, rules)
    assert not isinstance(built, Failure), built
    first = built.messages[0].parts[0]
    assert isinstance(first, TextPart)
    # The summary stands in for the check's message, and the evidence stays.
    assert first.text.endswith(f"\n{shown.evidence}")
    assert "<user_message>[Repair 1 of 2.]\nBrief.</user_message>" in first.text
    # The summary is of outside text: the check's message was below its cut.
    summary = json.dumps({"from": "summary", "outside_text": "Looked once more."})
    assert f"<summary>\n{summary}\n</summary>" in first.text


def test_a_repair_s_first_message_marks_the_session_tainted() -> None:
    history = repaired()
    attempt = view_of([e for e in history.events if e.run_id != "run-2"])
    assert isinstance(attempt, RunView) and not attempt.tainted
    made = view_of(history.events)
    assert isinstance(made, RunView) and made.tainted
    (brief, repair) = [e for e in history.events if e.type == "user_message"]
    assert not holds_outside_text(brief)
    assert holds_outside_text(repair)


def recording() -> tuple[list[ModelRequest], ModelByRequest, JumpingClock]:
    asked: list[ModelRequest] = []
    replies = iter((said("First try."), said("Second try.")))

    def choose(request: ModelRequest) -> ScriptedReply:
        asked.append(request)
        return next(replies)

    clock = JumpingClock()
    return asked, ModelByRequest(choose, clock), clock


def test_a_repair_s_model_reads_only_its_brief_and_the_check_s_message() -> None:
    asked, model, clock = recording()
    loop = in_memory(model, clock)
    check = FakeCheck(
        {
            TIDY.name: HeldCheck(
                SCRIPT_HASH, {"First try.": "fail", "Second try.": "pass"}
            )
        }
    )
    asyncio.run(loop.inbox.accept(job_inbound(ROW, None)))
    turn(loop, check)
    found = settle(ROW, events_of(loop), ())
    assert isinstance(found, Repair)
    asyncio.run(loop.inbox.accept(repair_inbound(ROW, found)))
    turn(loop, check)
    (_, repair_request) = asked
    (only,) = repair_request.messages
    brief, told = only.parts
    assert isinstance(brief, TextPart) and isinstance(told, TextPart)
    assert brief.text == repair_inbound(ROW, found).text
    # The held reply is told as the model wrote it, without its footer.
    (ready,) = [e for e in of_type(loop, "reply_ready") if e.payload["held"]]
    assert ready.payload["text"] != "First try."
    (verdict, _) = of_type(loop, "check_verdict")
    items = verdict.payload["evidence"]
    assert isinstance(items, list)
    lines = [str(item["text"]) for item in items if isinstance(item, dict)]
    assert told.text == wrapped(
        "\n".join(
            (
                "The last attempt's reply:",
                "First try.",
                "",
                "The check's evidence:",
                *lines,
                "",
                NOTHING_DONE,
            )
        )
    )


def test_a_repair_whose_verdict_is_missing_stops_with_a_fatal_failure() -> None:
    asked, model, clock = recording()
    loop = in_memory(model, clock)
    check = FakeCheck({TIDY.name: HeldCheck(SCRIPT_HASH, {"First try.": "fail"})})
    asyncio.run(loop.inbox.accept(job_inbound(ROW, None)))
    turn(loop, check)
    asyncio.run(loop.inbox.accept(repair_inbound(ROW, Repair(1, 999))))
    deps = dataclasses.replace(loop.deps, check=check)
    failed = asyncio.run(run_turn(SESSION, REPAIRING, deps))
    assert isinstance(failed, Failure) and failed.kind == "fatal", failed
    assert len(asked) == 1


def test_a_repair_s_summary_request_shows_the_check_s_message() -> None:
    history = repaired()
    history.request()
    history.reply(TextPart("Looked."))
    history.request()
    history.reply(error=TOO_LARGE)
    shown = repair_shown(history.events)
    assert shown is not None
    seen = [e for e in history.events if e.seq >= shown.start]
    plan = planned(seen, dataclasses.replace(given(), repair=shown))
    assert isinstance(plan, Compact), plan
    assert shown.check_message in texts_from(log_lines(plan.request.messages), "user")


def test_a_second_repair_is_told_the_reply_of_the_attempt_it_repairs() -> None:
    history = repaired()
    history.request()
    history.reply(TextPart("Second try."))
    verdict = CheckVerdict(
        outcome="fail",
        strength="necessary_only",
        measured="none",
        evidence=(Evidence("note", "Still 11 of 12."),),
        check_id=TIDY.name,
        check_hash=TIDY.hash,
        tainted=False,
    )
    judged = history.add("check_verdict", verdict_payload(verdict, 1, None))
    # Its text holds the report of the attempt before it, which it is not told.
    report = "Second try.\n\n[Earlier attempts of this job:]\n[First attempt: fail.]"
    history.ready(report, held=True, repair=True)
    own(history, "Second try.")
    history.end()
    history.start("[Repair 2 of 2.]\nBrief.", "m3", "run-3", trigger="repair")
    first = history.events[-1]
    repair = {"attempt": 2, "verdict_seq": judged.seq}
    history.events[-1] = dataclasses.replace(
        first, payload={**first.payload, "repair": repair}
    )
    shown = repair_shown(history.events)
    assert shown is not None
    assert shown.check_message == wrapped(
        "The last attempt's reply:\nSecond try.\n\nThe check's evidence:\n"
        f"Still 11 of 12.\n\n{NOTHING_DONE}"
    )


def test_a_second_repair_is_told_what_each_attempt_before_it_changed() -> None:
    history = History(SESSION)
    verdicts: list[int] = []
    for attempt, trigger in enumerate(("job", "repair")):
        history.start(
            "Brief.", f"m{attempt}", f"run-{attempt}", trigger=trigger, attempt=attempt
        )
        made = call("call_a", "made_up_draft", subject=f"Try {attempt}")
        history.step_with(made)
        history.intent(made, "write")
        history.result(made)
        verdicts.append(history.checked(attempt).seq)
        history.ready("Done.", held=True, repair=True)
        history.end()
    # A run of yours in between is no attempt, so what it changed is not told.
    history.start("And this.", "mine", "run-mine")
    mine = call("call_a", "made_up_draft", subject="Mine")
    history.step_with(mine)
    history.intent(mine, "write")
    history.result(mine)
    history.end()
    history.start("Brief.", "m2", "run-2", trigger="repair", attempt=2)
    first = history.events[-1]
    repair = {"attempt": 2, "verdict_seq": verdicts[-1]}
    history.events[-1] = dataclasses.replace(
        first, payload={**first.payload, "repair": repair}
    )
    shown = repair_shown(history.events)
    assert shown is not None
    done = "\n".join(
        (
            "",
            "Already done by the earlier attempts, and still in place:",
            '- made_up_draft {"subject": "Try 0"}',
            '- made_up_draft {"subject": "Try 1"}',
        )
    )
    for told in (shown.check_message, shown.evidence.splitlines()[1]):
        assert json.loads(told)["outside_text"].endswith(done)


def test_a_later_run_reads_the_attempts_past_a_repair_s_reductions() -> None:
    history = repaired(LONG)
    history.request()
    cut = history.reply(TextPart("Looked again.")).seq
    history.summarized(cut, TextPart("Looked once more."))
    history.trimmed(cut)
    history.ready("Second try.")
    history.end()
    # You attach to the job's session afterwards and ask more.
    history.start("And this?", "m3", "run-3")
    assert repair_shown(history.events) is None
    seen = shown_events(history.events, None)
    built = build_with(seen, FRONT, CONTEXT, MODEL, LIMIT, rules_in_force(seen))
    assert not isinstance(built, Failure), built
    replies = [m.parts for m in built.messages if m.role == "assistant"]
    assert (TextPart("First try."),) in replies
    # No summary of the repair's stands in for the attempt.
    assert built.messages[0].parts[0] == TextPart("Brief zero.")
    # The repair's trim stubbed no result of the attempt's.
    results = [
        part.text
        for m in built.messages
        for part in m.parts
        if isinstance(part, ToolResultPart)
    ]
    assert results == [LONG]


def sized(history: History, estimate: int) -> None:
    history.request()
    last = history.events[-1]
    history.events[-1] = dataclasses.replace(
        last, payload={**last.payload, "estimate": estimate}
    )


def test_a_repair_s_first_choice_is_not_sized_by_the_attempt() -> None:
    history = repaired()
    # The attempt's request held its whole history.
    (place,) = [n for n, e in enumerate(history.events) if e.type == "model_request"]
    asked = history.events[place]
    history.events[place] = dataclasses.replace(
        asked, payload={**asked.payload, "estimate": 90_000}
    )
    attempt = view_of(history.events[: place + 1])
    assert isinstance(attempt, RunView) and attempt.session_size == 90_000
    made = view_of(history.events)
    assert isinstance(made, RunView) and made.session_size is None
    sized(history, 500)
    made = view_of(history.events)
    assert isinstance(made, RunView) and made.session_size == 500
    # A later run is shown the whole log, which the repair's request did
    # not hold, so it is sized by the attempt's.
    history.ready("Second try.")
    history.end()
    history.start("And this?", "m3", "run-3")
    made = view_of(history.events)
    assert isinstance(made, RunView) and made.session_size == 90_000


def test_a_later_run_s_model_reads_the_attempt_a_repair_reduced() -> None:
    history = repaired(LONG)
    history.request()
    cut = history.reply(TextPart("Looked again.")).seq
    history.summarized(cut, TextPart("Looked once more."))
    history.trimmed(cut)
    history.ready("Second try.")
    history.end()
    history.start("And this?", "m3", "run-3")
    asked: list[ModelRequest] = []

    def choose(request: ModelRequest) -> ScriptedReply:
        asked.append(request)
        return said("Answered.")

    clock = JumpingClock()
    loop = in_memory(ModelByRequest(choose, clock), clock)
    saved = tuple(
        NewEvent(
            type=e.type,
            v=e.v,
            payload=e.payload,
            at=e.at,
            run_id=e.run_id,
            step=e.step,
            duration_ms=e.duration_ms,
            cause=e.cause,
            # The log works out every other id from the event's place.
            event_id=e.event_id if e.type == "user_message" else None,
        )
        for e in history.events
    )
    assert asyncio.run(loop.log.append(SESSION, saved, 0)) == len(saved)
    turn(loop, FakeCheck({}))
    (request,) = asked
    shown = [part for m in request.messages for part in m.parts]
    assert TextPart("First try.") in shown
    assert any(isinstance(p, ToolResultPart) and p.text == LONG for p in shown)
