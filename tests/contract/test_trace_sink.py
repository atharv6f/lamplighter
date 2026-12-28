"""The promises of the trace sink port, checked on every sink."""

import asyncio
import dataclasses
import tempfile
from collections.abc import Callable, Coroutine, Generator
from pathlib import Path
from typing import Any

import httpx
import pytest

from lamplighter.adapters.in_memory import InMemoryTraceSink
from lamplighter.adapters.phoenix import PhoenixSink
from lamplighter.adapters.redacting import RedactingTraceSink
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.ports import (
    SESSION_ATTRIBUTE,
    Failure,
    Span,
    SpanKind,
    TracePlace,
    TraceSink,
)
from tests.one_phoenix_client import OnePhoenixClient
from tests.phoenix_process import running_phoenix
from tests.phoenix_stand_in import stand_in
from tests.redaction_kit import NO_SECRETS
from tests.trace_place_kit import OTHER_PLACE, PLACE

# What the store holds: the name of each span, by its id.
type Held = Callable[[], dict[str, str]]
# Where each trace is: the folder and the title it is filed under, by its id.
type Filed = Callable[[], dict[str, tuple[str, str]]]


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def in_memory() -> Generator[tuple[TraceSink, Held, Filed]]:
    sink = InMemoryTraceSink()
    yield (
        sink,
        lambda: {span.span_id: span.name for span in sink.held},
        lambda: _filed_in(sink),
    )


def redacting() -> Generator[tuple[TraceSink, Held, Filed]]:
    sink = InMemoryTraceSink()
    yield (
        RedactingTraceSink(sink, NO_SECRETS),
        lambda: {span.span_id: span.name for span in sink.held},
        lambda: _filed_in(sink),
    )


def _filed_in(sink: InMemoryTraceSink) -> dict[str, tuple[str, str]]:
    return {key: (at.folder, at.title) for key, at in sink.places.items()}


def _without_mark(filed: dict[str, tuple[str, str]]) -> dict[str, tuple[str, str]]:
    """Take the start of the chat's id off each session's name, to leave its title."""
    return {
        key: (project, name.rsplit(" (", 1)[0])
        for key, (project, name) in filed.items()
    }


def phoenix() -> Generator[tuple[TraceSink, Held, Filed]]:
    with stand_in() as server:
        yield (
            OnePhoenixClient(server.url),
            server.names,
            lambda: _without_mark(server.filed()),
        )


def real_phoenix() -> Generator[tuple[TraceSink, Held, Filed]]:
    with (
        tempfile.TemporaryDirectory() as folder,
        running_phoenix(Path(folder) / "phoenix") as made,
    ):
        yield (
            OnePhoenixClient(made.url),
            made.names,
            lambda: _without_mark(made.filed()),
        )


SINKS: list[Any] = [
    pytest.param(in_memory, id="in_memory"),
    pytest.param(redacting, id="redacting"),
    pytest.param(phoenix, id="phoenix_stand_in"),
    # A real Phoenix is started for each test, so the default run leaves it out.
    pytest.param(real_phoenix, id="real_phoenix", marks=pytest.mark.phoenix),
]


@pytest.fixture(params=SINKS)
def made(request: pytest.FixtureRequest) -> Generator[tuple[TraceSink, Held, Filed]]:
    yield from request.param()


TRACE = "0e9989490d36bd20896dd8df2ee81290"
OTHER_TRACE = "1e9989490d36bd20896dd8df2ee81290"
THIRD_TRACE = "2e9989490d36bd20896dd8df2ee81290"


def span(
    span_id: str,
    parent: str | None = None,
    kind: SpanKind = "step",
    name: str = "step 1",
    session: str = "sess-a",
    trace: str = TRACE,
) -> Span:
    return Span(
        trace_id=trace,
        span_id=span_id,
        parent_id=parent,
        name=name,
        kind=kind,
        start_ms=1_795_678_512_100,
        duration_ms=250,
        error=None,
        attributes={
            SESSION_ATTRIBUTE: session,
            "lamp.run_id": "run-1",
            "lamp.step": 1,
            "lamp.outside_text": True,
        },
    )


ROOT = span("a" * 16, kind="run", name="chat message")
STEP = span("b" * 16, parent=ROOT.span_id)
MODEL = span("c" * 16, parent=STEP.span_id, kind="model", name="model made-up-1")


