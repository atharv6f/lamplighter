"""Keeping all work on this Mac: a call that would send something off it is held."""

import dataclasses
from typing import Any

import pytest

from lamplighter.core import Holding, TurnEnd, Waiting
from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.next_move import (
    Hold,
    LapseHold,
    MakeWay,
    Move,
    RunCall,
    next_move,
)
from lamplighter.core.policy import Rule
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import Failure, InboxEntry, ToolEntry
from tests.question_kit import (
    Scene,
    acted,
    asks,
    of_type,
    results,
    scene_of,
    send,
    typed,
    with_rules,
)
from tests.run_history import AT, SPEC, TOOLS, History, call, inbound, row
from tests.waiting_clock import JumpingClock

# The stub's `wait`, as if it sent something off this Mac.
OUTWARD: dict[str, ToolEntry] = {
    **TOOLS,
    "wait": dataclasses.replace(TOOLS["wait"], outward=True),
}
# The settings with their one model on this Mac, which a held run may use.
HERE = dataclasses.replace(
    SPEC,
    models=tuple(
        dataclasses.replace(
            entry, profile=dataclasses.replace(entry.profile, stays_on_mac=True)
        )
        for entry in SPEC.models
    ),
)
BEFORE = "2026-11-26T07:00:00.000Z"
LATER = "2026-11-26T09:00:00.000Z"


def view(history: History) -> RunView:
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return made


def move(
    history: History,
    *rows: InboxEntry,
    kept: bool = True,
    entries: dict[str, ToolEntry] = OUTWARD,
    lapses_at: str | None = None,
) -> Move:
    spec = dataclasses.replace(SPEC, hold_lapses_at=lapses_at)
    return next_move(
        view(history), rows, spec, entries, AT, NONE_REACHED, frozenset(), kept
    )


def calling() -> History:
    """A run whose one call to `wait` has nothing saved for it yet."""
    history = History().start()
    history.step_with(call("call_a"))
    return history


def held(history: History, **fields: Any) -> None:
    """Save the hold of the first call of the newest reply."""
    payload = {
        "reply_seq": history.events[-1].seq,
        "call_index": 0,
        "call_id": "call_a",
        "tool": "wait",
        "target": "1 seconds",
        **fields,
    }
    history.add("outward_held", payload)


def test_an_outward_call_is_held_while_all_work_is_kept_here() -> None:
    found = move(calling())
    assert isinstance(found, Hold)
    assert (found.call.call.id, found.until) == ("call_a", None)


def test_the_same_call_runs_once_the_hold_is_off() -> None:
    found = move(calling(), kept=False)
    assert isinstance(found, RunCall)
    assert found.approved is None


def test_a_call_that_sends_nothing_off_this_mac_runs_while_the_hold_is_on() -> None:
    assert isinstance(move(calling(), entries=TOOLS), RunCall)


def test_a_message_that_comes_while_a_call_is_held_makes_way() -> None:
    history = calling()
    held(history)
    assert isinstance(move(history, row(7, inbound("m2", "Never mind."))), MakeWay)


def test_a_job_s_held_call_waits_until_its_time_to_catch_up_ends() -> None:
    found = move(calling(), lapses_at=LATER)
    assert isinstance(found, Hold)
    assert found.until == LATER


def test_a_job_s_held_call_past_its_time_to_catch_up_is_given_up() -> None:
    history = calling()
    held(history)
    found = move(history, lapses_at=BEFORE)
    assert isinstance(found, LapseHold)
    assert found.call.call.id == "call_a"


def test_a_call_you_said_yes_to_is_held_too() -> None:
    history = calling()
    reply = history.events[-1]
    history.add(
        "approval_asked",
        {
            "reply_seq": reply.seq,
            "call_index": 0,
            "call_id": "call_a",
            "approval_id": "ap-1",
            "action_hash": "a" * 64,
            "summary": "wait seconds=1",
            "expires_at": LATER,
            "rule_id": "ask_wait",
            "reason": "rule ask_wait",
            "code_reason": None,
        },
    )
    history.add("approval_answered", {"approval_id": "ap-1", "answer": "yes"})
    assert isinstance(move(history), Hold)
    let_go = move(history, kept=False)
    assert isinstance(let_go, RunCall)
    assert let_go.approved is not None


def test_a_read_a_kill_cut_off_is_held_before_it_is_read_again() -> None:
    history = calling()
    history.intent(call("call_a"), "read")
    assert isinstance(move(history), Hold)
    assert isinstance(move(history, kept=False), RunCall)


def test_the_hold_is_bound_to_its_call_in_the_view() -> None:
    history = calling()
    held(history)
    (open_call,) = view(history).open_calls
    assert open_call.held_at == history.events[-1].at


def test_a_second_hold_for_one_call_is_a_broken_log() -> None:
    history = calling()
    held(history)
    held(history, reply_seq=history.events[-2].seq)
    found = view_of(history.events)
    assert isinstance(found, Failure)
    assert found.kind == "fatal"


def kept_scene(*calls_of: Any, on: list[bool]) -> Scene:
    scene = scene_of(*calls_of)
    scene.loop.keep_here = lambda: on[0]
    return scene


