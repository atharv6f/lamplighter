"""What a comment's helper on a model on this Mac wrote stays with that model."""

import asyncio
import dataclasses
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader
from lamplighter.core import run_turn
from lamplighter.core.artifact_known import ArtifactReader, may_know_artifact
from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.core.event_types import CHAT_SENT_OUT, READ_VERSION
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    RUN_STARTED,
    ArtifactHead,
    ByRun,
    Failure,
    NewEvent,
    side_log_id,
)
from tests import comment_kit
from tests.artifact_kit import ids, new, text
from tests.comment_kit import Desk, PlainForm
from tests.ladder_kit import on_this_mac
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.sheet_kit import NO_EXCEL
from tests.test_comment_desk import made
from tests.test_run_rules import DONE

PLAN = "a-00000000000b"
(PART,) = ids(9)


@pytest.fixture
def desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Desk:
    monkeypatch.setattr(comment_kit, "ARTIFACT", PLAN)
    return made(tmp_path)


async def _chat_made_plan(desk: Desk, kept_here: bool) -> None:
    """Have the chat make the document that the comments are on."""
    plan = dataclasses.replace(
        new(text(9, "Bring bread."), artifact_id=PLAN),
        by=ByRun(SESSION, "run-1"),
        asker="kept_run" if kept_here else "run",
    )
    assert not isinstance(await desk.world.store.make(plan), Failure)


async def _commented(desk: Desk, number: int, spec: RunSpec) -> str:
    """Comment from beside the chat, and wait for the helper's answer."""
    desk.spec = spec
    comment = await desk.add(number, "Louder", PART, chat=SESSION)
    await desk.until_answered()
    return comment


async def _send_out(desk: Desk) -> None:
    """Give your yes to send the chat to a model elsewhere."""
    yes = NewEvent(
        CHAT_SENT_OUT,
        READ_VERSION[CHAT_SENT_OUT],
        {"session": SESSION, "client": "Made-up Mac app"},
        "2030-01-01T00:00:00.000Z",
    )
    await desk.loop.log.append(side_log_id(SESSION), [yes], 0)


def _parts(desk: Desk) -> ArtifactParts:
    world = desk.world
    return ArtifactParts(
        world.store,
        world.library,
        world.comments,
        {"document": PlainForm()},
        FakeWorkbookReader(),
        FakeWordReader(),
        NO_EXCEL,
    )


async def _knows(desk: Desk) -> bool:
    """Say whether the chat, on a model elsewhere, may read the document."""
    head = await desk.world.library.head(PLAN)
    assert isinstance(head, ArtifactHead)
    reader = ArtifactReader(SESSION, False, {})
    known = await may_know_artifact(_parts(desk), head, reader, desk.loop.log)
    assert isinstance(known, bool)
    return known


async def _next_message(desk: Desk) -> Sequence[object]:
    """Say something in the chat on a model elsewhere, and give what it was sent."""
    model = ModelByRequest(lambda request: DONE)
    loop = in_memory(model)
    loop.artifacts, loop.log = _parts(desk), desk.loop.log
    await loop.inbox.accept(inbound("m-next"))
    await run_turn(SESSION, SPEC, loop.deps)
    assert model.requests
    return [request.messages for request in model.requests]


def test_a_chat_elsewhere_gets_nothing_a_helper_here_wrote_in_its_document(
    desk: Desk,
) -> None:
    async def scenario() -> None:
        await _chat_made_plan(desk, kept_here=False)
        assert await _knows(desk)
        comment = await _commented(desk, 1, on_this_mac(SPEC, kept_here=False))
        started = [e for e in await desk.helper(comment) if e.type == RUN_STARTED]
        assert [e.payload["kept_here"] for e in started] == [True]
        assert not await _knows(desk)
        assert "louder now" not in repr(await _next_message(desk))

    asyncio.run(scenario())


def test_an_answer_that_changed_nothing_is_kept_from_a_chat_elsewhere_too(
    desk: Desk,
) -> None:
    async def scenario() -> None:
        await _chat_made_plan(desk, kept_here=False)
        desk.spec = on_this_mac(SPEC, kept_here=False)
        await desk.add(1, "Which bread?", PART, chat=SESSION)
        await desk.until_answered()
        # Nothing in the document is the helper's, so the chat still knows it.
        assert await _knows(desk)
        assert "Any bread will do" not in repr(await _next_message(desk))

    asyncio.run(scenario())


def test_your_yes_for_the_chat_sends_what_its_helpers_wrote_before_it(
    desk: Desk,
) -> None:
    async def scenario() -> None:
        await _chat_made_plan(desk, kept_here=False)
        await _commented(desk, 1, on_this_mac(SPEC, kept_here=False))
        await _send_out(desk)
        assert await _knows(desk)
        assert "louder now" in repr(await _next_message(desk))

    asyncio.run(scenario())


def test_a_comment_from_a_chat_you_sent_out_is_answered_elsewhere(desk: Desk) -> None:
    async def scenario() -> None:
        await _chat_made_plan(desk, kept_here=True)
        await _send_out(desk)
        comment = await _commented(desk, 1, SPEC)
        assert "louder now" in repr((await desk.comment(comment)).lines[-1])

    asyncio.run(scenario())
