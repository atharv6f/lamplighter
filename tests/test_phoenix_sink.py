"""The Phoenix sink against a stand-in server: what it sends, asks and answers."""

import asyncio
import dataclasses
import json
import re
import socket
from collections.abc import Callable, Sequence

import httpx
import pytest

from lamplighter.adapters.phoenix import PhoenixSink
from lamplighter.adapters.phoenix.sink import PRICES_READ_WITHIN_S
from lamplighter.ports import Failure, Span
from tests.fake_clock import FakeClock
from tests.phoenix_stand_in import StandIn, stand_in

TRACE = "0e9989490d36bd20896dd8df2ee81290"
MARKER = "secret marker from the server"


def made_span(number: int) -> Span:
    return Span(
        trace_id=TRACE,
        span_id=f"{number:016x}",
        parent_id=None if number == 0 else f"{0:016x}",
        name=f"step {number}",
        kind="run" if number == 0 else "step",
        start_ms=1_795_678_512_100 + number,
        duration_ms=5,
        error=None,
        attributes={"lamp.step": number},
    )


BATCH = [made_span(number) for number in range(3)]


@dataclasses.dataclass
class Sent:
    result: Failure | None
    clock: FakeClock


def export(
    url: str,
    spans: Sequence[Span] = BATCH,
    project: str = "lamplighter",
    limit_s: float = 10.0,
) -> Sent:
    clock = FakeClock()

    async def send() -> Failure | None:
        async with httpx.AsyncClient(trust_env=False) as http:
            sink = PhoenixSink(url, project, http, clock, request_limit_s=limit_s)
            return await sink.export(spans)

    return Sent(asyncio.run(send()), clock)


def forget(url: str, limit_s: float = 10.0) -> Failure | None:
    async def ask() -> Failure | None:
        async with httpx.AsyncClient(trust_env=False) as http:
            sink = PhoenixSink(
                url, "lamplighter", http, FakeClock(), request_limit_s=limit_s
            )
            return await sink.forget("sess-a")

    return asyncio.run(ask())


def failure_of(sent: Sent) -> Failure:
    assert isinstance(sent.result, Failure), sent.result
    return sent.result


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_the_send_is_one_post_of_protobuf_that_decodes_to_the_batch() -> None:
    with stand_in() as server:
        sent = export(server.url)
        [post] = server.posts()
        [request] = server.requests

    assert sent.result is None
    assert post.path == "/v1/traces"
    assert post.headers["content-type"] == "application/x-protobuf"
    assert "content-encoding" not in post.headers
    resource = {
        kept.key: kept.value.string_value
        for kept in request.resource_spans[0].resource.attributes
    }
    assert resource == {
        "service.name": "lamplighter",
        "openinference.project.name": "lamplighter",
    }
    [scope] = request.resource_spans[0].scope_spans
    assert [span.span_id.hex() for span in scope.spans] == [s.span_id for s in BATCH]


def test_the_questions_ask_for_at_most_50_ids_each_and_for_nothing_else() -> None:
    spans = [made_span(number) for number in range(130)]
    with stand_in() as server:
        sent = export(server.url, spans)
        questions = server.questions()

    assert sent.result is None
    assert [len(question.ids) for question in questions] == [50, 50, 30]
    assert [i for question in questions for i in question.ids] == [
        s.span_id for s in spans
    ]
    # A span's attributes hold whole prompts, so they are never asked back.
    assert all(b"attributes" not in question.body for question in questions)


def test_a_span_held_by_another_project_is_not_confirmed() -> None:
    with stand_in() as server:
        assert export(server.url, project="first").result is None
        failed = failure_of(export(server.url, project="second"))

    assert failed.message.startswith(
        "The trace store took the batch but does not show 3 of its spans in"
        " project second."
    )


def test_spans_never_shown_end_in_a_timeout_after_30_seconds() -> None:
    with stand_in() as server:
        server.script.never_shown = {BATCH[1].span_id, BATCH[2].span_id}
        sent = export(server.url)
        asked = [question.ids for question in server.questions()]
    failed = failure_of(sent)

    assert (failed.kind, failed.effect) == ("timeout", "unknown")
    assert failed.message.startswith(
        "The trace store took the batch but does not show 2 of its spans in"
        " project lamplighter."
    )
    assert sent.clock.slept[:7] == [0.05, 0.1, 0.2, 0.4, 0.8, 1.0, 1.0]
    assert 30 <= sum(sent.clock.slept) < 31
    assert asked[0] == [span.span_id for span in BATCH]
    assert all(ids == [BATCH[1].span_id, BATCH[2].span_id] for ids in asked[1:])


