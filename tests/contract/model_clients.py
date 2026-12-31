"""Builds each kind of model client the contract tests run against.

A test writes the turns it wants as scripted turns. Each kind here turns
that script into a client that will play it.
"""

import contextlib
import dataclasses
import random
import tempfile
from collections.abc import AsyncGenerator, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import httpx

from lamplighter.adapters import (
    RecordingModel,
    ReplayedModel,
    ScriptedBreak,
    ScriptedModel,
    ScriptedReply,
)
from lamplighter.adapters.anthropic.request import front_of
from lamplighter.adapters.chatgpt import PlanModel
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.openai_chat import GOOGLE, FileModel
from lamplighter.adapters.responses import CHATGPT, OPENAI, OPENROUTER, Provider
from lamplighter.ports import (
    Failure,
    Message,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    ReasoningPart,
    TextPart,
)
from tests.anthropic.fake_server import FakeServer, client_for, counted, refusal, reply
from tests.anthropic.wire_text import MODEL, stream_body
from tests.anthropic.wire_text import own_reasoning as anthropic_reasoning
from tests.chatgpt.world import World, sign_in
from tests.fake_clock import FakeClock
from tests.model_samples import PROFILE, REASONING, TOOL
from tests.ollama import fake_server as ollama
from tests.ollama.wire_text import own_reasoning as ollama_reasoning
from tests.openai_chat import fake_server as local
from tests.openai_chat import hosted_server as hosted
from tests.openai_chat.wire_text import Dialect, own_reasoning
from tests.responses import fake_server as responses
from tests.responses.wire_text import own_reasoning as responses_reasoning

type Turn = ScriptedReply | ScriptedBreak


def ask(text: str = "What is on my list?") -> ModelRequest:
    """Give the request the contract tests ask with, unless a test changes it."""
    return ModelRequest(
        system=("You are a careful helper.",),
        messages=(Message(role="user", parts=(TextPart(text=text),)),),
        tools=(TOOL,),
        max_output=500,
        cache_hints=(),
        deadline_ms=5_000,
        retries=0,
    )


@dataclass(frozen=True)
class ClientKind:
    """One kind of model client.

    `reasoning` is a reasoning part as this kind gives it. Each kind seals its
    reasoning in its own way, so a script cannot use one part for all of them.
    `counts` is false for a server with no way to count a prompt.
    """

    make: Callable[[Sequence[Turn]], ModelClient]
    reasoning: ReasoningPart
    counts: bool = True


def scripted(turns: Sequence[Turn]) -> ModelClient:
    """Give the scripted model itself, with cuts that differ on every run."""
    return ScriptedModel(PROFILE, turns, random.Random())


# The status a made-up Anthropic server gives for a call that fails at once.
_STATUS = {"invalid_input": 400, "needs_user": 401, "throttled": 429, "transient": 529}


