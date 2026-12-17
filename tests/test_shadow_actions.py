"""The actions a candidate's shadow runs wanted, as its screen lists them."""

import asyncio
import dataclasses
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.app.bench_settings import load_bench_settings
from lamplighter.app.candidate_screen import MOST_ARGUMENTS, NO_SHADOW_REPORT
from lamplighter.app.main import BENCH, bench_parts, loop_parts
from lamplighter.core import WantedAction, wanted_actions
from lamplighter.core.policy import Rule
from lamplighter.ports import Event, Failure, JsonValue, ReportRow, ToolCallPart
from tests.question_kit import Scene, acted, asks, put, scene_of, send, with_rules
from tests.rollout_kit import gate_passed, in_share, report, withdrawn
from tests.run_history import SESSION
from tests.test_loop_promote import ready
from tests.test_loop_propose import REVISION, VERSION
from tests.test_loop_revert import Back
from tests.test_loop_try import NeverRead
from tests.test_shadow_run import note, rehearsed
from tests.test_trace_commands import saved, settings

PUT = {"name": "notes", "text": "made-up"}


def rehearsal(*calls: ToolCallPart) -> tuple[Event, ...]:
    """The log of a rehearsal whose model made these calls in one reply."""
    scene = scene_of(asks(*calls))
    return acted(scene, rehearsed)


def asked_no() -> tuple[Event, ...]:
    """The log of a rehearsal whose read a rule asks about, answered no at once."""
    scene = scene_of(asks(note()))
    asking = dataclasses.replace(
        with_rules(Rule("ask_note", "ask", tool="note")), kind="shadow"
    )

    async def body(scene: Scene) -> None:
        await rehearsed(scene, asking)

    return acted(scene, body)


def test_a_rehearsal_s_skipped_changes_and_sends_are_wanted() -> None:
    events = rehearsal(put("notes", "made-up"), send("notes: made-up"))
    assert wanted_actions(events) == (
        WantedAction("put", PUT, "skipped"),
        WantedAction("send", {"q": "notes: made-up"}, "skipped"),
    )


def test_a_read_a_rehearsal_answered_no_is_wanted() -> None:
    assert wanted_actions(asked_no()) == (
        WantedAction("note", {"n": 1}, "answered no"),
    )


def test_a_read_that_ran_or_a_no_that_is_not_the_rehearsal_s_is_not() -> None:
    assert wanted_actions(rehearsal(note())) == ()
    # The same no, answered by someone else, is not the rehearsal's.
    events = tuple(
        dataclasses.replace(event, payload={**event.payload, "answered_by": "you"})
        if event.type == "approval_answered"
        else event
        for event in asked_no()
    )
    assert wanted_actions(events) == ()


def test_a_call_whose_reply_is_not_in_the_log_is_still_listed() -> None:
    events = tuple(
        event
        for event in rehearsal(put("notes", "made-up"))
        if event.type != "model_response"
    )
    assert wanted_actions(events) == (WantedAction("an unknown tool", None, "skipped"),)


def test_an_id_used_again_in_a_later_reply_names_that_reply_s_call() -> None:
    # An id is unique only in its reply: a server may give `c0` each time.
    scene = scene_of(
        asks(put("notes", "made-up", call_id="c0")),
        asks(send("notes: made-up", call_id="c0")),
    )
    assert wanted_actions(acted(scene, rehearsed)) == (
        WantedAction("put", PUT, "skipped"),
        WantedAction("send", {"q": "notes: made-up"}, "skipped"),
    )


# The screen of `loop show` and `loop promote`.


@pytest.fixture
def back(tmp_path: Path) -> Back:
    kit = Back(tmp_path)
    ready(kit)
    return kit


def shown(back: Back) -> list[str]:
    assert back.run("show", back.own.new[:8]) == 0, back.errors.getvalue()
    return back.lines()


def test_the_screen_lists_what_the_shadow_runs_wanted(back: Back) -> None:
    back.logs["session-1"] = rehearsal(put("notes", "made-up"))
    lines = shown(back)
    at = lines.index("Actions its shadow runs wanted and did not get:")
    assert lines[at + 1] == (
        '  put {"name":"notes","text":"made-up"}, skipped, in session session-1.'
    )
    # After the reports and before the last step.
    assert lines[at - 1].startswith("The share report: ")
    assert lines[at + 2].startswith("Its last step: ")


def test_a_shadow_that_wanted_nothing_says_so(back: Back) -> None:
    back.logs["session-1"] = rehearsal(note())
    assert "Actions its shadow runs wanted: none." in shown(back)


def test_a_rehearsal_no_longer_in_the_log_is_said(back: Back) -> None:
    lines = shown(back)
    at = lines.index("Actions its shadow runs wanted and did not get:")
    assert lines[at + 1] == "  Session session-1 is no longer in the log."


def test_every_rehearsal_is_read_and_no_real_run(tmp_path: Path) -> None:
    back = Back(tmp_path)
    own = back.own
    rows = in_share(own.new, own.old)
    shadow_report = rows[4]
    assert isinstance(shadow_report, ReportRow)
    runs = ("shadow-a", "real-a", "shadow-b", "real-b")
    body = dataclasses.replace(shadow_report.body, runs=runs)
    rows[4] = dataclasses.replace(shadow_report, body=body)
    back.add(*rows)
    back.logs["shadow-a"] = rehearsal(put("notes", "made-up"))
    back.logs["shadow-b"] = rehearsal(send("notes: made-up"))
    # A real run's log is never read, so its failure cannot hide the rest.
    for real in ("real-a", "real-b"):
        back.logs[real] = Failure("unavailable", "none", "Made-up.", "store")
    lines = shown(back)
    at = lines.index("Actions its shadow runs wanted and did not get:")
    assert lines[at + 1 : at + 3] == [
        '  put {"name":"notes","text":"made-up"}, skipped, in session shadow-a.',
        '  send {"q":"notes: made-up"}, skipped, in session shadow-b.',
    ]