def test_a_run_holds_its_outward_call_and_saves_the_hold_once() -> None:
    on = [True]
    scene = kept_scene(asks(send("news")), on=on)

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Look it up.", AT))
        first = await scene.turn(HERE)
        assert isinstance(first, Holding)
        assert first.wants == "send ."
        assert first.until is None
        again = await scene.turn(HERE)
        assert isinstance(again, Holding)
        assert again.since == first.since

    events = acted(scene, body)
    (hold,) = of_type(events, "outward_held")
    assert hold.payload["tool"] == "send"
    assert scene.sent == []
    assert results(events) == []


def test_once_the_hold_is_off_the_held_call_runs_and_the_run_ends() -> None:
    on = [True]
    scene = kept_scene(asks(send("news")), on=on)

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Look it up.", AT))
        assert isinstance(await scene.turn(HERE), Holding)
        on[0] = False
        assert isinstance(await scene.turn(HERE), TurnEnd)

    events = acted(scene, body)
    assert scene.sent == ["news"]
    (sent,) = results(events)
    assert "Sent." in str(sent["text"])


def test_a_call_let_go_still_meets_its_own_rule_and_question() -> None:
    on = [True]
    scene = kept_scene(asks(send("news")), on=on)
    spec = with_rules(Rule("ask_send", "ask", tool="send"), spec=HERE)

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Look it up.", AT))
        assert isinstance(await scene.turn(spec), Holding)
        on[0] = False
        assert isinstance(await scene.turn(spec), Waiting)

    events = acted(scene, body)
    assert scene.sent == []
    assert len(of_type(events, "approval_asked")) == 1


def test_a_message_sets_the_held_call_aside_and_the_run_reads_it() -> None:
    clock = JumpingClock()
    scene = scene_of(asks(send("news")), clock=clock)
    scene.loop.keep_here = lambda: True

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Look it up.", AT))
        assert isinstance(await scene.turn(HERE), Holding)
        await scene.say(typed("m2", "Never mind.", LATER))
        assert isinstance(await scene.turn(HERE), TurnEnd)

    events = acted(scene, body)
    assert scene.sent == []
    assert [r.get("harness") for r in results(events)] == ["superseded"]
    texts = [e.payload["text"] for e in of_type(events, "user_message")]
    assert texts == ["Look it up.", "Never mind."]


def test_a_job_s_held_call_is_given_up_once_its_time_to_catch_up_ends() -> None:
    scene = kept_scene(asks(send("news")), on=[True])
    lapsing = dataclasses.replace(HERE, hold_lapses_at=LATER)
    ended = dataclasses.replace(HERE, hold_lapses_at=BEFORE)

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Look it up.", AT))
        holding = await scene.turn(lapsing)
        assert isinstance(holding, Holding)
        assert holding.until == LATER
        assert isinstance(await scene.turn(ended), TurnEnd)

    events = acted(scene, body)
    assert scene.sent == []
    (lapsed,) = results(events)
    assert lapsed["harness"] == "lapsed"
    assert "cannot wait" in str(lapsed["text"])


@pytest.mark.parametrize("kept", [False, True])
def test_with_no_owner_file_nothing_is_held(kept: bool) -> None:
    # A caller that gives no switch keeps nothing here, as the default says.
    scene = scene_of(asks(send("news")))
    if kept:
        scene.loop.keep_here = lambda: False

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Look it up.", AT))
        assert isinstance(await scene.turn(HERE), TurnEnd)

    acted(scene, body)
    assert scene.sent == ["news"]


def test_the_hold_reads_the_switch_at_each_pass() -> None:
    # Switched on while the run works, the next outward call is held.
    on = [False]
    scene = kept_scene(asks(send("one", "s1")), asks(send("two", "s2")), on=on)

    async def switch_on() -> None:
        on[0] = True

    async def body(scene: Scene) -> None:
        scene.tools.before_call = switch_on
        await scene.say(typed("m1", "Send two.", AT))
        assert isinstance(await scene.turn(HERE), Holding)

    events = acted(scene, body)
    assert scene.sent == ["one"]
    assert [e.payload["call_id"] for e in of_type(events, "outward_held")] == ["s2"]


def test_a_holding_names_its_session() -> None:
    scene = kept_scene(asks(send("news")), on=[True])

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Look it up.", AT))
        holding = await scene.turn(HERE)
        assert isinstance(holding, Holding)
        assert holding.session_id == "sess-a"
        assert holding.portable_config_id == SPEC.portable_config_id

    acted(scene, body)


def test_with_no_model_on_this_mac_the_run_ends_and_says_all_work_is_kept_here() -> (
    None
):
    scene = kept_scene(asks(send("news")), on=[True])

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Look it up.", AT))
        ended = await scene.turn()
        assert isinstance(ended, TurnEnd)
        assert ended.reason == "failed"

    events = acted(scene, body)
    (ready,) = of_type(events, "reply_ready")
    assert "All work is kept on this Mac" in str(ready.payload["text"])
    assert scene.sent == []


def test_a_rehearsal_never_waits_so_its_outward_call_is_given_up_at_once() -> None:
    history = calling()
    spec = dataclasses.replace(SPEC, kind="shadow")
    found = next_move(
        view(history), (), spec, OUTWARD, AT, NONE_REACHED, frozenset(), True
    )
    assert isinstance(found, LapseHold)
