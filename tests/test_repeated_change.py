"""A change off this Mac that a repair makes again: refused once, then put to you."""

import dataclasses

from lamplighter.adapters import FakeCheck, HeldCheck, ScriptedReply
from lamplighter.core import MAX_REPAIRS, Waiting, run_turn
from lamplighter.core.job_runs import Repair, job_inbound, repair_inbound, settle
from lamplighter.core.policy import REPEATED_CHANGE
from lamplighter.core.repeated_change import Repeats, repeats_of
from lamplighter.ports import (
    CheckRef,
    Event,
    Failure,
    OccurrenceRow,
    TextPart,
    ToolCallPart,
    utc_text,
)
from tests.question_kit import (
    USAGE,
    Scene,
    acted,
    asks,
    of_type,
    put,
    results,
    scene_of,
    typed,
)
from tests.run_history import SESSION, SPEC, History, call, inbound
from tests.test_job_runs import row_of

SCRIPT_HASH = "a" * 64
CHECK = CheckRef("menu-check", SCRIPT_HASH)
REPAIRING = dataclasses.replace(SPEC, check=CHECK, max_repairs=MAX_REPAIRS)
ROW: OccurrenceRow = dataclasses.replace(
    row_of('check = "menu-check"'), session_id=SESSION, check_hash=SCRIPT_HASH, v=2
)
FIRST_REPLY = "First try."
FIRST_DONE = ScriptedReply((TextPart(text=FIRST_REPLY),), "end", USAGE)


def post(text: str, call_id: str, to: str = "cook") -> ToolCallPart:
    return ToolCallPart(id=call_id, name="post", arguments={"to": to, "text": text})


async def _run(scene: Scene) -> object:
    held = HeldCheck(SCRIPT_HASH, {FIRST_REPLY: "fail", "Done.": "pass"})
    deps = dataclasses.replace(scene.loop.deps, check=FakeCheck({CHECK.name: held}))
    return await run_turn(SESSION, REPAIRING, deps)


async def _repair(scene: Scene) -> object:
    """Run the job once, which its check fails, and then its repair.

    Nobody else sees a post, as with a mail draft: what others see asks in every
    repair, since a repair reads its check's evidence as text from outside.
    """
    scene.tools.unseen.add("post")
    await scene.say(job_inbound(ROW, None))
    assert not isinstance(await _run(scene), Failure | Waiting)
    found = settle(ROW, await scene.events(), [])
    assert isinstance(found, Repair)
    await scene.say(repair_inbound(ROW, found))
    return await _run(scene)


def _ran(events: tuple[Event, ...], tool: str) -> int:
    return sum(
        1 for each in of_type(events, "tool_intent") if each.payload["name"] == tool
    )


def test_a_repair_is_refused_the_same_change_once_and_may_go_on_without_it() -> None:
    scene = scene_of(asks(post("Menu", "a")), FIRST_DONE, asks(post("The menu", "b")))

    async def body(scene: Scene) -> None:
        assert not isinstance(await _repair(scene), Failure | Waiting)

    events = acted(scene, body)
    _, refused = results(events)
    assert (refused["harness"], refused["rule_id"]) == ("denied", REPEATED_CHANGE)
    assert "leave it as it is and go on" in str(refused["text"])
    assert _ran(events, "post") == 1
    assert of_type(events, "approval_asked") == []


def test_the_same_change_sent_again_asks_you_and_your_yes_covers_the_run() -> None:
    scene = scene_of(
        asks(post("Menu", "a")),
        FIRST_DONE,
        asks(post("Right menu", "b")),
        asks(post("Right menu", "c")),
        asks(post("Its second page", "d")),
    )

    async def body(scene: Scene) -> None:
        assert isinstance(await _repair(scene), Waiting)
        events = await scene.events()
        assert _ran(events, "post") == 1
        (asked,) = of_type(events, "approval_asked")
        assert "An earlier try of this job already did this." in str(
            asked.payload["summary"]
        )
        await scene.say(typed("m2", "yes", utc_text(scene.loop.clock.now())))
        assert not isinstance(await _run(scene), Failure | Waiting)

    events = acted(scene, body)
    assert _ran(events, "post") == 3
    assert len(of_type(events, "approval_asked")) == 1


def test_two_calls_of_one_reply_are_both_refused() -> None:
    # The model wrote the second before it could read why the first was refused.
    twice = asks(post("Menu", "b"), post("Menu", "c"))
    scene = scene_of(asks(post("Menu", "a")), FIRST_DONE, twice)

    async def body(scene: Scene) -> None:
        assert not isinstance(await _repair(scene), Failure | Waiting)

    events = acted(scene, body)
    assert [each["rule_id"] for each in results(events)[1:]] == [REPEATED_CHANGE] * 2


def test_a_repair_makes_what_no_earlier_try_made_and_changes_files_freely() -> None:
    scene = scene_of(
        asks(put("menu", "Soup")),
        FIRST_DONE,
        asks(put("menu", "Soup and bread", "b")),
        asks(post("Menu", "c")),
        asks(post("Its second page", "d")),
    )

    async def body(scene: Scene) -> None:
        assert not isinstance(await _repair(scene), Failure | Waiting)

    events = acted(scene, body)
    assert (_ran(events, "put"), _ran(events, "post")) == (2, 2)


def test_a_repair_goes_on_to_what_the_earlier_try_did_not_reach() -> None:
    # As stars on mails: the first try reached one of them.
    scene = scene_of(
        asks(post("Menu", "a", to="cook")),
        FIRST_DONE,
        asks(post("Menu", "b", to="waiter")),
        asks(post("Menu", "c", to="baker")),
    )

    async def body(scene: Scene) -> None:
        assert not isinstance(await _repair(scene), Failure | Waiting)

    assert _ran(acted(scene, body), "post") == 3


def test_a_run_that_repairs_nothing_makes_the_same_change_twice() -> None:
    scene = scene_of(asks(post("One", "a")), asks(post("Two", "b")), FIRST_DONE)

    async def body(scene: Scene) -> None:
        await scene.say(job_inbound(ROW, None))
        # Others see what it posts, so each is asked about, and none is refused.
        for place in ("y1", "y2"):
            assert isinstance(await _run(scene), Waiting)
            await scene.say(inbound(place, "yes"))
        assert not isinstance(await _run(scene), Failure | Waiting)

    assert _ran(acted(scene, body), "post") == 2


def test_a_saved_memory_names_no_target_and_is_no_repeat() -> None:
    history = History().start()
    saved = call("a", "remember", text="Soup on Mondays")
    history.step_with(saved)
    intent = {"call_id": "a", "name": "remember", "action_class": "reversible_write"}
    history.add("tool_intent", intent)
    history.result(saved)
    assert repeats_of(history.events, []) == Repeats()


def test_a_refusal_counts_from_the_next_reply_on() -> None:
    repeats = Repeats(frozenset({"post", "book"}), (("post", 12),), frozenset({"book"}))
    assert repeats.of("post", 10) == "untold"
    assert repeats.of("post", 14) == "told"
    assert (repeats.of("book", 14), repeats.of("launch", 14)) == ("no", "no")
