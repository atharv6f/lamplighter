"""A long session on the model on this Mac, kept inside its window. Costs no money.

The default test run leaves it out. Start the server, then run it by hand:

    scripts/local_model.sh
    uv run pytest -m live_local -s tests/live/test_local_context.py

It reads the local model from `bench/configs/local_only.toml`, whose TODO
says the bake-off chooses it first. The real loop runs in memory with a
made-up tool that reads pages of made-up text, from 100 to 6,000
characters, so the history passes the limit and is reduced many times.
Runs follow each other until the model has been asked 100 times. Before
each call the server's own count of the request is taken. It passes when
no reply is refused as too large, by the adapter's own check or by the
server, and every count is at or under the limit.
"""

import asyncio
import dataclasses
import random
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedTool, ScriptedTools, SystemClock
from lamplighter.app.config import load_config
from lamplighter.app.main import build_models
from lamplighter.core import NamedModel, TurnEnd, run_turn
from lamplighter.core.event_types import COMPACTION, CONTEXT_TRIMMED, MODEL_RESPONSE
from lamplighter.core.prompt_limit import prompt_limit
from lamplighter.core.reply import Reply
from lamplighter.ports import (
    ErrorEvent,
    Failure,
    JsonObject,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    ToolResult,
    ToolSpec,
    from_stored,
)
from tests.loop_kit import in_memory
from tests.run_history import MODEL_NAME, SESSION, SPEC, inbound

pytestmark = pytest.mark.live_local

SETTINGS = Path(__file__).parents[2] / "bench" / "configs" / "local_only.toml"
CALLS = 100
READ_PAGE = ToolSpec(
    "read_page",
    "Read one page of the made-up report.",
    {
        "type": "object",
        "properties": {"page": {"type": "integer"}},
        "required": ["page"],
    },
)
ASK = (
    "Read the pages of the made-up report with read_page, one page per call,"
    " starting at page {first}, and keep going until you have read page 500."
    " Say one short line about each page before you read the next."
)
WORDS = [
    "ledger",
    "desk",
    "folder",
    "quarter",
    "memo",
    "figure",
    "stamp",
    "audit",
    "index",
    "margin",
]


async def read_page(arguments: JsonObject) -> ToolResult:
    page = arguments.get("page")
    number = page if isinstance(page, int) else 0
    rng = random.Random(number)
    size = rng.choice((100, 600, 2_000, 6_000))
    text = " ".join(rng.choice(WORDS) for _ in range(size // 6))
    return ToolResult(text=f"Page {number}: {text}", is_error=False, effect="none")


class Counted:
    """The local model, with the server's count of each request taken first.

    Satisfies ModelClient.
    """

    def __init__(self, model: ModelClient) -> None:
        self._model = model
        self.counts: list[int | Failure] = []

    @property
    def profile(self) -> ModelProfile:
        return self._model.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        self.counts.append(await self._model.count_tokens(request))
        async for event in self._model.stream(request):
            yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._model.count_tokens(request)


def test_a_long_session_stays_inside_the_window() -> None:
    config = load_config(SETTINGS)
    entry = config.default_model()
    spec = dataclasses.replace(
        SPEC,
        models=(NamedModel(MODEL_NAME, entry.profile, None),),
        context=config.context,
        max_steps=40,
        max_seconds=3_600,
        max_tokens=100_000_000,
        model_max_output=config.run.model_max_output,
        model_deadline_ms=config.run.model_deadline_ms,
    )
    limit = prompt_limit(
        entry.profile.window, spec.model_max_output, config.context.max_prompt_tokens
    )

    async def session() -> tuple[Counted, list[Reply], list[str]]:
        models = build_models(config, None, SystemClock())
        try:
            model = Counted(models.clients[entry.name])
            tools = ScriptedTools([ScriptedTool(READ_PAGE, read_page)])
            loop = in_memory(model, SystemClock(), tools)
            runs = 0
            while len(model.counts) < CALLS and runs < 10:
                text = ASK.format(first=runs * 40 + 1)
                accepted = await loop.inbox.accept(inbound(f"m{runs}", text))
                assert not isinstance(accepted, Failure), accepted
                ended = await run_turn(SESSION, spec, loop.deps)
                assert isinstance(ended, TurnEnd), ended
                runs += 1
            events = await loop.events(SESSION)
        finally:
            await models.close()
        replies = [
            from_stored(Reply, event.payload)
            for event in events
            if event.type in (MODEL_RESPONSE, COMPACTION)
        ]
        kinds = [event.type for event in events]
        return model, replies, kinds

    model, replies, kinds = asyncio.run(session())
    counts = [count for count in model.counts if isinstance(count, int)]
    print(
        f"calls {len(model.counts)}, trims {kinds.count(CONTEXT_TRIMMED)},"
        f" compactions {kinds.count(COMPACTION)}, limit {limit},"
        f" largest count {max(counts, default=0)}"
    )
    failed = [count for count in model.counts if isinstance(count, Failure)]
    assert not failed, failed
    assert len(counts) >= CALLS
    assert max(counts) <= limit
    too_large = [
        reply
        for reply in replies
        if isinstance(reply.end, ErrorEvent) and reply.end.failure.kind == "too_large"
    ]
    assert not too_large, too_large
