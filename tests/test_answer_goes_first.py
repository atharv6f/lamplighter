"""Your answer goes first: the work of another chat stops for it between two steps."""

import asyncio
import dataclasses

from lamplighter.core.event_types import MODEL_REQUEST, TOOL_RESULT
from lamplighter.ports import RUN_END, Event, utc_text
from tests.question_kit import asks, page, put, scene_of
from tests.test_service_worker import ASKING, AT_1, AT_2, Service, chat

ASKED = "sess-a"
WORKING = "sess-b"


class TwoChats:
    """One chat waits for your answer while another works, a step at a time."""

    def __init__(self) -> None:
        self.scene = scene_of(asks(put("notes", "made-up")), asks(page("p1")))
        self.made = Service(self.scene.loop, spec=ASKING)

    async def ask_then_work(self) -> None:
        """Open the first chat's question, then have the other answer it as it works."""
        made = self.made
        await made.say(chat("n1", ASKED, "telegram", AT_1))
        await made.work_until(lambda: made.questions.of(ASKED) is not None)
        self.scene.tools.before_call = self._say_yes
        await made.say(chat("n2", WORKING, "telegram", AT_2))

    async def _say_yes(self) -> None:
        # Once, as the other chat's first call starts.
        self.scene.tools.before_call = None
        question = self.made.questions.of(ASKED)
        assert question is not None and question.approval is not None
        at = utc_text(self.made.loop.clock.now())
        pressed = dataclasses.replace(
            chat("p1", ASKED, "telegram", at),
            kind="approval_answer",
            approval_id=question.approval.approval_id,
            answer="yes",
        )
        await self.made.say(pressed)


def of_type(events: tuple[Event, ...], kind: str) -> list[Event]:
    return [event for event in events if event.type == kind]


def test_a_yes_runs_its_call_before_the_next_step_of_another_chat() -> None:
    chats = TwoChats()
    made = chats.made

    async def scenario() -> tuple[tuple[Event, ...], tuple[Event, ...]]:
        await chats.ask_then_work()
        await made.work_until(lambda: len(made.phone.sent) == 3)
        return await made.events(ASKED), await made.events(WORKING)

    asked, working = asyncio.run(scenario())
    assert chats.scene.world.texts == {"notes": "made-up"}
    ran = of_type(asked, TOOL_RESULT)[0]
    before, after = of_type(working, MODEL_REQUEST)[:2]
    assert before.pos < ran.pos < after.pos
    # The other chat's run went on from where it stopped, and ended as it would.
    (end,) = of_type(working, RUN_END)
    assert end.payload["reason"] == "done"
    assert end.run_id == before.run_id


def test_an_answer_no_turn_can_take_yet_holds_no_chat_up() -> None:
    chats = TwoChats()
    made = chats.made

    async def scenario() -> tuple[Event, ...]:
        await chats.ask_then_work()
        # Another worker has the first chat, so this one can't take its answer.
        made.session_lanes.claim(ASKED)
        await made.work_until(lambda: len(made.phone.sent) == 2)
        return await made.events(WORKING)

    (end,) = of_type(asyncio.run(scenario()), RUN_END)
    assert end.payload["reason"] == "done"
    assert chats.scene.world.texts == {}
