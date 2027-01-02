"""A call that only repeats itself is ended, and one that rightly repeats is not."""

import json
from collections.abc import AsyncIterator, Sequence
from dataclasses import replace

import httpx
import pytest

from lamplighter.adapters.openai_chat import chat_provider
from lamplighter.adapters.openai_chat.repeats import ends_in_repeats
from lamplighter.ports import (
    ErrorEvent,
    Message,
    ModelEvent,
    ModelRequest,
    ReasoningEvent,
    StopEvent,
    TextPart,
    ToolCallEvent,
    ToolCallPart,
    ToolSpec,
)
from tests.openai_chat import hosted_server
from tests.openai_chat.fake_server import MARKERS, answering, client_for, profile_for
from tests.openai_chat.wire_text import DONE, chunk
from tests.streams import collect

# What a model on a Mac wrote 204 times, until its reply had no more room.
PIECE = json.dumps(
    "## In the rain\n\nIf it rains we meet in the hall instead.\n\n\n"
    "[ ] Marit at number 12 has the keys to the barrier.\n\n\n"
    "## What to bring\n\n- A chair\n- Something to eat\n\n\n"
    "## Who to ask\n\nMarit at number 12 has the keys to the barrier.\n\n\n"
)[1:-1]
OPENED = '{"id": "a-1", "changes": [{"do": "add", "text": "'
# What one piece must fill in a reply that may come to 16,000 tokens.
FILLED = 32_000
DAYS = [f"{name} {half}" for name in ("Mon", "Tue", "Wed") for half in ("am", "pm")]
LONG_PIECE = "".join(f"<p>Line {n} of a long page.</p>" for n in range(150))


@pytest.mark.parametrize(
    "text",
    [
        PIECE * 135,
        PIECE * 135 + PIECE[:83],
        LONG_PIECE * 8,
        # So long that three rounds of it are more than what must be filled.
        "".join(f"<p>{n}</p>" for n in range(2_000)) * 3,
        LONG_PIECE * 8 + LONG_PIECE[:500],
        "no " * 11_000,
        "0" * 33_000,
    ],
)
def test_text_that_goes_round_has_no_end(text: str) -> None:
    assert ends_in_repeats(OPENED + text, FILLED)


def rows(count: int) -> str:
    """Give a year's plan whose cells are all 0."""
    return "".join(
        json.dumps({"Day": f"Day {n}", "In": 0, "Out": 0, "Left": 0}) + ", "
        for n in range(count)
    )


@pytest.mark.parametrize(
    "text",
    [
        PIECE * 90,
        LONG_PIECE * 2,
        "".join(f"<p>{n}</p>" for n in range(4_000)) * 2,
        rows(365),
        # A table with no first column of its own, a grid, a list of zeros.
        '{"In": 0, "Out": 0, "Left": 0, "Paid": false}, ' * 200,
        # A tracker of a hundred empty rows, and a grid of a hundred rows of zeros.
        (json.dumps(dict.fromkeys(DAYS, "")) + ", ") * 100,
        (json.dumps([0] * 90) + ", ") * 100,
        '<div class=\\"cell\\"></div>' * 400,
        "0, " * 2_000,
        # Forty cards with the same made-up words.
        f'<div class=\\"card\\"><h2>Title</h2><p>{"Some words. " * 20}</p></div>' * 40,
        "    return 0;\\n}\\n\\n" * 100,
        PIECE * 140 + "And this is the end.",
        # Chapters of their own that all end in the same words.
        "".join(f"{f'Chapter {n}. ' * 200}{PIECE}" for n in range(9)),
    ],
)
def test_text_that_rightly_repeats_is_let_be(text: str) -> None:
    assert not ends_in_repeats(OPENED + text, FILLED)


ROOMY = replace(profile_for("llama_cpp"), max_output=16_000)


def request(max_output: int = 16_000) -> ModelRequest:
    return ModelRequest(
        system=(),
        messages=(Message("user", (TextPart("Add a part about rain."),)),),
        tools=(ToolSpec("change", "Changes the page.", {"type": "object"}),),
        max_output=max_output,
        cache_hints=(),
        deadline_ms=5_000,
        retries=0,
    )


def call_chunks(text: str, number: int = 0) -> list[bytes]:
    """Write a call in the many small chunks a server sends it in."""
    pieces = [text[at : at + 50] for at in range(0, len(text), 50)]
    opening = {"id": f"c{number}", "type": "function"}
    first = {"index": number, **opening, "function": {"name": "change"}}
    more = [{"index": number, "function": {"arguments": each}} for each in pieces]
    return [chunk({"tool_calls": [call]}) for call in (first, *more)]


class Served:
    """Gives a client these chunks, and counts how many of them it took."""

    def __init__(self, chunks: list[bytes], reason: str = "length") -> None:
        self.taken = 0
        self._chunks = [*chunks, chunk({}, reason) + DONE]

    async def body(self) -> AsyncIterator[bytes]:
        for each in self._chunks:
            self.taken += 1
            yield each

    def read(self, asked: ModelRequest | None = None) -> list[ModelEvent]:
        serve, _ = answering("llama_cpp", httpx.Response(200, content=self.body()))
        return collect(
            client_for(serve, "llama_cpp", profile=ROOMY), asked or request()
        )


