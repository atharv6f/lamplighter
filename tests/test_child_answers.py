"""Only an answer to a child's open question reaches the child: the rest is yours."""

import asyncio
import dataclasses

from lamplighter.adapters import MadeUpWorld, ScriptedChannel
from lamplighter.adapters.in_memory import InMemoryConversations
from lamplighter.core import RunningSessions, SessionRoots
from lamplighter.core.approval_step import Waiting, answered_payload
from lamplighter.core.child_answers import to_open_child
from lamplighter.core.conversation_routing import RouteDeps
from lamplighter.core.event_types import APPROVAL_ANSWERED, READ_VERSION
from lamplighter.core.intake import ChatIntake, run_intake, take_from_chat
from lamplighter.ports import (
    DeliveryReceipt,
    Failure,
    Inbound,
    NewEvent,
    approval_code,
    inbound_event_id,
)
from lamplighter.ports.owner_records import PermissionMode
from tests.fake_clock import FakeClock
from tests.loop_kit import Loop
from tests.no_local_main import starts_elsewhere
from tests.no_pairing import no_pairing
from tests.run_history import AT, SESSION, inbound, stop
from tests.sub_run_kit import (
    POSTING_CHILD_TURNS,
    Children,
    deps_with,
    parent_loop,
    posting_tools,
    turn,
)

CHAT = "chat:5550123"
# The native id the child's question was sent under on the made-up chat.
SENT_AS = "5550123:7"


def _loop() -> Loop:
    return parent_loop(child=POSTING_CHILD_TURNS)


def _children(loop: Loop) -> Children:
    return Children(tools=posting_tools(MadeUpWorld(), loop.clock))


async def _child_asking(loop: Loop) -> Waiting:
    # The child reads a page, which taints it, then asks before its post.
    assert not isinstance(await loop.inbox.accept(inbound("m1")), Failure)
    waited = await turn(deps_with(loop, _children(loop)))
    assert isinstance(waited, Waiting) and waited.question.session_id != SESSION
    return waited


async def _to(loop: Loop, typed: Inbound) -> str:
    steered = await to_open_child(typed, SessionRoots(loop.log), loop.log)
    assert not isinstance(steered, Failure)
    return steered.conversation


def _ask_mode() -> PermissionMode:
    return "ask"


def _on_telegram(made: Inbound) -> Inbound:
    return dataclasses.replace(made, channel="telegram")


def test_a_yes_or_no_you_type_goes_to_the_childs_open_question() -> None:
    async def scenario() -> None:
        loop = _loop()
        child = (await _child_asking(loop)).question.session_id
        assert await _to(loop, inbound("a", "yes")) == child
        assert await _to(loop, inbound("b", " No\t")) == child

    asyncio.run(scenario())


def test_the_childs_code_goes_to_it_where_it_is_shown_and_nowhere_else() -> None:
    async def scenario() -> None:
        loop = _loop()
        waited = await _child_asking(loop)
        approval = waited.question.approval
        assert approval is not None and approval.needs_code
        code = approval_code(approval.approval_id)
        child = waited.question.session_id
        assert await _to(loop, _on_telegram(inbound("a", code))) == child
        wrong = "0000" if code != "0000" else "1111"
        assert await _to(loop, _on_telegram(inbound("b", wrong))) == SESSION
        # A terminal never shows the code, so there it is a message.
        assert await _to(loop, inbound("c", code)) == SESSION

    asyncio.run(scenario())


def test_any_other_message_and_outside_text_stay_your_sessions() -> None:
    async def scenario() -> None:
        loop = _loop()
        await _child_asking(loop)
        assert await _to(loop, inbound("a", "How long?")) == SESSION
        forwarded = dataclasses.replace(inbound("b", "yes"), outside=True)
        assert await _to(loop, forwarded) == SESSION
        letters = inbound("c", "yеs")  # The second letter is Cyrillic.
        assert await _to(loop, letters) == SESSION

    asyncio.run(scenario())


def test_a_row_routed_to_the_child_goes_to_its_root_unless_it_answers() -> None:
    # A reply to one of the child's messages is routed to the child.
    async def scenario() -> None:
        loop = _loop()
        child = (await _child_asking(loop)).question.session_id
        assert await _to(loop, inbound("a", "Which page is it?", child)) == SESSION
        assert await _to(loop, stop("b", child)) == SESSION
        outside = dataclasses.replace(inbound("c", "yes", child), outside=True)
        assert await _to(loop, outside) == SESSION
        assert await _to(loop, inbound("d", "yes", child)) == child
        # A press names its question, so it stays where routing put it.
        pressed = dataclasses.replace(
            inbound("e", "", child), kind="approval_answer", approval_id="x"
        )
        assert await _to(loop, pressed) == child

    asyncio.run(scenario())


