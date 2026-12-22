"""Each model call's span holds exactly the request the model was sent."""

import asyncio
import dataclasses
from collections.abc import Sequence

import pytest

from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.core.rebuilt_request import NOT_KEPT, NOT_THE_SAME
from lamplighter.core.span_requests import GONE, with_requests
from lamplighter.ports import (
    BlobStore,
    Event,
    EventLog,
    Failure,
    ModelContent,
    ModelRequest,
    Span,
)
from tests.link.test_record_sent import SESSION, two_steps
from tests.model_by_request import ModelByRequest
from tests.projector_kit import BUSY, ListedLog
from tests.question_kit import DONE, Scene, acted, asks, scene_of
from tests.run_history import inbound
from tests.span_checks import log_spans
from tests.test_from_step import first_run, own_events, re_run, requests_of
from tests.test_shadow_run import note


def sent_in(
    log: EventLog, blobs: BlobStore, events: Sequence[Event]
) -> list[ModelContent]:
    """Give the content of each model call's span of `events`, in log order."""
    spans = asyncio.run(with_requests(log, blobs, log_spans(events)))
    assert not isinstance(spans, Failure), spans
    return contents(spans)


def contents(spans: Sequence[Span]) -> list[ModelContent]:
    return [s.content for s in spans if isinstance(s.content, ModelContent)]


def shows(content: ModelContent, request: ModelRequest) -> bool:
    """Say whether the content is the request, part by part."""
    return content.not_shown is None and (
        (content.system, content.messages, content.tools)
        == (request.system, request.messages, request.tools)
    )


def a_chat() -> tuple[InMemoryBlobStore, tuple[Event, ...], ModelByRequest]:
    loop, model = two_steps(inbound("n1", "What time is it?"))
    return loop.blobs, asyncio.run(loop.events(SESSION)), model


def test_each_model_call_holds_the_request_the_model_was_sent() -> None:
    blobs, events, model = a_chat()

    found = sent_in(ListedLog(events), blobs, events)

    assert len(found) == len(model.requests) == 2
    assert all(map(shows, found, model.requests))
    assert found[0].messages != found[1].messages


def test_a_session_is_read_once_however_many_calls_it_made() -> None:
    blobs, events, _ = a_chat()
    log = ListedLog(events)

    sent_in(log, blobs, events)

    assert log.reads == 1


def test_a_re_run_from_a_step_holds_what_its_turn_saw() -> None:
    scene = scene_of(asks(note("n1")), asks(note("n2")), DONE, DONE)
    found: list[ModelContent] = []

    async def body(scene: Scene) -> None:
        await first_run(scene)
        session_id, _ = await re_run(scene, 2)
        own = await own_events(scene, session_id)
        deps = scene.loop.deps
        spans = await with_requests(deps.log, deps.blobs, log_spans(own))
        assert not isinstance(spans, Failure), spans
        found.extend(contents(spans))

    acted(scene, body)

    (content,) = found
    # Its own log holds none of the first run's past, which the model saw.
    assert shows(content, requests_of(scene)[3])
    assert len(content.messages) > 1


def test_a_request_that_cannot_be_built_again_says_why() -> None:
    blobs, events, _ = a_chat()

    def changed(**fields: object) -> list[Event]:
        return [
            dataclasses.replace(event, payload={**event.payload, **fields})  # pyright: ignore[reportArgumentType]
            if event.type == "model_request"
            else event
            for event in events
        ]

    old = changed(built_under=None)
    other_code = changed(size_bytes=1)

    assert [c.not_shown for c in sent_in(ListedLog(old), blobs, old)] == [NOT_KEPT] * 2
    shown = sent_in(ListedLog(other_code), blobs, other_code)
    assert [c.not_shown for c in shown] == [NOT_THE_SAME] * 2
    assert all(c.system == c.messages == c.tools == () for c in shown)
    assert all(c.reply is not None for c in shown)


def test_a_missing_blob_is_said_in_the_span_and_stops_nothing() -> None:
    _, events, _ = a_chat()

    found = sent_in(ListedLog(events), InMemoryBlobStore(1_000), events)

    for content in found:
        assert content.not_shown is not None
        assert content.not_shown.startswith("What this step was shown under could not")


def test_a_chat_deleted_before_its_trace_was_sent_says_so() -> None:
    blobs, events, _ = a_chat()

    found = sent_in(ListedLog([]), blobs, events)

    assert [content.not_shown for content in found] == [GONE] * 2


def test_a_log_that_cannot_be_read_fails_so_the_batch_is_tried_again() -> None:
    blobs, events, _ = a_chat()
    log = ListedLog(events)
    log.fail_next_read(BUSY)

    found = asyncio.run(with_requests(log, blobs, log_spans(events)))

    assert found == BUSY


@pytest.mark.parametrize("calls", [0, 1])
def test_the_loop_beside_it_gets_its_turn_between_two_builds(calls: int) -> None:
    blobs, events, _ = a_chat()
    order: list[str] = []

    async def beside() -> None:
        order.append("beside")

    async def both() -> None:
        other = asyncio.ensure_future(beside())
        whole = [made for made in log_spans(events) if made.asked is not None][:calls]
        await with_requests(ListedLog(events), blobs, whole)
        order.append("built")
        await other

    asyncio.run(both())

    assert order == (["beside", "built"] if calls else ["built", "beside"])
