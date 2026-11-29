"""A yes, a no or the code you type goes to the question your child waits on."""

import asyncio
import dataclasses

from lamplighter.core.approval_step import Waiting
from lamplighter.core.child_answers import to_open_child
from lamplighter.ports import Failure, Inbound, approval_code
from tests.loop_kit import Loop
from tests.run_history import SESSION, inbound
from tests.sub_run_kit import Children, deps_with, parent_loop, turn


async def _child_asking(loop: Loop) -> Waiting:
    # Your message is outside text, so the parent asks first, then the child.
    outside = dataclasses.replace(inbound("m1", "Forwarded: the lamp."), outside=True)
    assert not isinstance(await loop.inbox.accept(outside), Failure)
    deps = deps_with(loop, Children())
    assert isinstance(await turn(deps), Waiting)
    assert not isinstance(await loop.inbox.accept(inbound("y1", "yes")), Failure)
    waited = await turn(deps)
    assert isinstance(waited, Waiting) and waited.question.session_id != SESSION
    return waited


async def _to(loop: Loop, typed: Inbound) -> str:
    steered = await to_open_child(typed, loop.log)
    assert not isinstance(steered, Failure)
    return steered.conversation


def test_a_yes_or_no_you_type_goes_to_the_childs_open_question() -> None:
    async def scenario() -> None:
        loop = parent_loop()
        child = (await _child_asking(loop)).question.session_id
        assert await _to(loop, inbound("a", "yes")) == child
        assert await _to(loop, inbound("b", " No\t")) == child

    asyncio.run(scenario())


def test_the_childs_code_goes_to_it_and_a_wrong_one_stays_yours() -> None:
    async def scenario() -> None:
        loop = parent_loop()
        waited = await _child_asking(loop)
        approval = waited.question.approval
        assert approval is not None and approval.needs_code
        code = approval_code(approval.approval_id)
        child = waited.question.session_id
        assert await _to(loop, inbound("a", code)) == child
        wrong = "0000" if code != "0000" else "1111"
        assert await _to(loop, inbound("b", wrong)) == SESSION

    asyncio.run(scenario())


def test_any_other_message_and_outside_text_stay_your_sessions() -> None:
    async def scenario() -> None:
        loop = parent_loop()
        await _child_asking(loop)
        assert await _to(loop, inbound("a", "How long?")) == SESSION
        forwarded = dataclasses.replace(inbound("b", "yes"), outside=True)
        assert await _to(loop, forwarded) == SESSION
        letters = inbound("c", "yеs")  # The second letter is Cyrillic.
        assert await _to(loop, letters) == SESSION

    asyncio.run(scenario())


def test_a_yes_with_no_child_asking_stays_your_sessions() -> None:
    async def scenario() -> None:
        loop = parent_loop()
        assert await _to(loop, inbound("a", "yes")) == SESSION
        outside = dataclasses.replace(inbound("m1", "Forwarded."), outside=True)
        assert not isinstance(await loop.inbox.accept(outside), Failure)
        # The parent's own question is open, and its answer is the parent's.
        assert isinstance(await turn(deps_with(loop, Children())), Waiting)
        assert await _to(loop, inbound("b", "yes")) == SESSION

    asyncio.run(scenario())
