"""`record.decisions`: the safety record, newest first, with the period's counts."""

from typing import Any

from lamplighter.app.link import LinkContext
from lamplighter.app.link.record_decisions import (
    BAD_CURSOR,
    BAD_LIMIT,
    BAD_TIME,
    record_decisions,
)
from lamplighter.core.event_types import (
    APPROVAL_EXPIRED,
    SCREEN_RESULT,
    TOOL_INTENT,
    TOOL_RESULT,
)
from lamplighter.ports import Event, Failure, ToolCallPart
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal
from tests.link.made_events import SESSION, Log, at
from tests.link.test_session_reads import run, saved

READ = ToolCallPart(id="call-1", name="read_file", arguments={"path": "notes.txt"})
EDIT = ToolCallPart(id="call-2", name="edit_file", arguments={"path": "notes.txt"})
SECRET = ToolCallPart(id="call-3", name="read_file", arguments={"path": ".env"})
OTHER = "o" * 64


def _intent(log: Log, call: ToolCallPart) -> Event:
    payload: JsonObject = {
        "call_id": call.id,
        "name": call.name,
        "action_class": "read",
        "outward": False,
        "seen_by_others": False,
        "decision": "allow",
        "rule_id": "allow_reads",
    }
    return log.in_run(TOOL_INTENT, payload)


def _result(log: Log, call: ToolCallPart, **more: JsonValue) -> Event:
    payload: JsonObject = {
        "call_id": call.id,
        "text": "Made-up output.",
        "is_error": False,
    }
    return log.in_run(TOOL_RESULT, {**payload, **more})


def _one_session() -> list[Event]:
    # A read allowed and flagged, an edit asked and never answered, a secret
    # denied, then the session's mode tightened.
    log = Log()
    started = [log.started(), log.run(), log.asked_model()]
    reply = log.replied(READ, EDIT, SECRET)
    return [
        *started,
        reply,
        _intent(log, READ),
        _result(log, READ, outside=True),
        log.in_run(SCREEN_RESULT, {"call_id": READ.id, "outcome": "hit"}),
        log.question(reply.seq, call_index=1, call_id=EDIT.id),
        log.in_run(APPROVAL_EXPIRED, {"approval_id": "q1"}),
        _result(
            log,
            SECRET,
            is_error=True,
            harness="denied",
            decision="deny",
            rule_id="deny_secrets",
            reason="It touches a made-up secret.",
        ),
        log.mode("ask", None),
    ]


def _other_session() -> list[Event]:
    # A later session, its read allowed at 09:01:4x.
    log = Log(session=OTHER)
    log.pos = 40
    started = [log.started(), log.run(), log.asked_model()]
    return [*started, log.replied(READ), _intent(log, READ)]


def _context() -> LinkContext:
    return saved(*_one_session(), *_other_session())


def _asked(
    context: LinkContext, **asked: Any
) -> records.RecordDecisionsReturns | Refusal | Failure:
    params = records.RecordDecisionsParams(**asked)
    return run(record_decisions(context, params))


def _found(context: LinkContext, **asked: Any) -> records.RecordDecisionsReturns:
    found = _asked(context, **asked)
    assert isinstance(found, records.RecordDecisionsReturns), found
    return found


def _what(row: records.DecisionRow) -> tuple[object, ...]:
    return (row.session[:1], row.tool, row.decision, row.rule, row.mode_to)


def test_every_decision_and_mode_change_is_a_row_newest_first() -> None:
    found = _found(_context())
    assert [_what(row) for row in found.rows] == [
        ("o", "read_file", "allow", "allow_reads", None),
        ("s", None, None, None, "ask"),
        ("s", "read_file", "deny", "deny_secrets", None),
        ("s", "edit_file", "ask", "ask_put", None),
        ("s", "read_file", "allow", "allow_reads", None),
    ]
    assert found.next is None


def test_a_row_says_what_the_detector_flagged_and_how_a_question_ended() -> None:
    rows = _found(_context()).rows
    read, edit = rows[4], rows[3]
    assert read.flagged and not edit.flagged
    assert (read.ending, edit.ending) == (None, "expired")
    assert edit.step is not None and edit.run == "run-1"
    assert edit.action_class == "reversible_write"


def test_a_mode_change_is_about_its_session_not_its_side_log() -> None:
    mode = _found(_context()).rows[1]
    assert (mode.session, mode.step, mode.run, mode.flagged) == (
        SESSION,
        None,
        None,
        False,
    )


def test_the_counts_are_the_whole_periods_by_rule_and_by_ending() -> None:
    found = _found(_context(), rule="deny_secrets")
    assert [row.rule for row in found.rows] == ["deny_secrets"]
    assert found.by_rule == {"allow_reads": 2, "ask_put": 1, "deny_secrets": 1}
    assert found.by_ending == {"expired": 1}


def test_a_period_keeps_only_its_rows_each_end_included() -> None:
    context = _context()
    first = _found(context, to=at(5))
    assert [row.rule for row in first.rows] == ["allow_reads"]
    assert first.by_rule == {"allow_reads": 1}
    later = _found(context, **{"from_": at(45)})
    assert [_what(row) for row in later.rows] == [
        ("o", "read_file", "allow", "allow_reads", None)
    ]
    assert later.by_ending == {}


def test_pages_follow_one_another_with_no_row_twice() -> None:
    context = _context()
    seen: list[records.DecisionRow] = []
    cursor = None
    for _ in range(5):
        page = _found(context, limit=2, cursor=cursor)
        seen.extend(page.rows)
        cursor = page.next
        if cursor is None:
            break
    assert seen == list(_found(context).rows)


def test_a_bad_limit_time_or_cursor_is_a_bad_request() -> None:
    context = _context()
    cases: list[tuple[dict[str, Any], str]] = [
        ({"limit": 0}, BAD_LIMIT),
        ({"from_": "2026-12-01T09:00:00Z"}, BAD_TIME.format(name="from")),
        ({"to": "yesterday"}, BAD_TIME.format(name="to")),
        ({"cursor": "made-up"}, BAD_CURSOR),
        ({"cursor": f"{at(3)}|"}, BAD_CURSOR),
    ]
    for asked, message in cases:
        found = _asked(context, **asked)
        assert isinstance(found, Refusal), asked
        assert (found.reason, found.message.text) == ("bad_request", message)


def test_a_call_the_run_never_reached_is_no_row() -> None:
    log = Log()
    started = [log.started(), log.run(), log.asked_model(), log.replied(READ)]
    skipped = _result(log, READ, is_error=True, harness="not_run")
    found = _found(saved(*started, skipped))
    assert found.rows == () and found.by_rule == {}


def test_a_mode_changed_after_the_sessions_last_event_is_in_the_period() -> None:
    # The session's own stream ends at 09:00:04; its side log is written later.
    log = Log()
    events = [log.started(), log.run(), log.asked_model(), log.replied(READ)]
    log.pos = 50
    found = _found(saved(*events, log.mode("read_only", None)), **{"from_": at(30)})
    assert [row.mode_to for row in found.rows] == ["read_only"]
