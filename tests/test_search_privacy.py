"""A search that would send a private detail: refused once, then put to you."""

import dataclasses

import pytest

from lamplighter.adapters import (
    FakeNameFinder,
    MadeUpWorld,
    ScriptedReply,
    ScriptedTool,
    ScriptedTools,
    WorldTools,
)
from lamplighter.core import TurnEnd, Waiting
from lamplighter.ports import (
    Event,
    Failure,
    JsonObject,
    ToolCallPart,
    ToolResult,
    ToolSpec,
    utc_text,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import (
    DONE,
    Joined,
    Scene,
    acted,
    asks,
    of_type,
    results,
    typed,
)
from tests.run_history import SPEC, inbound
from tests.waiting_clock import JumpingClock

PHONE = "(415) 555-0134"
CARD = "4242 4242 4242 4242"
NOTES = f"Priya Raman, {PHONE}. Card {CARD}."
_QUERY: JsonObject = {"type": "object", "properties": {"query": {"type": "string"}}}
_READ: JsonObject = {"type": "object", "properties": {}}


def _search(query: str, call_id: str) -> ToolCallPart:
    return ToolCallPart(id=call_id, name="web_search", arguments={"query": query})


READ = ToolCallPart(id="r1", name="read_notes", arguments={})


def _scene(*replies: ScriptedReply) -> Scene:
    """A loop with a file of private notes, and a search that saves each query."""
    clock = JumpingClock()
    world = MadeUpWorld(texts={})
    sent: list[str] = []

    async def read_notes(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult(NOTES, is_error=False, effect="none")

    async def search(arguments: JsonObject) -> ToolResult:
        sent.append(str(arguments["query"]))
        return ToolResult("A made-up result.", is_error=False, effect="none")

    scripted = ScriptedTools(
        [
            ScriptedTool(ToolSpec("read_notes", "Read the notes.", _READ), read_notes),
            ScriptedTool(
                ToolSpec("web_search", "Search the web.", _QUERY),
                search,
                taints=True,
                outward=True,
                outside=True,
            ),
        ]
    )
    tools = Joined(WorldTools(world, clock), scripted)
    loop = in_memory(ModelByRequest(in_order(*replies, DONE, DONE, DONE)), clock, tools)
    return Scene(loop, world, tools, sent)


def _until_it_stops(scene: Scene, said: str) -> tuple[Event, ...]:
    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", said))
        assert not isinstance(await scene.turn(), Failure)

    return acted(scene, body)


def test_a_search_with_a_detail_from_a_file_is_refused_with_no_question() -> None:
    scene = _scene(
        asks(READ),
        asks(_search(f"who has {PHONE}", "s1")),
        asks(_search("area 415", "s2")),
    )
    events = _until_it_stops(scene, "Where does Priya live?")
    refused = results(events)[1]
    assert (refused["harness"], refused["rule_id"]) == ("denied", "private_detail")
    assert PHONE in str(refused["text"])
    assert "Do it again without that detail." in str(refused["text"])
    assert of_type(events, "approval_asked") == []
    assert scene.sent == ["area 415"]


def test_the_same_detail_sent_again_is_put_to_you_and_your_yes_covers_it() -> None:
    first, again = f"who has {PHONE}", "4155550134 owner"
    later = "4155550134 address"
    scene = _scene(
        asks(READ),
        asks(_search(first, "s1")),
        asks(_search(again, "s2")),
        asks(_search(later, "s3")),
    )

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Whose number is in the notes?"))
        assert isinstance(await scene.turn(), Waiting)
        assert scene.sent == []
        (asked,) = of_type(await scene.events(), "approval_asked")
        assert "It holds the phone number" in str(asked.payload["summary"])
        await scene.say(typed("m2", "yes", utc_text(scene.loop.clock.now())))
        assert not isinstance(await scene.turn(), Failure)

    events = acted(scene, body)
    assert scene.sent == [again, later]
    assert len(of_type(events, "approval_asked")) == 1


def test_a_full_name_from_a_file_is_refused_then_put_to_you() -> None:
    first, again = "priya raman reno", "Priya Raman address"
    scene = _scene(asks(READ), asks(_search(first, "s1")), asks(_search(again, "s2")))
    scene.loop.name_finder = FakeNameFinder("Priya Raman")

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Who is in the notes?"))
        assert isinstance(await scene.turn(), Waiting)

    events = acted(scene, body)
    assert "it holds the name Priya Raman, which" in str(results(events)[1]["text"])
    (asked,) = of_type(events, "approval_asked")
    assert "It holds the name Priya Raman" in str(asked.payload["summary"])
    assert scene.sent == []


def test_a_search_whose_names_cannot_be_looked_for_is_refused(
    caplog: pytest.LogCaptureFixture,
) -> None:
    finder = FakeNameFinder()
    finder.failure = Failure("unavailable", "none", "Made up: it broke.", "made up")
    unsure, other = "priya raman reno", "weather in reno"
    scene = _scene(asks(READ), asks(_search(unsure, "s1")), asks(_search(other, "s2")))
    scene.loop.name_finder = finder
    events = _until_it_stops(scene, "Who is in the notes?")
    refused = results(events)[1]
    assert (refused["harness"], refused["rule_id"]) == ("denied", "policy_error")
    assert scene.sent == [other]
    assert "it broke" in caplog.text


def test_a_number_you_typed_goes_out_at_once() -> None:
    query = f"who has {PHONE}"
    scene = _scene(asks(READ), asks(_search(query, "s1")))
    _until_it_stops(scene, f"Whose number is {PHONE}?")
    assert scene.sent == [query]


def test_a_card_number_is_never_sent_however_often_it_is_tried() -> None:
    tries = [asks(_search(f"{CARD} bank {n}", f"s{n}")) for n in range(3)]
    scene = _scene(asks(READ), *tries)
    events = _until_it_stops(scene, "Which bank is my card from?")
    assert scene.sent == []
    assert of_type(events, "approval_asked") == []
    refused = results(events)[1:]
    assert [each["rule_id"] for each in refused] == ["secret_detail"] * 3
    assert all(CARD not in str(each["text"]) for each in refused)


def test_a_trial_never_says_yes_to_a_private_detail() -> None:
    query = f"who has {PHONE}"
    scene = _scene(asks(READ), asks(_search(query, "s1")), asks(_search(query, "s2")))
    trial = dataclasses.replace(SPEC, kind="trial")

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Whose number is in the notes?"))
        assert isinstance(await scene.turn(trial), TurnEnd)

    (answered,) = of_type(acted(scene, body), "approval_answered")
    assert answered.payload["answer"] == "no"
    assert scene.sent == []
