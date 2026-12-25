"""The service carries a sub-run's child inside its root, and asks in its chat."""

import asyncio
import dataclasses

import pytest

from lamplighter.adapters import MadeUpWorld
from lamplighter.core import (
    Deps,
    RunningSessions,
    RunSpec,
    SessionRoots,
    Turned,
    run_turn,
    worker,
)
from lamplighter.core.button_answers import NOT_OPEN_ANSWER
from lamplighter.core.child_answers import to_open_child
from lamplighter.ports import RUN_END, Channel, Failure, Inbound
from tests.run_history import SESSION, changed, inbound, stop
from tests.sub_run_kit import (
    PARENT_SPEC,
    POSTING_CHILD_TURNS,
    ChildLoop,
    Children,
    child_loop,
    of_type,
    parent_loop,
    posting_tools,
)
from tests.test_service_worker import SCREEN_CHANNEL, Service

USER = "user_message"
ASKED_BY = "[Asked by a read_pages sub-run of your session.]"


class RootsOnly(Service):
    """A service whose one screen shows the root session, as a chat's would."""

    def pick(self, channel: str, session_id: str) -> Channel | None:
        del channel
        return self.screen if session_id == SESSION else None


def _said(message: Inbound) -> Inbound:
    # On a made-up channel the service pushes to, so the test sees what is sent.
    return dataclasses.replace(message, channel=SCREEN_CHANNEL)


def _posting() -> ChildLoop:
    # The child reads a page, then asks before it posts.
    loop = parent_loop(child=POSTING_CHILD_TURNS)
    return child_loop(loop, Children(tools=posting_tools(MadeUpWorld(), loop.clock)))


def _service(loop: ChildLoop | None = None) -> Service:
    return RootsOnly(loop or _posting(), spec=PARENT_SPEC)


async def _typed(
    made: Service, native_id: str, text: str, session: str = SESSION
) -> None:
    # A line you type, as its intake saves it.
    typed = _said(inbound(native_id, text, session))
    steered = await to_open_child(typed, SessionRoots(made.loop.log), made.loop.log)
    assert not isinstance(steered, Failure)
    await made.say(steered)


async def _until_the_child_asks(made: Service) -> str:
    await made.say(_said(inbound("m1", "How much is the lamp?")))
    await made.work_until(lambda: len(made.screen.sent) == 1)
    asked = made.screen.sent[0]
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
        await made.work_until(lambda: len(made.screen.sent) == 2)
        (child_end,) = of_type(await made.events(child), RUN_END)
        assert child_end.payload["reason"] == "done"

    asyncio.run(scenario())
    reply = made.screen.sent[1]
    assert reply.kind == "reply" and reply.session_id == SESSION


def test_a_message_to_a_root_that_waits_on_its_child_waits_for_the_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A root carried on for a message it cannot take yet would be carried on
    # again and again, for nothing.
    made = _service()
    turns: list[str] = []

    async def counted(session_id: str, spec: RunSpec, deps: Deps) -> Turned:
        turns.append(session_id)
        return await run_turn(session_id, spec, deps)

    monkeypatch.setattr(worker, "run_turn", counted)

    async def scenario() -> None:
        child = await _until_the_child_asks(made)
        before = len(await made.events(child))
        turns.clear()
        await _typed(made, "m2", "How long will it take?")
        # A reply to the child's question is routed to the child, and is
        # still yours.
        await _typed(made, "m3", "Which page is it?", child)
        made.worker.wake.wake()
        await made.work_until(lambda: False, most_s=120)
        assert turns == []
        assert len(await made.events(child)) == before
        waiting = [r.inbound for r in await made.loop.pending()]
        assert [(w.native_id, w.conversation) for w in waiting] == [
            ("m2", SESSION),
            ("m3", SESSION),
        ]
        await _typed(made, "y2", "yes")
        await made.work_until(lambda: len(made.screen.sent) == 2)
        # Once the child is done, the parent's open run takes your messages.
        assert await made.loop.pending() == ()
        said = [e.payload["text"] for e in of_type(await made.events(SESSION), USER)]
        assert said[-2:] == ["How long will it take?", "Which page is it?"]

    asyncio.run(scenario())
    assert made.screen.sent[1].kind == "reply"


