"""One question of a model's test, asked in a real run on a scripted model."""

import asyncio
import dataclasses
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.adapters import FakeExecutor, ScriptedBreak, ScriptedReply, SystemClock
from lamplighter.adapters.builtin_tools import (
    BuiltinTools,
    WebAccess,
    open_work_folder,
)
from lamplighter.app.chat import Tooling
from lamplighter.app.config import Config
from lamplighter.app.model_test_questions import QUESTIONS
from lamplighter.app.model_test_run import (
    ModelTestParts,
    config_for,
    entry_of,
    reply_to,
)
from lamplighter.app.own_context import NOTHING_OF_YOURS
from lamplighter.ports import (
    BlobStore,
    Failure,
    FoundModel,
    FoundServer,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    Usage,
)
from tests.model_by_request import Choose, ModelByRequest
from tests.test_memory_probe import Probing
from tests.tooling_kit import ENDED_WELL

USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
GIB = 1024**3
QUESTION = QUESTIONS[0]
SMALL = FoundModel("made-up:7b", "Made Up 7B", 4 * GIB, 131_072, True, True)
OLLAMA = FoundServer("ollama", "http://127.0.0.1:11434", "ready", (SMALL,))
FILES = FoundServer("lamplighter", "", "ready", (SMALL,))


def says(text: str) -> ScriptedReply:
    return ScriptedReply((TextPart(text=text),), "end", USAGE)


def calls(name: str, **arguments: str) -> ScriptedReply:
    call = ToolCallPart(id="c1", name=name, arguments=dict(arguments))
    return ScriptedReply((call,), "tool_calls", USAGE)


def results(request: ModelRequest) -> list[str]:
    return [
        part.text
        for message in request.messages
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]


def parts_of(probing: Probing, choose: Choose) -> ModelTestParts:
    """Give a test's parts, with real tools on the web a question is given."""
    probing.model = ModelByRequest(choose)
    clock = SystemClock()

    def tooling(config: Config, web: WebAccess) -> Callable[[BlobStore], Tooling]:
        def build(blobs: BlobStore) -> Tooling:
            wall = FakeExecutor(Path(config.tools.work_dir), lambda c: ENDED_WELL)
            work = open_work_folder(config.tools.work_dir)
            tools = BuiltinTools(
                config.tools,
                blobs,
                wall,
                clock,
                web,
                (),
                work=work,
                copies=None,
                pdf_wall=(),
                images=None,
            )
            return Tooling(tools, wall, close=work.close)

        return build

    return ModelTestParts(probing.parts(), tooling, probing.config)


def asked(tmp_path: Path, choose: Choose) -> tuple[str | Failure, Probing]:
    """Ask the first question, and give the reply."""
    probing = Probing(tmp_path)
    own = dataclasses.replace(NOTHING_OF_YOURS, instructions="Made up: call me Kit.")
    probing.config = dataclasses.replace(probing.config, own=own)
    parts = parts_of(probing, choose)
    config = config_for(parts.config, entry_of(OLLAMA, SMALL, 64 * GIB))
    reply = asyncio.run(reply_to(parts, config, QUESTION, probing.folder / "0"))
    # Nothing of the chat is left.
    assert list(probing.folder.iterdir()) == []
    return reply, probing


def test_a_search_gives_the_page_of_the_question(tmp_path: Path) -> None:
    def searches(request: ModelRequest) -> ScriptedReply:
        found = results(request)
        if not found:
            return calls("web_search", query="Orvel 3 seats")
        assert QUESTION.page in found[0] and QUESTION.address in found[0]
        return says("It has 148 seats.")

    reply, probing = asked(tmp_path, searches)
    assert reply == "It has 148 seats."
    first = probing.model.requests[0]
    assert QUESTION.text in str(first.messages)
    assert "Made Up 7B" in "\n".join(first.system)
    assert "call me Kit" not in str(first)


def test_the_page_itself_opens_and_no_other_does(tmp_path: Path) -> None:
    def opens(request: ModelRequest) -> ScriptedReply:
        found = results(request)
        if not found:
            return calls("web_fetch", url=QUESTION.address)
        if len(found) == 1:
            assert QUESTION.page in found[0]
            return calls("web_fetch", url="https://www.orvel-ferries.com/other")
        assert "404" in found[1] and QUESTION.page not in found[1]
        return says("148")

    reply, _ = asked(tmp_path, opens)
    assert reply == "148"


def test_a_model_that_never_ends_gives_an_empty_reply(tmp_path: Path) -> None:
    def goes_on(request: ModelRequest) -> ScriptedReply:
        return calls("web_search", query=f"try {len(results(request))}")

    reply, probing = asked(tmp_path, goes_on)
    assert reply == ""
    assert len(probing.model.requests) <= 10


def test_a_model_that_does_not_answer_is_a_failure(tmp_path: Path) -> None:
    def fails(request: ModelRequest) -> ScriptedBreak:
        del request
        return ScriptedBreak((), Failure("fatal", "none", "made up: down", "test"))

    reply, _ = asked(tmp_path, fails)
    assert isinstance(reply, Failure)


@pytest.mark.parametrize(
    ("server", "where"),
    [(OLLAMA, "http://127.0.0.1:11434"), (FILES, None)],
)
def test_the_settings_hold_the_one_model_and_short_limits(
    tmp_path: Path, server: FoundServer, where: str | None
) -> None:
    probing = Probing(tmp_path)
    model = dataclasses.replace(SMALL, name="/models/made-up-7b.gguf")
    config = config_for(probing.config, entry_of(server, model, 64 * GIB))
    [entry] = config.models
    assert entry.profile.stays_on_mac and entry.base_url == where
    assert [route.models for route in config.routes] == [(entry.name,)]
    long = dataclasses.replace(
        probing.config.run, max_steps=40, max_seconds=1_200, model_max_output=16_000
    )
    cut = config_for(dataclasses.replace(probing.config, run=long), entry).run
    assert (cut.max_steps, cut.max_seconds, cut.model_max_output) == (10, 180, 4_000)
    if server is FILES:
        assert entry.yours is not None and entry.yours.file == model.name
