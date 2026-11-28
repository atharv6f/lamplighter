"""The key reaches Anthropic on each request's header, and is held nowhere else."""

import httpx

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.anthropic import AnthropicModel
from lamplighter.ports import Message, ModelRequest, Secret, TextPart, Usage
from tests.anthropic.fake_server import PROFILE, FakeServer, reply
from tests.anthropic.wire_text import stream_body
from tests.fake_clock import FakeClock
from tests.streams import collect

KEY = "made-up-key-for-the-auth-test-0123456789"
PIECES = (KEY, KEY[:12], KEY[-12:])
USAGE = Usage(input_uncached=10, cache_read=0, cache_write=0, output=5)
GOOD = stream_body(ScriptedReply((TextPart(text="Tea."),), "end", USAGE))


def asked() -> ModelRequest:
    return ModelRequest(
        system=("You are a made-up helper.",),
        messages=(Message(role="user", parts=(TextPart(text="Tea?"),)),),
        tools=(),
        max_output=100,
        cache_hints=(),
        deadline_ms=60_000,
        retries=0,
    )


def built(server: FakeServer) -> tuple[AnthropicModel, httpx.AsyncClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(server), trust_env=False)
    return AnthropicModel(PROFILE, Secret("anthropic", KEY), http, FakeClock()), http


def test_each_request_carries_the_key_in_its_header() -> None:
    server = FakeServer(reply(GOOD), reply(GOOD))
    client, _ = built(server)
    collect(client, asked())
    collect(client, asked())
    assert [sent.headers["x-api-key"] for sent in server.requests] == [KEY, KEY]


def test_neither_client_shows_or_holds_the_key() -> None:
    server = FakeServer(reply(GOOD))
    client, http = built(server)
    collect(client, asked())
    held = [
        repr(client),
        repr(vars(client)),
        repr(http),
        repr(http.headers),
        repr(dict(http.headers)),
    ]
    for text in held:
        for piece in PIECES:
            assert piece not in text
    assert "x-api-key" not in http.headers
