"""The Mac's checker over the checker's clean made-up run, and over runs breaking it.

On the Mac the script sees only the lines the owner link took and the
replies and notices it brought, each with its row's id. The made-up run's
lines are typed on the Mac, as the link saves them.
"""

import dataclasses
from collections.abc import Sequence
from typing import Any

import pytest

from lamplighter.ports import Event, Outbound, event_id_for, out_id_for
from scripts.trial.link_client import Talk
from scripts.trial.mac_checker import mac_problems
from tests.invariants import Saved, problems
from tests.kill_kit import changes_wrong, ledger_wrong
from tests.test_invariants import BREAKS, EXPECTED, REPLY_SEQ, SESSION, clean
from tests.typed_on_the_mac import typed_on_the_mac

GIVEN = ["m1", "m2"]
REPLY_OUT = out_id_for(SESSION, REPLY_SEQ)
NEVER_SHOWN = f"the sent reply {REPLY_OUT} was never noted"
NO_ROW = "a reply was noted that is in no outbox row"
# The rules that read only the store and the shown texts, which the Mac
# runs as the simulation does.
WHOLE_RULES = {
    "runs_end_once",
    "log_whole",
    "saves_once",
    "outward_asked",
    "config_named",
    "questions_close",
    "held",
    "chains_whole",
    "jobs_never_ask",
    "undos_end",
    "wakes_once",
}


def _talks(given: list[str], noted: Sequence[Outbound]) -> list[Talk]:
    return [Talk(SESSION, given, list(noted))]


def _clean() -> tuple[Saved, list[Outbound]]:
    saved, seen = clean()
    return typed_on_the_mac(saved), list(seen.shown)


def _reply_row_as(saved: Saved, state: str | None) -> Saved:
    # The reply's row in `state`, or no row for None; the service's own
    # rows after them stay as they are.
    question, reply, *service_rows = saved.outbox
    rows = (
        (question,)
        if state is None
        else (question, dataclasses.replace(reply, state=state))
    )
    return dataclasses.replace(saved, outbox=(*rows, *service_rows))


def _reply_held(saved: Saved) -> Saved:
    events = list(saved.events[SESSION])
    ready = events[REPLY_SEQ - 1]
    events[REPLY_SEQ - 1] = dataclasses.replace(
        ready, payload={**ready.payload, "held": True}
    )
    held = dataclasses.replace(saved, events={SESSION: tuple(events)})
    return _reply_row_as(held, None)


def test_the_clean_run_noted_through_the_link_breaks_no_rule() -> None:
    saved, frames = _clean()
    assert mac_problems(saved, _talks(GIVEN, frames)) == []


def test_a_reply_sent_and_never_noted_is_named() -> None:
    saved, frames = _clean()
    assert mac_problems(saved, _talks(GIVEN, frames[:1])) == [
        f"shown: {SESSION}: {NEVER_SHOWN}"
    ]


def test_a_reply_whose_row_is_not_sent_is_named_with_its_state() -> None:
    saved, frames = _clean()
    assert mac_problems(_reply_row_as(saved, "pending"), _talks(GIVEN, frames)) == [
        f"shown: {SESSION}: the reply at {REPLY_SEQ} is pending"
    ]


def test_a_reply_with_no_row_is_named() -> None:
    saved, frames = _clean()
    assert mac_problems(_reply_row_as(saved, None), _talks(GIVEN, frames)) == [
        f"shown: {SESSION}: {NO_ROW}",
        f"shown: {SESSION}: the reply at {REPLY_SEQ} has no row",
    ]


def test_a_session_the_script_never_talked_in_is_not_judged_on_its_replies() -> None:
    # A job's session shows its replies on Telegram or a terminal the
    # script cannot see.
    saved, _ = _clean()
    talks = [Talk("sess-mine", GIVEN, [])]
    assert mac_problems(_reply_row_as(saved, "pending"), talks) == []


def test_a_session_of_the_script_that_nothing_was_noted_in_is_still_judged() -> None:
    saved, _ = _clean()
    notice = saved.outbox[0].out.out_id
    assert mac_problems(saved, _talks(GIVEN, [])) == [
        f"shown: {SESSION}: the sent notice {notice} was never noted",
        f"shown: {SESSION}: {NEVER_SHOWN}",
    ]


def test_a_held_reply_with_no_row_is_not_owed_a_showing() -> None:
    saved, frames = _clean()
    assert mac_problems(_reply_held(saved), _talks(GIVEN, frames[:1])) == []


def test_a_held_reply_noted_is_named() -> None:
    saved, frames = _clean()
    assert mac_problems(_reply_held(saved), _talks(GIVEN, frames)) == [
        f"shown: {SESSION}: {NO_ROW}",
        f"held: {SESSION}: the held reply at {REPLY_SEQ} was shown",
    ]


def test_a_line_the_link_took_and_the_inbox_lacks_is_named() -> None:
    saved, frames = _clean()
    assert mac_problems(saved, _talks([*GIVEN, "m3"], frames)) == [
        "messages_once: message m3 on mac is not in the inbox"
    ]


