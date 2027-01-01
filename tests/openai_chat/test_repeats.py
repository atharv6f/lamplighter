"""A call that only repeats itself is ended, and one that rightly repeats is not."""

import json

import httpx
import pytest

from lamplighter.adapters.openai_chat.repeats import ends_in_repeats
from lamplighter.ports import (
    Message,
    ModelRequest,
    StopEvent,
    TextPart,
    ToolCallEvent,
    ToolSpec,
)
from tests.openai_chat.fake_server import answering, client_for
from tests.openai_chat.wire_text import DONE, Dialect, chunk
from tests.streams import collect

# What a model on a Mac wrote 204 times, until its reply had no more room.
PIECE = json.dumps(
    "## In the rain\n\nIf it rains we meet in the hall instead.\n\n\n"
    "[ ] Marit at number 12 has the keys to the barrier.\n\n\n"
    "## What to bring\n\n- A chair\n- Something to eat\n\n\n"
    "## Who to ask\n\nMarit at number 12 has the keys to the barrier.\n\n\n"
)[1:-1]
OPENED = '{"id": "a-1", "changes": [{"do": "add", "text": "'
DAYS = [f"{name} {half}" for name in ("Mon", "Tue", "Wed") for half in ("am", "pm")]
LONG_PIECE = "".join(f"<p>Line {n} of a long page.</p>" for n in range(150))


@pytest.mark.parametrize(
    "text",
    [
        PIECE * 130,
        PIECE * 130 + PIECE[:83],
        LONG_PIECE * 8,
        # So long that three rounds of it are more than what must be filled.
        "".join(f"<p>{n}</p>" for n in range(2_000)) * 3,
        LONG_PIECE * 8 + LONG_PIECE[:500],
        "no " * 11_000,
        "0" * 31_000,
    ],
)
def test_text_that_goes_round_has_no_end(text: str) -> None:
    assert ends_in_repeats(OPENED + text)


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
    assert not ends_in_repeats(OPENED + text)


def reply(dialect: Dialect, text: str) -> tuple[list[object], int]:
    """Give the events of a reply that writes this in a call, and the chunks read."""
    pieces = [text[at : at + 50] for at in range(0, len(text), 50)]
    given = 0

    async def body():
        nonlocal given
        for number, piece in enumerate(pieces):
            call = {"index": 0, "function": {"arguments": piece}}
            if number == 0:
                call = {
                    "index": 0,
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "change", "arguments": piece},
                }
            given += 1
            yield chunk({"tool_calls": [call]})
        yield chunk({}, "length") + DONE

    serve, _ = answering(dialect, httpx.Response(200, content=body()))
    request = ModelRequest(
        system=(),
        messages=(Message("user", (TextPart("Add a part about rain."),)),),
        tools=(ToolSpec("change", "Changes the page.", {"type": "object"}),),
        max_output=500,
        cache_hints=(),
        deadline_ms=5_000,
        retries=0,
    )
    return list(collect(client_for(serve, dialect), request)), given


def test_a_call_with_no_end_is_stopped_long_before_the_limit() -> None:
    events, given = reply("llama_cpp", OPENED + PIECE * 204)
    call, stop = events
    assert isinstance(call, ToolCallEvent) and isinstance(stop, StopEvent)
    # It is no call that could run, and the model is told why.
    assert call.part.id == "c1" and call.part.arguments is None
    assert "again and again" in (call.part.parse_error or "")
    assert stop.reason == "tool_calls"
    assert given * 50 < 32_000


def test_a_call_that_ends_by_itself_keeps_all_it_says() -> None:
    text = OPENED + PIECE * 20 + '"}]}'
    events, given = reply("llama_cpp", text)
    call = next(each for each in events if isinstance(each, ToolCallEvent))
    assert call.part.arguments == json.loads(text)
    assert given * 50 >= len(text)
