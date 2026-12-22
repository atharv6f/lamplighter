"""A made-up Ollama that answers from a script, with no network."""

from collections.abc import Callable, Sequence

import httpx

from lamplighter.adapters import ScriptedBreak, ScriptedReply
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.ollama import OllamaModel
from lamplighter.ports import MOST_PREPARED_BYTES, BlobStore, ModelProfile
from tests.anthropic.fake_server import FakeServer, Handler
from tests.fake_clock import FakeClock
from tests.ollama.wire_text import MODEL, error_body, stream_body

BASE_URL = "http://127.0.0.1:11434"
PORT = 11434
WINDOW = 32_768
MARKERS = ("<tool_call>", "<function=")
# The statuses Ollama gives for a call that fails before any content.
_STATUS = {"invalid_input": 400, "needs_user": 401, "throttled": 429, "transient": 500}
PROFILE = ModelProfile(
    adapter="ollama",
    model=MODEL,
    max_output=2_000,
    tool_calls=True,
    cache_hints=0,
    count_error_permille=0,
    window=WINDOW,
    concurrent_requests=1,
    stays_on_mac=True,
)


def its_own(port: int, seconds: float) -> bool:
    """Say Ollama itself holds every port."""
    return True


def client_for(
    server: Handler,
    clock: FakeClock | None = None,
    holds_port: Callable[[int, float], bool] = its_own,
    profile: ModelProfile = PROFILE,
    blobs: BlobStore | None = None,
) -> OllamaModel:
    """Give a client whose calls all go to the made-up server."""
    return OllamaModel(
        profile,
        BASE_URL,
        holds_port,
        clock or FakeClock(),
        blobs or InMemoryBlobStore(MOST_PREPARED_BYTES),
        call_markers=MARKERS,
        transport=httpx.MockTransport(server),
    )


def playing(turns: Sequence[ScriptedReply | ScriptedBreak]) -> FakeServer:
    """Give a server that plays these turns, one a call."""
    return FakeServer(*[_answer(turn) for turn in turns])


def _answer(turn: ScriptedReply | ScriptedBreak) -> httpx.Response:
    if isinstance(turn, ScriptedBreak) and not turn.parts:
        return httpx.Response(_STATUS[turn.failure.kind], content=error_body())
    return httpx.Response(200, content=stream_body(turn))