def renamed(events: Sequence[Event], name: str) -> tuple[Event, ...]:
    """The events with every tool call of their replies given this name."""

    def call_named(part: JsonValue) -> JsonValue:
        if isinstance(part, dict) and part.get("kind") == "tool_call":
            return {**part, "name": name}
        return part

    found: list[Event] = []
    for event in events:
        message = event.payload.get("message")
        if event.type == "model_response" and isinstance(message, dict):
            parts = message.get("parts")
            assert isinstance(parts, list)
            payload = {
                **event.payload,
                "message": {**message, "parts": [call_named(p) for p in parts]},
            }
            event = dataclasses.replace(event, payload=payload)
        found.append(event)
    return tuple(found)


def test_a_tool_s_odd_name_is_escaped_too(back: Back) -> None:
    back.logs["session-1"] = renamed(rehearsal(put("notes", "made-up")), "p\x1bt")
    assert (
        '  p\\x1bt {"name":"notes","text":"made-up"}, skipped, in session session-1.'
        in shown(back)
    )


def test_a_call_whose_reply_is_gone_is_listed_on_the_screen(back: Back) -> None:
    back.logs["session-1"] = tuple(
        event
        for event in rehearsal(put("notes", "made-up"))
        if event.type != "model_response"
    )
    assert (
        "  an unknown tool, its arguments not in the log, skipped, in session"
        " session-1." in shown(back)
    )


def test_a_log_that_cannot_be_read_is_said(back: Back) -> None:
    back.logs["session-1"] = Failure("unavailable", "none", "Made-up.", "store")
    assert "The actions its shadow runs wanted could not be read: Made-up." in (
        shown(back)
    )


def test_long_arguments_are_cut_and_odd_letters_escaped(back: Back) -> None:
    back.logs["session-1"] = rehearsal(put("notes", "\x1b[2J" + "a" * 400))
    (line,) = [line for line in shown(back) if line.startswith("  put ")]
    # JSON writes the escape as \u001b, and its backslash is escaped in turn.
    # The count is of the arguments as JSON, before that escape.
    start = '{"name":"notes","text":"\\\\u001b[2J'
    kept = start + "a" * (MOST_ARGUMENTS - len(start))
    assert line == (
        f"  put {kept}... (cut from 435 characters), skipped, in session session-1."
    )


def test_only_the_latest_gate_s_shadow_report_is_read(tmp_path: Path) -> None:
    back = Back(tmp_path)
    own = back.own
    rows = in_share(own.new, own.old)
    back.add(*rows[:5])  # Up to its shadow report.
    back.logs["session-1"] = rehearsal(put("notes", "made-up"))
    back.add(withdrawn(own.new), gate_passed(own.new, own.old, revision="9" * 40))
    lines = shown(back)
    assert not any(line.startswith("Actions") for line in lines)
    assert NO_SHADOW_REPORT in lines


def test_a_share_report_s_runs_are_not_read(tmp_path: Path) -> None:
    back = Back(tmp_path)
    own = back.own
    share = report(own.new, "share")
    body = dataclasses.replace(share.body, runs=("session-2",))
    back.add(*in_share(own.new, own.old), dataclasses.replace(share, body=body))
    back.logs["session-1"] = rehearsal(note())
    back.logs["session-2"] = rehearsal(put("notes", "made-up"))
    assert "Actions its shadow runs wanted: none." in shown(back)


def test_the_screen_before_a_shadow_report_says_none_is_listed(
    tmp_path: Path,
) -> None:
    back = Back(tmp_path)
    own = back.own
    back.add(*in_share(own.new, own.old)[:4])  # In shadow, with no report yet.
    back.logs["session-1"] = rehearsal(put("notes", "made-up"))
    lines = shown(back)
    assert not any(line.startswith("Actions") for line in lines)
    assert lines[-2:] == [
        NO_SHADOW_REPORT,
        "Its last step: shadow, at 2026-11-29T10:00:00.000Z.",
    ]


def test_a_candidate_not_past_the_gate_has_no_such_line(tmp_path: Path) -> None:
    back = Back(tmp_path)
    own = back.own
    back.add(*in_share(own.new, own.old)[:2])
    assert NO_SHADOW_REPORT not in shown(back)


def test_the_loop_reads_the_store_s_log_beside_the_service(tmp_path: Path) -> None:
    bench = load_bench_settings(BENCH / "bench.toml", tmp_path / "home")
    assert not isinstance(bench, Failure)
    parts = loop_parts(
        Path(settings(tmp_path)), bench_parts(bench, VERSION, NeverRead()), REVISION
    )

    async def read() -> Sequence[Event] | Failure:
        return await parts.read_log(SESSION)

    missing = asyncio.run(read())
    assert isinstance(missing, Failure)
    assert missing.message == f"There is no store at {tmp_path / 'store' / 'state.db'}."
    events = rehearsal(put("notes", "made-up"))
    saved(tmp_path, list(events))
    found = asyncio.run(read())
    assert not isinstance(found, Failure)
    assert [event.payload for event in found] == [event.payload for event in events]
    assert wanted_actions(found) == (WantedAction("put", PUT, "skipped"),)