def test_a_rule_that_reads_only_the_store_runs_as_in_the_simulation() -> None:
    saved, frames = _clean()
    events = saved.events[SESSION]
    gap = dataclasses.replace(saved, events={SESSION: events[:3] + events[4:]})
    found = mac_problems(gap, _talks(GIVEN, frames))
    assert any(line.startswith("log_whole: ") for line in found)


def test_the_lines_of_every_talk_are_given() -> None:
    saved, frames = _clean()
    talks = [*_talks(GIVEN, frames), Talk("sess-two", ["m3"], [])]
    assert mac_problems(saved, talks) == [
        "messages_once: message m3 on mac is not in the inbox"
    ]


@pytest.mark.parametrize(
    "name", [name for name, (rule, _) in BREAKS.items() if rule in WHOLE_RULES]
)
def test_a_rule_the_mac_runs_whole_finds_what_the_simulation_finds(name: str) -> None:
    rule, make = BREAKS[name]
    saved, seen = make(*clean())
    talks = _talks([native_id for _, native_id in seen.given], seen.shown)
    on_the_mac = typed_on_the_mac(saved)
    ours = [line for line in mac_problems(on_the_mac, talks) if line.startswith(rule)]
    found = problems(on_the_mac, seen, EXPECTED)
    theirs = [line for line in found if line.startswith(rule)]
    assert ours == theirs
    assert ours


def test_every_rule_the_mac_runs_whole_has_a_break() -> None:
    assert {rule for rule, _ in BREAKS.values()} >= WHOLE_RULES


def _with_events(saved: Saved, events: list[Event]) -> Saved:
    return dataclasses.replace(saved, events={**saved.events, SESSION: tuple(events)})


def _again(event: Event, seq: int) -> Event:
    return dataclasses.replace(
        event, seq=seq, pos=seq, event_id=event_id_for(SESSION, seq)
    )


def test_a_call_run_twice_after_a_kill_is_named_with_no_world_seen() -> None:
    # A kill between a write's intent and its result, and the call run
    # again: two intents and two results of one call.
    saved, frames = _clean()
    events = list(saved.events[SESSION])
    intent = next(e for e in events if e.type == "tool_intent")
    result = next(e for e in events if e.type == "tool_result")
    last = events[-1]
    twice = [*events[:-1], _again(intent, last.seq), _again(result, last.seq + 1)]
    twice.append(_again(last, last.seq + 2))
    found = mac_problems(_with_events(saved, twice), _talks(GIVEN, frames))
    assert "calls_answered: call c1 has 2 results" in found


def test_a_ledger_row_still_intended_is_named_with_no_world_seen() -> None:
    saved, frames = _clean()
    row = dataclasses.replace(saved.effects[0], state="intended")
    found = mac_problems(
        dataclasses.replace(saved, effects=(row,)), _talks(GIVEN, frames)
    )
    assert "actions_logged: row 1 of post is still intended" in found


def test_a_second_showing_not_marked_as_one_is_named() -> None:
    saved, frames = _clean()
    again = [*frames, frames[1]]
    assert mac_problems(saved, _talks(GIVEN, again)) == [
        f"shown: {SESSION}: {REPLY_OUT} was noted 2 times unmarked"
    ]


def test_a_second_showing_marked_as_one_breaks_no_rule() -> None:
    saved, frames = _clean()
    again = [*frames, dataclasses.replace(frames[1], maybe_duplicate=True)]
    assert mac_problems(saved, _talks(GIVEN, again)) == []


def test_a_reply_of_no_row_is_named() -> None:
    saved, frames = _clean()
    made_up = dataclasses.replace(frames[1], out_id="out-never-queued")
    assert mac_problems(saved, _talks(GIVEN, [*frames, made_up])) == [
        f"shown: {SESSION}: {NO_ROW}"
    ]


def _child(saved: Saved, child: str, payload: dict[str, Any]) -> Saved:
    # A sub-run's child of the session, whose question is shown in the
    # session's chat.
    first = saved.events[SESSION][0]
    started = dataclasses.replace(
        first,
        session_id=child,
        event_id=event_id_for(child, 1),
        payload={**first.payload, **payload},
    )
    return dataclasses.replace(saved, events={**saved.events, child: (started,)})


def test_a_child_s_row_noted_in_its_root_s_chat_breaks_no_rule() -> None:
    saved, frames = _clean()
    child = "sess-child"
    saved = _child(saved, child, {"parent": {"session_id": SESSION}})
    question = saved.outbox[0]
    asked = dataclasses.replace(question.out, out_id="child-q", session_id=child)
    saved = dataclasses.replace(
        saved, outbox=(*saved.outbox, dataclasses.replace(question, out=asked))
    )
    assert mac_problems(saved, _talks(GIVEN, [*frames, asked])) == []


def test_the_ledger_part_leaves_the_world_to_the_whole_rule() -> None:
    # The clean run's post is done in the ledger, and no world saw it.
    saved, _ = _clean()
    events = saved.every_event()
    rows = {row.effect_id: row for row in saved.effects}
    assert ledger_wrong(events, rows) == []
    assert changes_wrong(events, rows, ()) != []
