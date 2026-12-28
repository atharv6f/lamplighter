"""A run answers as its first message says: how hard it thinks, and on what model."""

import asyncio
import dataclasses

import pytest

from lamplighter.core import NamedModel
from lamplighter.core.harness_texts import answer_style_note
from lamplighter.core.session_answering import answering_as, how_run_answers
from lamplighter.ports import Event, Failure, HowToAnswer, TextPart, to_plain
from tests.ladder_kit import FRONTIER, LADDER, LOCAL
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, of_type, scene_of
from tests.run_history import PRICES, SPEC, History, inbound
from tests.test_service_worker import AT_1, Service, chat

(MODEL,) = SPEC.models
STEPS = dataclasses.replace(
    MODEL.profile, efforts=("low", "medium", "high"), usual_effort="medium"
)
SPEC_WITH_STEPS = dataclasses.replace(
    SPEC, models=(NamedModel(MODEL.name, STEPS, PRICES),)
)


@pytest.mark.parametrize(
    ("how", "effort", "thinking"),
    [
        (None, None, "normal"),
        (HowToAnswer(thinking="deep", answers="short"), "high", "deep"),
        # The model has nothing above its deep.
        (HowToAnswer(thinking="max"), "high", "deep"),
    ],
)
def test_the_model_is_told_what_the_message_says(
    how: HowToAnswer | None, effort: str | None, thinking: str
) -> None:
    scene = scene_of(DONE)
    model = scene.loop.model
    assert isinstance(model, ModelByRequest)
    made = Service(scene.loop, spec=SPEC_WITH_STEPS)

    async def scenario() -> tuple[Event, ...]:
        await made.say(dataclasses.replace(chat("n1", "sess-a", "mac", AT_1), how=how))
        await made.work_until(lambda: bool(model.requests), most_s=60)
        events = await made.loop.events("sess-a")
        assert not isinstance(events, Failure), events
        return tuple(events)

    events = asyncio.run(scenario())
    (asked,) = model.requests
    assert asked.effort == effort
    (saved,) = of_type(events, "model_request")
    assert (saved.payload.get("effort"), saved.payload.get("thinking")) == (
        effort,
        thinking,
    )
    said = asked.messages[-1].parts[-1]
    assert isinstance(said, TextPart)
    note = how is not None and how.answers == "short"
    assert said.text.startswith(answer_style_note("short")) == note


def test_an_open_run_goes_on_as_it_began_whatever_waits() -> None:
    history = History().start("One.", "m1")
    first = HowToAnswer(thinking="deep", model="local")
    said = history.events[-1]
    history.events[-1] = dataclasses.replace(
        said, payload={**said.payload, "how": to_plain(first)}
    )
    history.said("And this.", "m2")
    waits = [dataclasses.replace(inbound("m3"), how=HowToAnswer(thinking="quick"))]
    assert how_run_answers(history.events, waits) == first
    history.answered()
    assert how_run_answers(history.events, waits) == HowToAnswer(thinking="quick")
    assert how_run_answers(history.events, []) == HowToAnswer()


def test_a_run_may_have_a_model_of_its_own_beside_the_chat_s() -> None:
    how = HowToAnswer(thinking="quick", model=FRONTIER)
    once = answering_as(LADDER, LOCAL, how)
    assert once.thinking == "quick"
    assert [route.models[0] for route in once.routes if route.when == "always"] == [
        FRONTIER
    ]
    usual = answering_as(LADDER, LOCAL, HowToAnswer())
    assert [route.models[0] for route in usual.routes if route.when == "always"] == [
        LOCAL
    ]