def test_a_yes_once_the_childs_question_is_answered_is_yours() -> None:
    # Between the saved answer and the call's result, the call is still open.
    async def scenario() -> None:
        loop = _loop()
        waited = await _child_asking(loop)
        child = waited.question.session_id
        approval = waited.question.approval
        assert approval is not None
        events = await loop.events(child)
        answered = NewEvent(
            event_id=inbound_event_id("terminal", "y0"),
            type=APPROVAL_ANSWERED,
            v=READ_VERSION[APPROVAL_ANSWERED],
            payload=answered_payload(approval.approval_id, "yes", "you"),
            at=AT,
            run_id=events[-1].run_id,
            step=None,
            duration_ms=None,
            cause=inbound_event_id("terminal", "y0"),
        )
        assert not isinstance(
            await loop.log.append(child, (answered,), events[-1].seq), Failure
        )
        assert await _to(loop, inbound("a", "yes")) == SESSION

    asyncio.run(scenario())


def test_a_yes_with_no_child_asking_stays_your_sessions() -> None:
    async def scenario() -> None:
        loop = _loop()
        assert await _to(loop, inbound("a", "yes")) == SESSION
        outside = dataclasses.replace(inbound("m1", "Forwarded."), outside=True)
        assert not isinstance(await loop.inbox.accept(outside), Failure)
        # The parent's own question is open, and its answer is the parent's.
        # Under Ask, since under Auto a reader's start is a page read and is
        # not asked.
        deps = dataclasses.replace(
            deps_with(loop, _children(loop)), default_mode=_ask_mode
        )
        assert isinstance(await turn(deps), Waiting)
        assert await _to(loop, inbound("b", "yes")) == SESSION

    asyncio.run(scenario())


async def _pending(loop: Loop) -> dict[str, str]:
    rows = await loop.inbox.pending()
    assert not isinstance(rows, Failure)
    return {row.inbound.native_id: row.inbound.conversation for row in rows}


def test_the_terminals_intake_sends_your_yes_to_the_child_and_the_rest_to_you() -> None:
    async def scenario() -> None:
        loop = _loop()
        child = (await _child_asking(loop)).question.session_id
        typed = [inbound("a", "yes"), inbound("b", "How long?")]
        channel = ScriptedChannel(typed, FakeClock())
        failed = await run_intake(
            channel, loop.inbox, loop.log, RunningSessions(), lambda: None, lambda: None
        )
        assert failed is None
        assert await _pending(loop) == {"a": child, "b": SESSION}

    asyncio.run(scenario())


def test_a_chats_reply_to_the_childs_question_is_yours_and_its_code_the_childs() -> (
    None
):
    async def scenario() -> None:
        loop = _loop()
        waited = await _child_asking(loop)
        child = waited.question.session_id
        approval = waited.question.approval
        assert approval is not None
        due = await loop.outbox.due()
        assert not isinstance(due, Failure)
        (question,) = [out for out in due if out.session_id == child]
        assert await loop.outbox.start_send(question.out_id) is None
        receipt = DeliveryReceipt(at=AT, channel="telegram", native_ids=(SENT_AS,))
        assert await loop.outbox.mark_sent(question.out_id, receipt) is None
        conversations = InMemoryConversations()
        assert await conversations.set_current("telegram", CHAT, SESSION) is None
        intake = _chat_intake(loop, conversations)
        chat = [
            dataclasses.replace(_chat("a", "Which page is it?"), reply_to=SENT_AS),
            _chat("b", approval_code(approval.approval_id)),
        ]
        for message in chat:
            assert await take_from_chat(message, intake) is None
        assert await _pending(loop) == {"a": SESSION, "b": child}

    asyncio.run(scenario())


def _chat(native_id: str, text: str) -> Inbound:
    return _on_telegram(
        dataclasses.replace(inbound(native_id, text), conversation=CHAT)
    )


def _chat_intake(loop: Loop, conversations: InMemoryConversations) -> ChatIntake:
    async def status() -> str:
        return "Made-up status."

    async def tell(text: str) -> None:
        del text

    return ChatIntake(
        channel=ScriptedChannel([], FakeClock()),
        inbox=loop.inbox,
        log=loop.log,
        routes=RouteDeps(
            outbox=loop.outbox,
            inbox=loop.inbox,
            conversations=conversations,
            open_questions=lambda: [],
            working_for=lambda channel: (),
            channel_of=_nowhere,
        ),
        running=RunningSessions(),
        wake=lambda: None,
        tell=tell,
        status=status,
        workspaces=status,
        roots=SessionRoots(loop.log),
        default_branches={},
        pairing=no_pairing,
        starts_here=starts_elsewhere,
    )


async def _nowhere(session_id: str) -> str | None:
    # No question is open, so no session's channel is asked for.
    return None
