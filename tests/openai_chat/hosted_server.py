"""A made-up provider of the chat completions format that answers from a script."""

import json
from collections.abc import Callable, Sequence

import httpx

from lamplighter.adapters import ScriptedBreak, ScriptedReply
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.openai_chat import ChatProvider, HostedChatModel
from lamplighter.ports import (
    MOST_PREPARED_BYTES,
    BlobStore,
    ModelProfile,
    ReasoningPart,
    Secret,
)
from tests.anthropic.fake_server import FakeServer, Handler
from tests.fake_clock import FakeClock
from tests.openai_chat.wire_text import MODEL, WIRE_STATUS, stream_body

KEY = "made-up-key-1111"
ADDRESS = "https://models.example.com/v1"


def profile_for(provider: ChatProvider, model: str = MODEL) -> ModelProfile:
    """Give the profile of the made-up model at this provider."""
    return ModelProfile(
        adapter=provider.name,
        model=model,
        max_output=2_000,
        tool_calls=True,
        cache_hints=0,
        count_error_permille=0,
        window=200_000,
        concurrent_requests=4,
        stays_on_mac=False,
    )


def own_reasoning(provider: ChatProvider) -> ReasoningPart:
    """Give a reasoning part as the adapter gives it for this provider."""
    return ReasoningPart(
        text="The list is in list.txt.",
        made_by=provider.name,
        opaque={"field": "reasoning_content"},
    )


def held_key() -> Secret | None:
    """Give the made-up key."""
    return Secret("made_up", KEY)


def client_for(
    server: Handler,
    provider: ChatProvider,
    address: Callable[[], str | None] = lambda: ADDRESS,
    profile: ModelProfile | None = None,
    key: Callable[[], Secret | None] = held_key,
    blobs: BlobStore | None = None,
) -> HostedChatModel:
    """Give a client whose calls all go to the made-up server."""
    return HostedChatModel(
        provider,
        address,
        profile or profile_for(provider),
        key,
        httpx.AsyncClient(transport=httpx.MockTransport(server), trust_env=False),
        FakeClock(),
        blobs or InMemoryBlobStore(MOST_PREPARED_BYTES),
    )


def refusal(status: int, message: str = "Made up.") -> httpx.Response:
    """Write an error response as most of these providers send it."""
    error = {"message": message, "type": "made_up", "code": None}
    return httpx.Response(status, content=json.dumps({"error": error}))


def playing(turns: Sequence[ScriptedReply | ScriptedBreak]) -> Handler:
    """Give a server that plays the turns."""
    return FakeServer(*[_answer(turn) for turn in turns])


def _answer(turn: ScriptedReply | ScriptedBreak) -> httpx.Response:
    if isinstance(turn, ScriptedBreak) and not turn.parts:
        return refusal(WIRE_STATUS[turn.failure.kind])
    return httpx.Response(200, content=stream_body(turn, "llama_cpp"))