def calls_in(events: Sequence[ModelEvent]) -> list[ToolCallPart]:
    return [each.part for each in events if isinstance(each, ToolCallEvent)]


def is_stopped(call: ToolCallPart) -> bool:
    """Say whether it is no call that could run, and the model is told why."""
    return call.arguments is None and "again and again" in (call.parse_error or "")


def test_a_call_with_no_end_is_stopped_before_the_limit() -> None:
    served = Served(call_chunks(OPENED + PIECE * 204))
    call, stop = served.read()
    assert isinstance(call, ToolCallEvent) and isinstance(stop, StopEvent)
    assert call.part.id == "c0" and is_stopped(call.part)
    assert stop.reason == "tool_calls"
    assert served.taken * 50 < 34_000


def test_a_reply_with_less_room_is_stopped_earlier() -> None:
    # What a Mac with less memory gives a reply.
    served = Served(call_chunks(OPENED + PIECE * 104))
    (call,) = calls_in(served.read(request(8_192)))
    assert is_stopped(call) and served.taken * 50 < 18_500


def test_long_thinking_leaves_less_room_for_the_call_after_it() -> None:
    thought = chunk({"reasoning_content": "".join(f"{n}, " for n in range(5_500))})
    served = Served([thought, *call_chunks(OPENED + PIECE * 100)])
    (call,) = calls_in(served.read())
    assert is_stopped(call)


def test_a_reply_with_no_room_left_is_not_stopped_for_a_little_text() -> None:
    text = OPENED + PIECE * 40 + '"}]}'
    (call,) = calls_in(Served(call_chunks(text), "tool_calls").read(request(100)))
    assert call.arguments == json.loads(text)


def test_a_call_that_ends_by_itself_keeps_all_it_says() -> None:
    text = OPENED + PIECE * 20 + '"}]}'
    (call,) = calls_in(Served(call_chunks(text), "tool_calls").read())
    assert call.arguments == json.loads(text)


def test_what_came_before_the_call_with_no_end_is_kept() -> None:
    chunks = [
        chunk({"reasoning_content": "Rain first."}),
        chunk({"content": "I add it."}),
        *call_chunks('{"id": "a-1"}'),
        *call_chunks(OPENED + PIECE * 204, 1),
    ]
    events = Served(chunks).read()
    assert [each.kind for each in events][-3:] == ["tool_call", "tool_call", "stop"]
    whole, stopped = calls_in(events)
    assert whole.id == "c0" and whole.arguments == {"id": "a-1"}
    assert stopped.id == "c1" and is_stopped(stopped)
    thought = next(each for each in events if isinstance(each, ReasoningEvent))
    assert thought.part.text == "Rain first."


def whole_calls(*texts: str) -> bytes:
    """Write one chunk that holds several whole calls."""
    calls = [
        {
            "index": number,
            "id": f"c{number}",
            "type": "function",
            "function": {"name": "change", "arguments": text},
        }
        for number, text in enumerate(texts)
    ]
    return chunk({"tool_calls": calls})


def test_a_chunk_with_several_calls_ends_at_the_one_with_no_end() -> None:
    looping = OPENED + PIECE * 140
    events = Served([whole_calls('{"id": "a-1"}', looping, looping)]).read()
    assert [call.arguments for call in calls_in(events)] == [{"id": "a-1"}, None]
    assert isinstance(events[-1], StopEvent)


def test_a_long_call_before_it_does_not_hide_a_call_with_no_end() -> None:
    page = "".join(f"Line {n} of a long page. " for n in range(2_000))
    chunks = call_chunks(OPENED + page + '"}]}')
    served = Served([*chunks, *call_chunks(OPENED + PIECE * 204, 1)])
    whole, stopped = calls_in(served.read())
    assert whole.arguments is not None and is_stopped(stopped)
    assert (served.taken - len(chunks)) * 50 < 34_000


def test_a_reply_that_writes_a_call_as_text_still_fails() -> None:
    marked = chunk({"content": f"{MARKERS[0]} change"})
    events = Served([marked, *call_chunks(OPENED + PIECE * 204)]).read()
    assert calls_in(events) == []
    assert isinstance(events[-1], ErrorEvent)
    assert events[-1].failure.detail["model_output"] == "call_markup"


def test_a_provider_s_call_is_never_stopped() -> None:
    # It is paid for by counts that come last, so an early end would hide the cost.
    text = OPENED + PIECE * 204 + '"}]}'
    served = Served(call_chunks(text), "tool_calls")

    async def serve(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=served.body())

    provider = chat_provider("made_up", "Made Up AI")
    roomy = replace(hosted_server.profile_for(provider), max_output=16_000)
    client = hosted_server.client_for(serve, provider, profile=roomy)
    (call,) = calls_in(collect(client, request()))
    assert call.arguments == json.loads(text)
