"""The worker parks a run that holds a call, and wakes it when the hold goes off."""

import asyncio

from lamplighter.ports import Failure
from tests.question_kit import asks, of_type, scene_of, send
from tests.test_keep_here import HERE
from tests.test_service_worker import AT_1, AT_2, Service, chat


def held_service() -> tuple[Service, list[bool], list[str]]:
    scene = scene_of(asks(send("news")))
    on = [True]
    scene.loop.keep_here = lambda: on[0]
    made = Service(scene.loop, spec=HERE)
    # The run is kept here, and asks the model this scene has.
    made.private_deps = made.deps
    return made, on, scene.sent


async def held(made: Service) -> None:
    await made.say(chat("n1", "sess-a", "telegram", AT_1))
    await made.work_until(lambda: bool(made.ready.parked))


def test_a_run_that_holds_a_call_is_parked_with_no_time_and_no_question() -> None:
    made, _on, sent = held_service()

    async def scenario() -> None:
        await held(made)
        # Nothing else wakes it: no time passes it, and no question is shown.
        await made.work_until(lambda: False, most_s=120)

    asyncio.run(scenario())
    assert made.ready.parked == {"sess-a": None}
    assert made.questions.of("sess-a") is None
    assert sent == []


def test_the_held_run_is_woken_once_the_hold_goes_off_and_its_call_runs() -> None:
    # The test above shows nothing else wakes it.
    made, on, sent = held_service()

    async def scenario() -> None:
        await held(made)
        on[0] = False
        await made.work_until(lambda: not made.ready.parked and bool(sent), most_s=60)

    asyncio.run(scenario())
    assert sent == ["news"]


def test_a_message_to_a_held_session_wakes_it_and_sets_the_call_aside() -> None:
    made, _on, sent = held_service()

    async def scenario() -> None:
        await held(made)
        await made.say(chat("n2", "sess-a", "telegram", AT_2))
        await made.work_until(lambda: not made.ready.parked, most_s=60)
        await made.work_until(lambda: False, most_s=30)

    asyncio.run(scenario())
    events = asyncio.run(made.loop.events("sess-a"))
    assert not isinstance(events, Failure)
    harness = [e.payload.get("harness") for e in of_type(events, "tool_result")]
    assert harness == ["superseded"]
    assert sent == []
