"""The service carries a sub-run's child inside its root, and asks in its chat."""

import asyncio
import dataclasses

from lamplighter.core import RunningSessions
from lamplighter.core.child_answers import to_open_child
from lamplighter.ports import RUN_END, Channel, Failure
from tests.run_history import SESSION, inbound, stop
from tests.sub_run_kit import PARENT_SPEC, ChildLoop, child_loop, of_type, parent_loop
from tests.test_service_worker import Service

USER = "user_message"
ASKED_BY = "[Asked by a read_pages sub-run of your session.]"


class RootsOnly(Service):
    """A service whose one terminal is attached to the root session, as a chat's is."""

    def pick(self, channel: str, session_id: str) -> Channel | None:
        del channel
        return self.screen if session_id == SESSION else None


def _service(loop: ChildLoop | None = None) -> Service:
    return RootsOnly(loop or child_loop(parent_loop()), spec=PARENT_SPEC)


async def _typed(made: Service, native_id: str, text: str) -> None:
    # A line you type at the terminal, as its intake saves it.
    typed = inbound(native_id, text)
    steered = await to_open_child(typed, made.loop.log)
    assert not isinstance(steered, Failure)
    await made.say(steered)


async def _until_the_child_asks(made: Service) -> str:
    # Your message is outside text, so the parent's call is asked first and
    # the child, tainted from its start, asks for its outward read.
    outside = dataclasses.replace(inbound("m1", "Forwarded: the lamp."), outside=True)
    await made.say(outside)
    await made.work_until(lambda: len(made.screen.sent) == 1)
    await _typed(made, "y1", "yes")
    await made.work_until(lambda: len(made.screen.sent) == 2)
    asked = made.screen.sent[1]
    assert asked.kind == "approval_request" and asked.text.startswith(ASKED_BY)
    assert asked.approval is not None and not asked.approval.message_sets_aside
    # A code typed on a channel with buttons is routed to the child that
    # asked, and the status names the root.
    (open_,) = made.questions.for_routing()
    assert (open_.session_id, open_.root) == (asked.session_id, SESSION)
    return asked.session_id


def test_a_childs_question_is_shown_in_its_roots_chat_and_your_yes_reaches_it() -> None:
    made = _service()

    async def scenario() -> None:
        child = await _until_the_child_asks(made)
        assert child != SESSION and made.ready.parked.keys() == {SESSION}
        await _typed(made, "y2", "yes")
        await made.work_until(lambda: len(made.screen.sent) == 3)
        (child_end,) = of_type(await made.events(child), RUN_END)
        assert child_end.payload["reason"] == "done"

    asyncio.run(scenario())
    reply = made.screen.sent[2]
    assert reply.kind == "reply" and reply.session_id == SESSION


def test_a_message_to_a_root_that_waits_on_its_child_waits_for_the_child() -> None:
    # A root carried on for a message it cannot take yet would be carried on
    # again and again, for nothing.
    made = _service()

    async def scenario() -> None:
        child = await _until_the_child_asks(made)
        before = len(await made.events(child))
        turns: list[str] = []
        begin = made.ready.begin

        def counted(session_id: str) -> None:
            turns.append(session_id)
            begin(session_id)

        made.ready.begin = counted  # type: ignore[method-assign]  # counts turns
        await _typed(made, "m2", "How long will it take?")
        made.worker.wake.wake()
        await made.work_until(lambda: False, most_s=120)
        assert turns == []
        assert len(await made.events(child)) == before
        assert [r.inbound.native_id for r in await made.loop.pending()] == ["m2"]
        await _typed(made, "y2", "yes")
        await made.work_until(lambda: len(made.screen.sent) == 3)
        # Once the child is done, the parent's open run takes your message.
        assert await made.loop.pending() == ()
        said = [e.payload["text"] for e in of_type(await made.events(SESSION), USER)]
        assert said[-1] == "How long will it take?"

    asyncio.run(scenario())
    assert made.screen.sent[2].kind == "reply"


def test_a_stop_for_a_root_that_waits_on_its_child_stops_both() -> None:
    made = _service()

    async def scenario() -> str:
        child = await _until_the_child_asks(made)
        await made.say(stop("stop1"))
        made.loop.running.ask_stop(SESSION)
        await made.work_until(lambda: len(made.screen.sent) == 3)
        return child

    child = asyncio.run(scenario())

    async def ends() -> list[str]:
        events = await made.events(child)
        return [str(e.payload["reason"]) for e in of_type(events, RUN_END)]

    assert asyncio.run(ends()) == ["cancelled"]


def test_after_a_restart_the_root_carries_its_child_and_shows_its_question_again() -> (
    None
):
    first = _service()

    async def before() -> str:
        return await _until_the_child_asks(first)

    child = asyncio.run(before())
    # A new process: the same stores, nothing held in memory.
    loop = first.loop
    assert isinstance(loop, ChildLoop)
    made = _service(dataclasses.replace(loop, running=RunningSessions()))

    async def after() -> None:
        assert await made.worker.mark_unfinished() is None
        assert made.ready.is_ready(SESSION) and not made.ready.is_ready(child)
        await made.work_until(lambda: len(made.screen.sent) == 1)
        await _typed(made, "y2", "yes")
        await made.work_until(lambda: len(made.screen.sent) == 2)

    asyncio.run(after())
    again, reply = made.screen.sent
    assert again.session_id == child and again.maybe_duplicate
    assert reply.kind == "reply" and reply.session_id == SESSION


def test_a_row_for_a_child_whose_root_is_done_is_used_up() -> None:
    made = _service()

    async def scenario() -> None:
        child = await _until_the_child_asks(made)
        await _typed(made, "y2", "yes")
        await made.work_until(lambda: len(made.screen.sent) == 3)
        await made.say(inbound("late", "yes", child))
        made.worker.wake.wake()
        await made.work_until(lambda: False, most_s=60)
        assert await made.loop.pending() == ()
        assert len(of_type(await made.events(child), RUN_END)) == 1

    asyncio.run(scenario())