def test_an_empty_batch_returns_none_and_reaches_nobody(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, held, _ = made

    assert run(sink.export([], PLACE)) is None
    assert held() == {}


def test_after_none_the_store_holds_every_span_of_the_batch(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, held, _ = made

    assert run(sink.export([ROOT, STEP, MODEL], PLACE)) is None
    assert held() == {s.span_id: s.name for s in (ROOT, STEP, MODEL)}


def test_the_same_batch_again_changes_nothing(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, held, _ = made
    assert run(sink.export([ROOT, STEP], PLACE)) is None

    assert run(sink.export([ROOT, STEP], PLACE)) is None
    assert run(sink.export([STEP], PLACE)) is None
    assert held() == {s.span_id: s.name for s in (ROOT, STEP)}


def test_a_known_id_with_other_content_keeps_the_first_copy(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, held, _ = made
    assert run(sink.export([STEP], PLACE)) is None
    other = dataclasses.replace(STEP, name="step 2", duration_ms=999)

    assert run(sink.export([other], PLACE)) is None
    assert held() == {STEP.span_id: STEP.name}


def test_a_child_may_come_first_and_a_parent_may_never_come(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, held, _ = made

    assert run(sink.export([MODEL], PLACE)) is None
    assert run(sink.export([STEP], PLACE)) is None
    assert held() == {s.span_id: s.name for s in (MODEL, STEP)}


def test_after_forget_the_store_holds_no_span_of_that_chat(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, held, _ = made
    # The trace with no run span is of a run that never ended.
    unended = span("d" * 16, parent="e" * 16, trace=OTHER_TRACE)
    others = span("f" * 16, session="sess-b", trace=THIRD_TRACE)
    assert run(sink.export([ROOT, STEP, unended], PLACE)) is None
    assert run(sink.export([others], OTHER_PLACE)) is None

    assert run(sink.forget("sess-a")) is None
    assert held() == {others.span_id: others.name}


def test_a_session_the_store_holds_nothing_of_is_forgotten_already(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, held, _ = made
    assert run(sink.export([ROOT], PLACE)) is None

    assert run(sink.forget("sess-b")) is None
    assert run(sink.forget("sess-a")) is None
    assert run(sink.forget("sess-a")) is None
    assert held() == {}


def test_spans_of_a_forgotten_session_sent_later_are_kept(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, held, _ = made
    assert run(sink.export([ROOT], PLACE)) is None
    assert run(sink.forget("sess-a")) is None

    assert run(sink.export([ROOT, STEP], PLACE)) is None
    assert held() == {s.span_id: s.name for s in (ROOT, STEP)}


MOVED = dataclasses.replace(PLACE, folder="Another folder")
RENAMED = dataclasses.replace(PLACE, title="A new name")


def test_a_new_trace_is_filed_at_the_place_given(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, _, filed = made
    helpers = span("d" * 16, session="helper-of-a", trace=OTHER_TRACE)
    others = span("f" * 16, session="sess-b", trace=THIRD_TRACE)
    assert run(sink.export([ROOT, helpers], PLACE)) is None
    assert run(sink.export([others], OTHER_PLACE)) is None

    assert filed() == {
        TRACE: ("Made-up folder", "A made-up chat"),
        OTHER_TRACE: ("Made-up folder", "A made-up chat"),
        THIRD_TRACE: ("Chats", "Another chat"),
    }


@pytest.mark.parametrize("new", [MOVED, RENAMED], ids=["moved", "renamed"])
def test_a_trace_held_elsewhere_stays_there_until_its_chat_is_cleared(
    made: tuple[TraceSink, Held, Filed], new: TracePlace
) -> None:
    sink, held, filed = made
    assert run(sink.export([STEP], PLACE)) is None

    assert run(sink.export([ROOT], new)) is None
    assert held() == {s.span_id: s.name for s in (ROOT, STEP)}
    assert filed() == {TRACE: ("Made-up folder", "A made-up chat")}

    assert run(sink.clear_other_places([TRACE], new)) is None
    assert held() == {}
    assert run(sink.export([ROOT, STEP], new)) is None
    assert held() == {s.span_id: s.name for s in (ROOT, STEP)}
    assert filed() == {TRACE: (new.folder, new.title)}


def test_clearing_takes_out_the_whole_chat_and_no_other(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, _, filed = made
    turn = span("d" * 16, trace=OTHER_TRACE)
    others = span("f" * 16, session="sess-b", trace=THIRD_TRACE)
    assert run(sink.export([ROOT, turn], PLACE)) is None
    assert run(sink.export([others], OTHER_PLACE)) is None

    assert run(sink.clear_other_places([TRACE], MOVED)) is None
    assert filed() == {THIRD_TRACE: ("Chats", "Another chat")}


def test_clearing_leaves_a_chat_that_is_at_the_place_already(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, held, _ = made
    assert run(sink.export([ROOT], PLACE)) is None

    assert run(sink.clear_other_places([TRACE, OTHER_TRACE], PLACE)) is None
    assert run(sink.clear_other_places([], PLACE)) is None
    assert held() == {ROOT.span_id: ROOT.name}


def test_a_moved_chat_is_forgotten_where_it_is_now(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, held, _ = made
    assert run(sink.export([ROOT], PLACE)) is None
    assert run(sink.clear_other_places([TRACE], MOVED)) is None
    assert run(sink.export([ROOT], MOVED)) is None

    assert run(sink.forget("sess-a")) is None
    assert held() == {}


def test_whether_it_leaves_this_mac_never_changes(
    made: tuple[TraceSink, Held, Filed],
) -> None:
    sink, _, _ = made
    first = sink.leaves_this_mac
    assert run(sink.export([ROOT], PLACE)) is None

    assert sink.leaves_this_mac == first
    assert not first


def leaving() -> list[TraceSink]:
    """Give each sink, set to send off this Mac."""
    address = "http://192.0.2.1:6006"
    phoenix = PhoenixSink(address, None, httpx.AsyncClient(), SystemClock())
    in_memory = InMemoryTraceSink(leaves_this_mac=True)
    return [phoenix, in_memory, RedactingTraceSink(in_memory, NO_SECRETS)]


def test_a_sink_that_leaves_this_mac_sends_nothing() -> None:
    for sink in leaving():
        assert sink.leaves_this_mac
        calls = (
            sink.export([ROOT], PLACE),
            sink.clear_other_places([TRACE], PLACE),
            sink.forget("sess-a"),
        )
        for failed in map(run, calls):
            assert isinstance(failed, Failure)
            assert (failed.kind, failed.effect) == ("denied", "none")
