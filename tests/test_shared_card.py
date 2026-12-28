"""One question for several changes of a reply: what joins it, and what a yes does."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from typing import cast

import pytest

from lamplighter.adapters import FakePlaceNames
from lamplighter.core import TurnEnd, Waiting
from lamplighter.core.action import card_hash
from lamplighter.core.kind_of_yes import strictest
from lamplighter.core.link.past_questions import past_questions
from lamplighter.core.policy import Decision, Rule
from lamplighter.core.question import MOST_SUMMARY_CHARS
from lamplighter.core.shared_card import MOST_CHANGES, may_share
from lamplighter.ports import (
    Event,
    Failure,
    Inbound,
    JsonObject,
    PlaceNamed,
    ToolCallPart,
    ToolEntry,
    ToolSpec,
    utc_text,
)
from tests.mail_kit import SEND, Mail, listing, mail_loop
from tests.question_kit import (
    ASK_PUT,
    Scene,
    acted,
    asks,
    of_type,
    page,
    put,
    results,
    scene_of,
    typed,
    with_rules,
)
from tests.run_history import AT, SPEC
from tests.test_late_yes import LATE_S, Morning

ASKS_PUT = with_rules(ASK_PUT)
THREE = (put("a", "1"), put("b", "2", "c2"), put("c", "3", "c3"))
LATER_S = SPEC.approval_ms // 1000 + 1

type Body = Callable[[Scene], Awaitable[None]]


def mail(text: str, call_id: str) -> ToolCallPart:
    return ToolCallPart(id=call_id, name=SEND, arguments={"q": text})


def asked_then(*texts: str, after_s: int = 1) -> Body:
    """The run asks, and `texts` are typed once it waits, `after_s` later."""

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Change them.", AT))
        assert isinstance(await scene.turn(ASKS_PUT), Waiting)
        scene.loop.clock.seconds += after_s  # type: ignore[attr-defined]
        for place, text in enumerate(texts):
            at = utc_text(scene.loop.clock.now())
            await scene.say(typed(f"a{place}", text, at))
        await scene.turn(ASKS_PUT)

    return body


def test_what_goes_on_working_later_is_asked_about_alone() -> None:
    asked = Decision("ask", "made-up", "made up")
    plain = ToolEntry(
        spec=ToolSpec(name="made_up", description="", arguments_schema={}),
        action_class="reversible_write",
        output_cap=1_000,
        taints=False,
        outward=False,
        outside=False,
        seen_by_others=False,
    )
    assert may_share(plain, asked)
    for alone in (
        replace(plain, standing=True),
        replace(plain, checked_first=True),
        replace(plain, action_class="read"),
    ):
        assert not may_share(alone, asked)
    assert not may_share(plain, replace(asked, decision="allow"))


def only_asked(scene: Scene) -> JsonObject:
    events = acted(scene, asked_then())
    return of_type(events, "approval_asked")[0].payload


def harness_of(events: Sequence[Event]) -> list[object]:
    return [each.get("harness") for each in results(events)]


def test_each_change_of_a_question_keeps_that_others_see_it() -> None:
    box = Mail(refused=None)
    chat = Morning(mail_loop(box, asks(mail("One.", "c1"), mail("Two.", "c2"))), box)

    async def scenario() -> Sequence[Event]:
        await chat.asked()
        return await chat.events()

    (asked,) = of_type(asyncio.run(scenario()), "approval_asked")
    [other] = cast(list[dict[str, bool]], asked.payload["also"])
    assert (asked.payload["seen_by_others"], other["seen_by_others"]) == (True, True)


def test_each_change_of_a_question_keeps_the_name_of_where_it_goes() -> None:
    scene = scene_of(asks(*THREE))
    scene.loop.place_names = FakePlaceNames({"put": "name"}, {"a": "#launch"})
    asked = only_asked(scene)
    also = cast(list[JsonObject], asked["also"])
    assert [asked["goes_to"], *(each["goes_to"] for each in also)] == [
        {"id": "a", "name": "#launch"},
        {"id": "b", "name": None},
        {"id": "c", "name": None},
    ]


class _AllAtOnce:
    """Names no place until each of `count` changes has been asked about."""

    def __init__(self, count: int) -> None:
        self._every_one_asked = asyncio.Barrier(count)

    async def name_of(self, tool: str, arguments: JsonObject) -> PlaceNamed | None:
        async with asyncio.timeout(5):
            await self._every_one_asked.wait()
        return PlaceNamed(str(arguments["name"]), "#launch")


def test_the_names_of_one_question_are_read_side_by_side() -> None:
    scene = scene_of(asks(*THREE))
    scene.loop.place_names = _AllAtOnce(len(THREE))
    also = cast(list[JsonObject], only_asked(scene)["also"])
    assert [each["goes_to"] for each in also] == [
        {"id": "b", "name": "#launch"},
        {"id": "c", "name": "#launch"},
    ]


def test_a_question_for_one_change_keeps_the_name_of_where_it_goes() -> None:
    scene = scene_of(asks(THREE[0]))
    scene.loop.place_names = FakePlaceNames({"put": "name"}, {"a": "#launch"})
    assert only_asked(scene)["goes_to"] == {"id": "a", "name": "#launch"}


def test_a_change_that_goes_to_no_place_says_none() -> None:
    scene = scene_of(asks(THREE[0]))
    scene.loop.place_names = FakePlaceNames({}, {})
    assert "goes_to" not in only_asked(scene)


def test_changes_that_would_each_ask_share_one_question() -> None:
    asked = only_asked(scene_of(asks(*THREE)))
    also = cast(list[dict[str, str]], asked["also"])
    assert [asked["call_id"], *(each["call_id"] for each in also)] == [
        "c1",
        "c2",
        "c3",
    ]
    hashes = [asked["action_hash"], *(each["action_hash"] for each in also)]
    assert len(set(map(str, hashes))) == 3
    assert asked["card_hash"] == card_hash([str(each) for each in hashes])
    summary = str(asked["summary"])
    assert summary.startswith("3 changes, and one yes runs them all.\n1. put asks")
    assert all(f"text: {n}" in summary for n in (1, 2, 3))


def test_a_question_for_one_change_is_saved_as_before() -> None:
    asked = only_asked(scene_of(asks(THREE[0])))
    assert "also" not in asked
    assert "card_hash" not in asked


def test_one_yes_runs_every_change_of_the_card_and_closes_it_once() -> None:
    scene = scene_of(asks(*THREE))
    events = acted(scene, asked_then("yes"))
    assert [each["is_error"] for each in results(events)] == [False] * 3
    assert scene.world.texts == {"a": "1", "b": "2", "c": "3"}
    assert len(of_type(events, "approval_asked")) == 1
    assert len(of_type(events, "approval_answered")) == 1


def test_one_no_runs_none_of_them() -> None:
    scene = scene_of(asks(*THREE))
    events = acted(scene, asked_then("no"))
    assert harness_of(events) == ["declined"] * 3
    assert scene.world.texts == {}


def test_a_message_or_the_deadline_closes_the_card_once_for_all() -> None:
    for body, kind, harness in (
        (asked_then("Not like that."), "approval_superseded", "superseded"),
        (asked_then(after_s=LATER_S), "approval_expired", "expired"),
    ):
        scene = scene_of(asks(*THREE))
        events = acted(scene, body)
        assert harness_of(events) == [harness] * 3
        assert len(of_type(events, kind)) == 1
        assert scene.world.texts == {}


def test_a_stop_closes_the_card_once() -> None:
    scene = scene_of(asks(*THREE))

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Change them.", AT))
        await scene.turn(ASKS_PUT)
        stop: Inbound = replace(
            typed("s1", "/stop", utc_text(scene.loop.clock.now())),
            kind="command",
            command="stop",
        )
        await scene.say(stop)
        assert isinstance(await scene.turn(ASKS_PUT), TurnEnd)

    events = acted(scene, body)
    assert harness_of(events) == ["not_run"] * 3
    assert len(of_type(events, "approval_superseded")) == 1


def test_a_message_after_the_yes_stops_the_changes_not_started() -> None:
    scene = scene_of(asks(*THREE))
    events = acted(scene, asked_then("yes", "Wait, not those."))
    assert harness_of(events) == ["superseded"] * 3
    assert scene.world.texts == {}
    said = of_type(events, "user_message")[-1].payload["text"]
    assert said == "Wait, not those."


def test_a_yes_typed_twice_still_runs_them_all() -> None:
    scene = scene_of(asks(*THREE))
    acted(scene, asked_then("yes", "Yes"))
    assert scene.world.texts == {"a": "1", "b": "2", "c": "3"}


@pytest.mark.parametrize(
    "second",
    [page("c2"), put("a", "1", "c2"), put("b", "2", "c1")],
    ids=["a read", "the same change again", "one with the first one's id"],
)
def test_a_call_of_another_sort_does_not_join(second: ToolCallPart) -> None:
    asked = only_asked(scene_of(asks(THREE[0], second, THREE[2])))
    assert "also" not in asked


def test_what_sets_up_more_power_is_asked_alone() -> None:
    scene = scene_of(asks(*THREE))
    scene.tools.standing.add("put")
    assert "also" not in only_asked(scene)


def test_a_trial_a_rehearsal_and_a_helper_get_no_shared_card() -> None:
    trial = replace(ASKS_PUT, kind="trial")

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Change them.", AT))
        await scene.turn(trial)

    events = acted(scene_of(asks(*THREE)), body)
    asked = of_type(events, "approval_asked")
    assert len(asked) == 3
    assert all("also" not in each.payload for each in asked)


def test_a_helper_that_may_not_ask_is_not_asked_for() -> None:
    helper = replace(ASKS_PUT, sub_run_kind="explore")

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Change them.", AT))
        await scene.turn(helper)

    events = acted(scene_of(asks(*THREE)), body)
    assert all("also" not in each.payload for each in of_type(events, "approval_asked"))


def test_a_message_with_a_wrong_day_joins_no_card() -> None:
    late = ToolCallPart("c2", "post", {"to": "tom", "text": "Lunch is on Monday."})
    asked = only_asked(scene_of(asks(THREE[0], late, THREE[2])))
    assert "also" not in asked


def test_a_card_holds_only_so_many_and_the_rest_come_in_the_next() -> None:
    many = [put(f"n{n}", "x", f"c{n}") for n in range(MOST_CHANGES + 2)]
    asked = only_asked(scene_of(asks(*many)))
    assert len(asked["also"]) == MOST_CHANGES - 1  # type: ignore[arg-type]
    long = [put(f"n{n}", "x" * 1_000, f"c{n}") for n in range(5)]
    asked = only_asked(scene_of(asks(*long)))
    assert len(str(asked["summary"])) <= MOST_SUMMARY_CHARS
    assert len(asked["also"]) == 2  # type: ignore[arg-type]


def test_the_card_takes_the_strictest_yes_among_its_changes() -> None:
    assert strictest([None, None]) is None
    assert strictest([None, "cannot_undo", "others_see"]) == "others_see"
    assert strictest(["others_see", "outside_text"]) == "outside_text"
    tables = with_rules(ASK_PUT, Rule("ask_launch", "ask", tool="launch"))
    launch = ToolCallPart("c2", "launch", {"what": "kite"})
    scene = scene_of(asks(THREE[0], launch))

    async def body(scene: Scene) -> None:
        await scene.say(typed("m1", "Change them.", AT))
        await scene.turn(tables)

    (asked,) = of_type(acted(scene, body), "approval_asked")
    assert asked.payload["code_reason"] == "cannot_undo"


def test_one_that_fails_does_not_stop_the_rest() -> None:
    box = Mail(refused=None)
    loop = mail_loop(box, asks(mail("One.", "c1"), mail("Two.", "c2")))
    chat = Morning(loop, box)
    box.no_plans = []

    async def scenario() -> Sequence[Event]:
        await chat.asked()
        box.no_plans = [Failure("unavailable", "none", "Not now.", "test")]
        await chat.yes_after(1)
        assert isinstance(await chat.turn(), TurnEnd)
        return await chat.events()

    events = asyncio.run(scenario())
    assert [each["is_error"] for each in results(events)] == [True, False]
    assert box.sent == ["Two."]


def test_a_late_yes_holds_for_each_change_of_its_card_once() -> None:
    box = Mail(refused=None)
    both = (mail("One.", "c1"), mail("Two.", "c2"))
    again = asks(mail("One.", "c3"), mail("Two.", "c4"))
    more = asks(mail("Two.", "c5"))
    chat = Morning(mail_loop(box, asks(*both), asks(listing("look")), again, more), box)

    async def scenario() -> Sequence[Event]:
        await chat.asked()
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), Waiting)
        return await chat.events()

    events = asyncio.run(scenario())
    assert [each.get("harness") for each in results(events)][:2] == ["late_yes"] * 2
    assert box.sent == ["One.", "Two."]
    assert len(of_type(events, "approval_asked")) == 2


def test_a_change_with_a_late_yes_of_its_own_joins_no_card() -> None:
    # Joined, it would be asked about a second time.
    box = Mail(refused=None)
    both = asks(mail("New.", "c2"), mail("One.", "c3"))
    chat = Morning(
        mail_loop(box, asks(mail("One.", "c1")), asks(listing("look")), both), box
    )

    async def scenario() -> Sequence[Event]:
        await chat.asked()
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), Waiting)
        return await chat.events()

    asked = of_type(asyncio.run(scenario()), "approval_asked")
    assert len(asked) == 2
    assert "also" not in asked[1].payload


def test_a_rule_is_tried_against_each_change_of_a_card() -> None:
    events = acted(scene_of(asks(*THREE)), asked_then("no"))
    found = past_questions(events)
    assert [each.args["name"] for each in found] == ["a", "b", "c"]
    assert {each.answer for each in found} == {"no"}
    assert len({each.id for each in found}) == 1
