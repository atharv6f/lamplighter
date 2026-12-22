"""A made-up provider of the Responses API that answers from a script."""

import json
from collections.abc import Callable, Sequence

import httpx

from lamplighter.adapters import ScriptedBreak, ScriptedReply
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.responses import Provider, ResponsesModel
from lamplighter.ports import (
    MOST_PREPARED_BYTES,
    BlobStore,
    ModelProfile,
    Secret,
)
from tests.anthropic.fake_server import FakeServer, Handler
from tests.fake_clock import FakeClock
from tests.responses.wire_text import MODEL, stream_body

KEY = "made-up-key-1111"
STATUS = {"invalid_input": 400, "needs_user": 401, "throttled": 429, "transient": 500}


def profile_for(provider: Provider) -> ModelProfile:
    """Give the profile of the made-up model at this provider."""
    return ModelProfile(
        adapter=provider.name,
        model=MODEL,
        max_output=2_000,
        tool_calls=True,
        cache_hints=0,
        count_error_permille=0,
        window=200_000,
        concurrent_requests=4,
        stays_on_mac=False,
    )


def held_key() -> Secret | None:
    """Give the made-up key."""
    return Secret("made-up", KEY)


def client_for(
    server: Handler,
    provider: Provider,
    clock: FakeClock | None = None,
    profile: ModelProfile | None = None,
    key: Callable[[], Secret | None] = held_key,
    blobs: BlobStore | None = None,
) -> ResponsesModel:
    """Give a client whose calls all go to the made-up server."""
    return ResponsesModel(
        provider,
        profile or profile_for(provider),
        key,
        httpx.AsyncClient(transport=httpx.MockTransport(server), trust_env=False),
        clock or FakeClock(),
        blobs or InMemoryBlobStore(MOST_PREPARED_BYTES),
    )


def refusal(
    status: int, code: str | None = None, headers: dict[str, str] | None = None
) -> httpx.Response:
    """Write an error response as the provider sends it."""
    error = {"message": "Made up.", "type": "made_up", "code": code}
    body = json.dumps({"error": error})
    return httpx.Response(status, content=body, headers=headers)


def counted(tokens: int) -> httpx.Response:
    """Write the answer to a count."""
    return httpx.Response(200, content=json.dumps({"input_tokens": tokens}))


def playing(turns: Sequence[ScriptedReply | ScriptedBreak]) -> Handler:
    """Give a server that counts every prompt as 12 and plays the turns."""
    played = FakeServer(*[_answer(turn) for turn in turns])

    async def serve(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/input_tokens"):
            return counted(12)
        return await played(request)

    return serve


def _answer(turn: ScriptedReply | ScriptedBreak) -> httpx.Response:
    if isinstance(turn, ScriptedBreak) and not turn.parts:
        return refusal(STATUS[turn.failure.kind])
    return httpx.Response(200, content=stream_body(turn))
