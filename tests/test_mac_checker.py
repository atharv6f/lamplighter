"""The Mac's checker over the checker's clean made-up run, and over runs breaking it.

On the Mac the script sees only the lines the socket took and the frames
it showed, and a frame holds no row's id, so each frame here has none.
"""

import dataclasses
from collections.abc import Sequence

from lamplighter.ports import Outbound
from scripts.trial.mac_checker import mac_problems
from scripts.trial.socket_client import Talk
from tests.invariants import Saved
from tests.test_invariants import REPLY_SEQ, SESSION, clean

GIVEN = ["m1", "m2"]


def _frames(shown: Sequence[Outbound]) -> list[Outbound]:
    return [dataclasses.replace(out, out_id="") for out in shown]


def _talks(given: list[str], frames: list[Outbound]) -> list[Talk]:
    return [Talk(SESSION, given, frames)]


def _clean() -> tuple[Saved, list[Outbound]]:
    saved, seen = clean()
    return saved, _frames(seen.shown)


def _reply_row_as(saved: Saved, state: str | None) -> Saved:
    # The reply's row in `state`, or no row for None.
    question, reply = saved.outbox
    rows = (
        (question,)
        if state is None
        else (question, dataclasses.replace(reply, state=state))
    )
    return dataclasses.replace(saved, outbox=rows)


def _reply_held(saved: Saved) -> Saved:
    events = list(saved.events[SESSION])
    ready = events[REPLY_SEQ - 1]
    events[REPLY_SEQ - 1] = dataclasses.replace(
        ready, payload={**ready.payload, "held": True}
    )
    held = dataclasses.replace(saved, events={SESSION: tuple(events)})
    return _reply_row_as(held, None)


def test_the_clean_run_shown_through_frames_breaks_no_rule() -> None:
    saved, frames = _clean()
    assert mac_problems(saved, _talks(GIVEN, frames)) == []


def test_a_reply_sent_and_never_shown_in_a_frame_is_named() -> None:
    saved, frames = _clean()
    assert mac_problems(saved, _talks(GIVEN, frames[:1])) == [
        f"shown: {SESSION}: the reply at {REPLY_SEQ} was never shown"
    ]


def test_a_reply_shown_in_another_session_is_not_shown_in_its_own() -> None:
    saved, frames = _clean()
    elsewhere = dataclasses.replace(frames[1], session_id="sess-other")
    assert mac_problems(saved, _talks(GIVEN, [frames[0], elsewhere])) == [
        f"shown: {SESSION}: the reply at {REPLY_SEQ} was never shown"
    ]


def test_a_reply_whose_row_is_not_sent_is_named_with_its_state() -> None:
    saved, frames = _clean()
    assert mac_problems(_reply_row_as(saved, "pending"), _talks(GIVEN, frames)) == [
        f"shown: {SESSION}: the reply at {REPLY_SEQ} is pending"
    ]


def test_a_reply_with_no_row_is_named() -> None:
    saved, frames = _clean()
    assert mac_problems(_reply_row_as(saved, None), _talks(GIVEN, frames)) == [
        f"shown: {SESSION}: the reply at {REPLY_SEQ} has no row"
    ]


def test_a_session_the_script_never_talked_in_is_not_judged_on_its_replies() -> None:
    # A job's session shows its replies on Telegram or a terminal the
    # script cannot see.
    saved, _ = _clean()
    talks = [Talk("sess-mine", GIVEN, [])]
    assert mac_problems(_reply_row_as(saved, "pending"), talks) == []


def test_a_session_of_the_script_that_no_frame_showed_is_still_judged() -> None:
    saved, _ = _clean()
    assert mac_problems(saved, _talks(GIVEN, [])) == [
        f"shown: {SESSION}: the reply at {REPLY_SEQ} was never shown"
    ]


def test_a_held_reply_with_no_row_is_not_owed_a_showing() -> None:
    saved, frames = _clean()
    assert mac_problems(_reply_held(saved), _talks(GIVEN, frames[:1])) == []


def test_a_held_reply_shown_in_a_frame_is_named() -> None:
    saved, frames = _clean()
    assert mac_problems(_reply_held(saved), _talks(GIVEN, frames)) == [
        f"held: {SESSION}: the held reply at {REPLY_SEQ} was shown"
    ]


def test_a_line_the_socket_took_and_the_inbox_lacks_is_named() -> None:
    saved, frames = _clean()
    assert mac_problems(saved, _talks([*GIVEN, "m3"], frames)) == [
        "messages_once: message m3 on terminal is not in the inbox"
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
        "messages_once: message m3 on terminal is not in the inbox"
    ]