def test_spans_that_show_up_on_the_third_question_are_confirmed() -> None:
    held = {"spanId": BATCH[0].span_id, "project": {"name": "lamplighter"}}
    first = {"data": {"s0": held, "s1": None, "s2": None}}
    none = {"data": {"s0": None, "s1": None}}
    with stand_in() as server:
        server.script.question_bodies = [
            json.dumps(first).encode(),
            json.dumps(none).encode(),
        ]
        sent = export(server.url)
        asked = [question.ids for question in server.questions()]

    assert sent.result is None
    assert sent.clock.slept == [0.05, 0.1]
    assert asked[1] == asked[2] == [BATCH[1].span_id, BATCH[2].span_id]


def test_spans_not_stored_yet_are_asked_for_again() -> None:
    with stand_in() as server:
        server.script.hidden_for = 2
        sent = export(server.url)

    assert sent.result is None
    assert sent.clock.slept == [0.05, 0.1]


@pytest.mark.parametrize(
    ("status", "kind", "effect"),
    [
        (429, "unavailable", "unknown"),
        (502, "unavailable", "unknown"),
        (503, "unavailable", "unknown"),
        (504, "unavailable", "unknown"),
        (400, "invalid_input", "none"),
        (415, "invalid_input", "none"),
        (422, "invalid_input", "none"),
        (500, "fatal", "unknown"),
        (201, "fatal", "unknown"),
    ],
)
def test_each_answer_to_the_send_gives_its_kind(
    status: int, kind: str, effect: str
) -> None:
    with stand_in() as server:
        server.script.post_statuses = [status]
        failed = failure_of(export(server.url))
        questions = len(server.questions())

    assert (failed.kind, failed.effect) == (kind, effect)
    assert failed.message == f"The trace store answered {status}."
    assert questions == 0


@pytest.mark.parametrize("status", [400, 404, 429, 500, 503])
def test_an_answer_to_a_question_but_200_may_pass(status: int) -> None:
    with stand_in() as server:
        server.script.question_statuses = [status]
        server.script.question_bodies = [MARKER.encode()]
        failed = failure_of(export(server.url))

    assert (failed.kind, failed.effect) == ("unavailable", "unknown")
    assert failed.message == f"The trace store answered {status}."


@pytest.mark.parametrize(
    "body",
    [
        MARKER.encode(),
        b"\xff\xfe",
        b'{"rows": []}',
        b'{"data": null, "errors": [{"message": "No."}]}',
        b'{"data": []}',
        b'{"data": {"s0": {"id": "0000000000000000"}}}',
        b'{"data": {"s0": {"spanId": 7}}}',
        b'{"data": {"s0": 7}}',
        b"[]",
        b'{"data": {"s0": {"spanId": "0000000000000000", "n": ' + b"9" * 5000 + b"}}}",
        b"[" * 100_000,
    ],
)
def test_an_answer_that_cannot_be_read_is_fatal(body: bytes) -> None:
    with stand_in() as server:
        server.script.question_bodies = [body]
        failed = failure_of(export(server.url))

    assert (failed.kind, failed.effect) == ("fatal", "unknown")
    assert failed.message == "The trace store's answer cannot be read."


def test_no_trace_store_on_the_port_is_unavailable() -> None:
    url = f"http://127.0.0.1:{free_port()}"
    failed = failure_of(export(url))

    assert (failed.kind, failed.effect) == ("unavailable", "unknown")
    assert failed.message == f"The trace store cannot be reached at {url}."


def test_the_address_is_sent_to_without_its_last_slash() -> None:
    with stand_in() as server:
        sent = export(server.url + "/")
        paths = [asked.path for asked in server.asked]

    assert sent.result is None
    assert paths[0] == "/v1/traces"


