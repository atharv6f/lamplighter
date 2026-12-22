"""Tests for the act `model.compare`: one comparison at a time, as long work."""

import asyncio
import dataclasses
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.adapters.sqlite import SqliteActStore, SqliteOperationStore
from lamplighter.app.compare_pair import Pair
from lamplighter.app.link import (
    ActRunner,
    LinkContext,
    LongWork,
    OwnParts,
    RunnerParts,
    SignalHub,
    compare_act,
)
from lamplighter.app.link.handlers import ACTS
from lamplighter.app.model_compare import CompareParts, Steps
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import Failure
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import Confirm, ModelCompareParams
from tests.fake_clock import FakeClock
from tests.link.version_kit import (
    LIMIT,
    models_running,
    refused,
    version_link,
)
from tests.settings_text import with_local
from tests.sqlite.helpers import opened
from tests.test_model_compare import Comparing

CLIENT = "Made-up Mac app"
TRIED = "made-up-tried"
WAIT_S = 5.0
TRIED_ENTRY = f"""
[[models]]
name = "made-up-tried"
adapter = "openai_chat"
model = "made-up-tried"
base_url = "http://127.0.0.1:9940"
window = 114_688
max_output = 16_000
tool_calls = true
cache_hints = 0
count_error_permille = 0
concurrent_requests = 2
weights_sha256 = "{"f" * 64}"
server = "llama.cpp b12826"
server_dir = "~/lamplighter-models/llama"
count = "llama_cpp"
call_markers = ["<tool_call>", "<function="]
weights_dir = "~/lamplighter-models/weights/tried"
weights_from = {{ repo = "made-up/tried", revision = "{"a" * 40}", files = ["t.gguf"] }}
"""
# Where the model in use's weights are kept, as `Comparing` makes them.
IN_USE_WEIGHTS = f"""weights_dir = "~/lamplighter-models/weights/in-use"
weights_from = {{ repo = "made-up/use", revision = "{"b" * 40}", files = ["u.gguf"] }}
"""


class Gated:
    """A comparison that waits for the test, keeping the pair it was given."""

    def __init__(self) -> None:
        self.pairs: list[Pair] = []
        self.gate = asyncio.Event()

    async def __call__(
        self, parts: CompareParts, pair: Pair, progress: Steps
    ) -> JsonValue | Refusal | Failure:
        self.pairs.append(pair)
        await self.gate.wait()
        return {"made_up": True}


class Link:
    """The version in use, long work that runs, and the act runner over both."""

    def __init__(self, tmp_path: Path, parts: CompareParts | None) -> None:
        local = 'name = "local"\n'
        settings = with_local().replace(local, local + IN_USE_WEIGHTS, 1)
        at = settings.index("[[routes]]")
        text = settings[:at] + TRIED_ENTRY.lstrip() + "\n" + settings[at:]
        base = version_link(tmp_path)
        base.stores.settings.write_text(text)
        base.draft_put_in_use()
        clock = FakeClock()
        hub = SignalHub()
        operations = SqliteOperationStore(opened(tmp_path / "acts.db"), LIMIT)
        own = [base.stores, models_running(), *([] if parts is None else [parts])]
        self.context: LinkContext = dataclasses.replace(
            base.context,
            signals=hub,
            operations=LongWork(operations, clock, hub),
            own=OwnParts(own),
        )
        runner_parts = RunnerParts(
            acts=SqliteActStore(opened(tmp_path / "acts.db"), clock, LIMIT),
            challenges=Challenges(clock, CountingIds("ch")),
            clock=clock,
            safe=False,
            reading=lambda: False,
            saved=lambda: None,
            lock=asyncio.Lock(),
            ids=CountingIds("op"),
        )
        self.runner = ActRunner(self.context, runner_parts, ACTS, LEVELS)
        self.requests = 0

    async def act(self, model: str, confirm: Confirm | None = None) -> object:
        self.requests += 1
        params = ModelCompareParams(
            model=model, request_id=f"req-{self.requests}", confirm=confirm
        )
        return await self.runner.run("model.compare", params, CLIENT)


def operation(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, cast(dict[str, Any], found)["operation"])


def scene(test: Any) -> None:
    asyncio.run(asyncio.wait_for(test(), WAIT_S))


@pytest.fixture
def gated(monkeypatch: pytest.MonkeyPatch) -> Gated:
    found = Gated()
    monkeypatch.setattr(compare_act, "compare", found)
    return found


def test_the_act_starts_the_comparison_of_the_model_named_at_once(
    tmp_path: Path, gated: Gated
) -> None:
    link = Link(tmp_path, Comparing(tmp_path / "bench").parts())

    async def test() -> None:
        found = operation(await link.act(TRIED))
        assert (found["started_by"], found["state"]) == ("model.compare", "running")
        await asyncio.sleep(0)
        [pair] = gated.pairs
        assert (pair.tried.name, pair.in_use.name) == (TRIED, "local")
        assert pair.tried.profile.window == 65_536
        gated.gate.set()

    scene(test)


def test_asking_again_for_the_model_compared_gives_the_running_work(
    tmp_path: Path, gated: Gated
) -> None:
    link = Link(tmp_path, Comparing(tmp_path / "bench").parts())

    async def test() -> None:
        first = operation(await link.act(TRIED))
        again = operation(await link.act(TRIED))
        assert again["id"] == first["id"]
        assert len(link.context.operations.running()) == 1
        gated.gate.set()

    scene(test)


def test_another_model_while_one_runs_is_refused(tmp_path: Path, gated: Gated) -> None:
    link = Link(tmp_path, Comparing(tmp_path / "bench").parts())

    async def test() -> None:
        await link.act(TRIED)
        found = refused(await link.act("local"), "bad_request")
        assert f"A comparison of {TRIED} is running" in found.message.text
        gated.gate.set()

    scene(test)


def test_once_the_comparison_ended_the_model_may_be_compared_again(
    tmp_path: Path, gated: Gated
) -> None:
    link = Link(tmp_path, Comparing(tmp_path / "bench").parts())

    async def test() -> None:
        first = operation(await link.act(TRIED))
        gated.gate.set()
        while link.context.operations.running():
            await asyncio.sleep(0)
        second = operation(await link.act(TRIED))
        assert second["id"] != first["id"]

    scene(test)


def test_a_service_with_no_bench_refuses_to_compare(tmp_path: Path) -> None:
    link = Link(tmp_path, None)

    async def test() -> None:
        found = refused(await link.act(TRIED), "local_model_down")
        assert "no bench" in found.message.text

    scene(test)


def test_a_model_that_cannot_be_compared_is_refused_before_any_work(
    tmp_path: Path, gated: Gated
) -> None:
    link = Link(tmp_path, Comparing(tmp_path / "bench").parts())

    async def test() -> None:
        refused(await link.act("made-up-none"), "no_such")
        refused(await link.act("local"), "bad_request")
        assert gated.pairs == []

    scene(test)