@pytest.mark.parametrize(
    "row",
    [stop("stop1"), changed("m2", "How much is the desk?", of="m1")],
    ids=["a stop", "a changed message"],
)
def test_a_row_that_ends_a_root_that_waits_on_its_child_stops_both(
    row: Inbound,
) -> None:
    made = _service()

    async def scenario() -> str:
        child = await _until_the_child_asks(made)
        (first,) = of_type(await made.events(SESSION), USER)
        of = None if row.replaces is None else first.event_id
        await made.say(_said(dataclasses.replace(row, replaces=of)))
        made.loop.running.ask_stop(SESSION)
        await made.work_until(lambda: len(made.screen.sent) == 2)
        return child

    child = asyncio.run(scenario())

    async def ends() -> list[str]:
        events = await made.events(child)
        return [str(e.payload["reason"]) for e in of_type(events, RUN_END)]

    assert asyncio.run(ends()) == ["cancelled"]


def test_an_answer_waiting_when_a_stop_ends_the_child_gets_a_notice() -> None:
    made = _service()

    async def scenario() -> str:
        child = await _until_the_child_asks(made)
        # Your yes is steered to the child, and your stop comes before its pass.
        await _typed(made, "y2", "yes")
        await made.say(_said(stop("stop1")))
        made.loop.running.ask_stop(SESSION)
        await made.work_until(lambda: len(made.screen.sent) == 3)
        assert await made.loop.pending() == ()
        return child

    child = asyncio.run(scenario())
    told = [out.text for out in made.screen.sent[1:]]
    assert NOT_OPEN_ANSWER in told
    assert all(out.session_id == SESSION for out in made.screen.sent[1:])

    async def ends() -> list[str]:
        events = await made.events(child)
        return [str(e.payload["reason"]) for e in of_type(events, RUN_END)]

    assert asyncio.run(ends()) == ["cancelled"]


def test_a_second_yes_for_the_child_is_no_message_to_its_model() -> None:
    made = _service()

    async def scenario() -> str:
        child = await _until_the_child_asks(made)
        # Both are steered while the question is open, and the first answers it.
        await _typed(made, "y2", "yes")
        await _typed(made, "y3", "yes")
        await made.work_until(lambda: len(made.screen.sent) == 3)
        assert await made.loop.pending() == ()
        return child

    child = asyncio.run(scenario())
    kinds = [(out.kind, out.text) for out in made.screen.sent[1:]]
    assert ("notice", NOT_OPEN_ANSWER) in kinds
    assert [kind for kind, _ in kinds].count("reply") == 1

    async def said() -> list[object]:
        events = await made.events(child)
        return [e.payload["text"] for e in of_type(events, USER)]

    # The child's one message is its brief.
    (brief,) = asyncio.run(said())
    assert brief != "yes"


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


def test_an_answer_for_a_child_that_is_done_is_used_up_with_a_notice() -> None:
    made = _service()

    async def scenario() -> None:
        child = await _until_the_child_asks(made)
        approval = made.screen.sent[0].approval
        assert approval is not None
        await _typed(made, "y2", "yes")
        await made.work_until(lambda: len(made.screen.sent) == 2)
        # A press of the old question's button, and a yes steered to the
        # child just as it ended.
        pressed = dataclasses.replace(
            _said(inbound("late1", "", child)),
            kind="approval_answer",
            approval_id=approval.approval_id,
            answer="yes",
        )
        await made.say(pressed, _said(inbound("late2", "yes", child)))
        await made.work_until(lambda: len(made.screen.sent) == 4)
        assert await made.loop.pending() == ()
        assert len(of_type(await made.events(child), RUN_END)) == 1

    asyncio.run(scenario())
    told = made.screen.sent[2:]
    assert [(out.kind, out.session_id) for out in told] == [("notice", SESSION)] * 2
    assert [out.text for out in told] == [
        "That question was already answered yes. This press changed nothing.",
        NOT_OPEN_ANSWER,
    ]