@pytest.mark.parametrize("where", ["send", "question"])
def test_an_answer_that_never_comes_is_a_timeout(where: str) -> None:
    with stand_in() as server:
        if where == "send":
            server.script.hang_posts = True
        else:
            server.script.hang_questions = True
        failed = failure_of(export(server.url, limit_s=0.3))

    assert (failed.kind, failed.effect) == ("timeout", "unknown")
    assert failed.message == "The trace store did not answer in time."


def test_a_redirect_is_not_followed() -> None:
    with stand_in() as other, stand_in() as server:
        server.script.redirect_to = other.url
        failed = failure_of(export(server.url))
        reached = len(other.asked)

    assert failed.message == "The trace store answered 302."
    assert reached == 0


def test_forgetting_a_session_is_one_delete_of_it() -> None:
    with stand_in() as server:
        forgotten = forget(server.url)
        asked = [(asked.method, asked.path) for asked in server.asked]

    assert forgotten is None
    assert asked == [("DELETE", "/v1/sessions/sess-a")]


@pytest.mark.parametrize(
    ("status", "kind", "effect"),
    [
        (503, "unavailable", "unknown"),
        (422, "invalid_input", "none"),
        (500, "fatal", "unknown"),
        (200, "fatal", "unknown"),
    ],
)
def test_a_session_phoenix_would_not_delete_is_a_failure(
    status: int, kind: str, effect: str
) -> None:
    with stand_in() as server:
        server.script.delete_statuses = [status]
        failed = forget(server.url)

    assert isinstance(failed, Failure)
    assert (failed.kind, failed.effect) == (kind, effect)
    assert failed.message == f"The trace store answered {status}."


def test_a_delete_that_is_never_answered_is_a_timeout() -> None:
    with stand_in() as server:
        server.script.hang_deletes = True
        failed = forget(server.url, limit_s=0.3)

    assert isinstance(failed, Failure)
    assert (failed.kind, failed.effect) == ("timeout", "unknown")


def test_an_empty_batch_sends_nothing() -> None:
    with stand_in() as server:
        sent = export(server.url, [])
        asked = len(server.asked)

    assert sent.result is None
    assert asked == 0


@pytest.mark.parametrize(
    "setting", ["http://localhost:6006", "https://127.0.0.1:6006", "http://127.0.0.1"]
)
def test_an_address_off_this_mac_is_denied_and_sent_nothing(setting: str) -> None:
    clock = FakeClock()

    async def send() -> tuple[bool, Failure | None]:
        async with httpx.AsyncClient(trust_env=False) as http:
            sink = PhoenixSink(setting, "lamplighter", http, clock)
            return sink.leaves_this_mac, await sink.export(BATCH)

    leaves, result = asyncio.run(send())
    assert leaves
    assert isinstance(result, Failure)
    assert (result.kind, result.effect) == ("denied", "none")
    assert result.message == (
        "The trace store's address is not on this Mac. Nothing was sent."
    )


def test_no_message_holds_text_the_server_sent() -> None:
    with stand_in() as server:
        server.script.post_statuses = [500]
        failed = failure_of(export(server.url))

    assert MARKER not in failed.message


async def cancelled_then_again(server: StandIn, hang: Callable[[], None]) -> None:
    async with httpx.AsyncClient(trust_env=False) as http:
        sink = PhoenixSink(server.url, "lamplighter", http, FakeClock())
        hang()
        task = asyncio.create_task(sink.export(BATCH))
        for _ in range(200):
            if server.asked and server.asked[-1].is_question == (
                server.script.hang_questions
            ):
                break
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        server.script.hang_posts = server.script.hang_questions = False
        assert await sink.export(BATCH) is None


@pytest.mark.parametrize("where", ["send", "question"])
def test_a_cancel_is_passed_on_and_the_next_export_works(where: str) -> None:
    with stand_in() as server:

        def hang() -> None:
            if where == "send":
                server.script.hang_posts = True
            else:
                server.script.hang_questions = True

        asyncio.run(cancelled_then_again(server, hang))
        names = server.names()

    assert set(names) == {span.span_id for span in BATCH}