def anthropic(turns: Sequence[Turn]) -> ModelClient:
    """Give the Anthropic client, talking to a made-up server that plays the turns."""
    played = FakeServer(*[_answer(turn) for turn in turns])

    async def serve(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/count_tokens"):
            return counted(12)
        return await played(request)

    return client_for(serve)


def _answer(turn: Turn) -> httpx.Response:
    if isinstance(turn, ScriptedBreak) and not turn.parts:
        return refusal(_STATUS[turn.failure.kind])
    return reply(stream_body(turn))


class _ThroughARecording:
    """Makes each call on a client, saves it, and answers from the saved file.

    A test cannot record ahead of time, because it has not made its calls
    yet. So each call is recorded to its own file and then played back, and
    what the test sees has been through the file and out again.
    """

    def __init__(self, inner: ModelClient) -> None:
        self._inner = inner
        self._folder = tempfile.TemporaryDirectory()
        self._files = 0

    @property
    def profile(self) -> ModelProfile:
        return self._inner.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        path = self._next_path()
        async for _ in RecordingModel(self._inner, path).stream(request):
            pass
        async for event in ReplayedModel(path).stream(request):
            yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        path = self._next_path()
        await RecordingModel(self._inner, path).count_tokens(request)
        return await ReplayedModel(path).count_tokens(request)

    def _next_path(self) -> Path:
        self._files += 1
        return Path(self._folder.name) / f"call-{self._files}.jsonl"


def replayed(turns: Sequence[Turn]) -> ModelClient:
    """Give a client that answers from recordings of the scripted model."""
    return _ThroughARecording(scripted(turns))


def local_server(dialect: Dialect) -> Callable[[Sequence[Turn]], ModelClient]:
    """Give a maker of the local client, talking to a made-up server of one dialect."""

    def make(turns: Sequence[Turn]) -> ModelClient:
        serve, _ = local.serving(dialect, turns)
        return local.client_for(serve, dialect)

    return make


def from_a_file(turns: Sequence[Turn]) -> ModelClient:
    """Give the client of a model file, whose made-up server is always up."""
    serve, _ = local.serving("llama_cpp", turns)

    @contextlib.asynccontextmanager
    async def always_up(seconds: float) -> AsyncGenerator[Path | Failure]:
        yield Path("/made-up/model.sock")

    return FileModel(
        local.profile_for("llama_cpp"),
        always_up,
        lambda: None,
        FakeClock(),
        InMemoryBlobStore(1),
        call_markers=local.MARKERS,
        transport=lambda socket: httpx.MockTransport(serve),
    )


def at_provider(provider: Provider) -> Callable[[Sequence[Turn]], ModelClient]:
    """Give a maker of the Responses API client, talking to a made-up provider."""
    return lambda turns: responses.client_for(responses.playing(turns), provider)


def with_a_plan(turns: Sequence[Turn]) -> ModelClient:
    """Give the client of a ChatGPT plan whose sign-in is good."""
    plan = World(Path("/made-up"), sign_in(0)).plan()
    return PlanModel(responses.client_for(responses.playing(turns), CHATGPT), plan)


SCRIPTED_REASONING = dataclasses.replace(REASONING, text="The list is in list.txt.")

KINDS = {
    "scripted": ClientKind(make=scripted, reasoning=SCRIPTED_REASONING),
    # The Anthropic client stamps its reasoning with the fingerprint of the
    # request that made it, and the contract asks with `ask` alone.
    "anthropic": ClientKind(
        make=anthropic, reasoning=anthropic_reasoning(front_of(MODEL, ask()))
    ),
    "replayed": ClientKind(make=replayed, reasoning=SCRIPTED_REASONING),
    "llama_cpp": ClientKind(
        make=local_server("llama_cpp"), reasoning=own_reasoning("llama_cpp")
    ),
    "model file": ClientKind(make=from_a_file, reasoning=own_reasoning("llama_cpp")),
    "mlx_lm": ClientKind(
        make=local_server("mlx_lm"), reasoning=own_reasoning("mlx_lm"), counts=False
    ),
    "vllm": ClientKind(make=local_server("vllm"), reasoning=own_reasoning("vllm")),
    "ollama": ClientKind(
        make=lambda turns: ollama.client_for(ollama.playing(turns)),
        reasoning=ollama_reasoning(),
        counts=False,
    ),
    "google": ClientKind(
        make=lambda turns: hosted.client_for(hosted.playing(turns), GOOGLE),
        reasoning=hosted.own_reasoning(GOOGLE),
        counts=False,
    ),
    "openai": ClientKind(
        make=at_provider(OPENAI), reasoning=responses_reasoning(OPENAI)
    ),
    "openrouter": ClientKind(
        make=at_provider(OPENROUTER),
        reasoning=responses_reasoning(OPENROUTER),
        counts=False,
    ),
    "chatgpt": ClientKind(
        make=with_a_plan, reasoning=responses_reasoning(CHATGPT), counts=False
    ),
}