def test_a_sink_on_localhost_sends_nothing_to_the_server_listening_there() -> None:
    with stand_in() as server:
        port = server.url.rsplit(":", 1)[1]
        sent = export(f"http://localhost:{port}")
        reached = len(server.asked)

    failed = failure_of(sent)
    assert (failed.kind, failed.effect) == ("denied", "none")
    assert reached == 0


# The models on this Mac, which Phoenix's charts leave out until it lists them.

HERE = "Made-up 35B (4-bit)"


def call_of(label: str, number: int = 1) -> Span:
    return dataclasses.replace(
        made_span(number), kind="model", attributes={"lamp.model_label": label}
    )


@pytest.fixture
def waited(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Each wait for Phoenix to read its price list again, none of it real."""
    waits: list[float] = []
    real_sleep = asyncio.sleep

    async def sleep(seconds: float) -> None:
        if seconds == PRICES_READ_WITHIN_S:
            waits.append(seconds)
            return
        await real_sleep(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    return waits


def queries(server: StandIn) -> list[str]:
    """Name each request in its order: list, add, send or confirm."""
    found: list[str] = []
    for asked in server.asked:
        text = asked.body.decode(errors="replace")
        if not asked.is_question:
            found.append("send")
        elif "generativeModels" in text:
            found.append("list")
        else:
            found.append("add" if "createModel" in text else "confirm")
    return found


def test_a_model_on_this_mac_is_listed_as_free_before_its_call_is_sent(
    waited: list[float],
) -> None:
    with stand_in() as server:
        sent = export(server.url, [call_of(HERE), call_of(HERE, 2)])
        order = queries(server)
        added = json.loads(server.questions()[1].body)["variables"]["input"]

    assert sent.result is None
    assert order == ["list", "add", "send", "confirm"]
    assert waited == [PRICES_READ_WITHIN_S]
    assert added["name"] == HERE
    assert re.search(added["namePattern"], HERE)
    assert not re.search(added["namePattern"], HERE + " and more")
    assert added["costs"] == [
        {"tokenType": "input", "kind": "PROMPT", "costPerMillionTokens": 0},
        {"tokenType": "output", "kind": "COMPLETION", "costPerMillionTokens": 0},
    ]


def test_a_model_is_asked_for_once_and_added_only_when_it_is_not_listed(
    waited: list[float],
) -> None:
    async def twice(url: str) -> None:
        async with httpx.AsyncClient(trust_env=False) as http:
            sink = PhoenixSink(url, "lamplighter", http, FakeClock())
            assert await sink.export([call_of(HERE)]) is None
            assert await sink.export([call_of(HERE, 2)]) is None

    with stand_in() as server:
        server.script.listed = [HERE]
        asyncio.run(twice(server.url))
        order = queries(server)

    assert order == ["list", "send", "confirm", "send", "confirm"]
    assert waited == []


def test_a_model_of_the_same_name_with_phoenixs_own_price_is_still_added(
    waited: list[float],
) -> None:
    # Phoenix's own entry holds what a hosted copy of the model costs.
    with stand_in() as server:
        assert export(server.url, [call_of("made-up-built-in")]).result is None
        assert queries(server) == ["list", "add", "send", "confirm"]


def test_a_batch_with_no_model_on_this_mac_asks_for_no_list() -> None:
    with stand_in() as server:
        assert export(server.url).result is None
        assert queries(server) == ["send", "confirm"]


def test_the_spans_are_sent_when_phoenix_does_not_take_the_model(
    waited: list[float],
) -> None:
    with stand_in() as server:
        server.script.refuses_models = True
        refused = export(server.url, [call_of(HERE)])
        order = queries(server)
    with stand_in() as server:
        server.script.question_bodies = [b"not json"]
        unreadable = export(server.url, [call_of(HERE)])
        unread = queries(server)

    assert (refused.result, unreadable.result) == (None, None)
    assert order == ["list", "add", "send", "confirm"]
    assert unread == ["list", "send", "confirm"]
    assert waited == []


def test_nothing_is_sent_when_phoenix_does_not_answer_about_its_list() -> None:
    with stand_in() as server:
        server.script.hang_questions = True
        failed = failure_of(export(server.url, [call_of(HERE)], limit_s=0.2))
        order = queries(server)

    assert failed.kind == "timeout"
    assert order == ["list"]
