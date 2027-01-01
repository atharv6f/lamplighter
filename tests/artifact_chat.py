"""A chat that makes and changes artifacts, on real artifact stores."""

import asyncio
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from lamplighter.adapters import (
    FakeWordReader,
    FakeWorkbookReader,
    ScriptedReply,
    ScriptedTool,
    ScriptedTools,
)
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.core import ArtifactParts, RunSpec, artifact_run_spec, run_turn
from lamplighter.ports import (
    ArtifactForm,
    ArtifactType,
    AttachedFile,
    Failure,
    JsonObject,
    JsonValue,
    ModelRequest,
    SentFile,
    SentLink,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolSpec,
)
from tests.artifact_kit import World, open_world
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.sheet_kit import NO_EXCEL, NO_SHEETS

type Say = Callable[[str], ToolCallPart]

DOCUMENTS = MarkdownDocuments()
FORMS: dict[ArtifactType, ArtifactForm] = {"document": DOCUMENTS, "sheet": NO_SHEETS}
PAGE = ToolSpec("page", "Read a page.", {"type": "object", "properties": {}})


def call(tool: str, **arguments: JsonValue) -> ToolCallPart:
    """Give one call of a tool."""
    return ToolCallPart("c1", tool, arguments)


def make(text: str, title: str = "Picnic") -> ToolCallPart:
    """Give a call that makes a document."""
    return call("make_artifact", type="document", title=title, text=text)


@dataclass
class ArtifactChat:
    """A session with the artifact tools, and what is outside it."""

    world: World
    loop: Loop
    spec: RunSpec
    messages: int = 0

    def run(
        self,
        *calls: ToolCallPart | Say,
        session: str = SESSION,
        files: Sequence[AttachedFile] = (),
        links: Sequence[SentLink] = (),
    ) -> list[JsonObject]:
        """Send a message whose run makes these calls, and give their results.

        A call may be worked out from the text of the result before it. The
        first one that makes something is told how before, and that result is
        left out.
        """
        self.messages += 1
        sent = inbound(f"m{self.messages}", "Go on.", session)
        sent = replace(sent, files=tuple(SentFile(file, "") for file in files))
        sent = replace(sent, links=tuple(links))
        accepted = asyncio.run(self.loop.inbox.accept(sent))
        assert not isinstance(accepted, Failure), accepted
        before = len(self.results(session))
        self.carry_on(*calls, session=session)
        results = self.results(session)[before:]
        first = _first_made(calls)
        return results if first is None else results[:first] + results[first + 1 :]

    def carry_on(self, *calls: ToolCallPart | Say, session: str = SESSION) -> None:
        """Run the session on, as after a kill when a call is still open."""
        calls = _told_how(calls)

        def choose(request: ModelRequest) -> ScriptedReply:
            told = _results_since_you(request)
            if len(told) == len(calls):
                return ScriptedReply((TextPart("Done."),), "end")
            asked = calls[len(told)]
            if not isinstance(asked, ToolCallPart):
                asked = asked(told[-1])
            part = replace(asked, id=f"c{len(told)}")
            return ScriptedReply((part,), "tool_calls")

        self.loop.model = ModelByRequest(choose)
        turned = asyncio.run(run_turn(session, self.spec, self.loop.deps))
        assert not isinstance(turned, Failure), turned

    def reply_with(self, said: Sequence[ScriptedReply]) -> None:
        """Send a message that the model answers with exactly these replies."""
        self.messages += 1
        sent = inbound(f"m{self.messages}", "Go on.", SESSION)
        accepted = asyncio.run(self.loop.inbox.accept(sent))
        assert not isinstance(accepted, Failure), accepted
        left = iter(said)
        self.loop.model = ModelByRequest(lambda _: next(left))
        turned = asyncio.run(run_turn(SESSION, self.spec, self.loop.deps))
        assert not isinstance(turned, Failure), turned

    def results(self, session: str = SESSION) -> list[JsonObject]:
        """Give the payload of every tool result of the session."""
        events = asyncio.run(self.loop.events(session))
        return [event.payload for event in events if event.type == "tool_result"]

    def one(
        self,
        asked: ToolCallPart,
        session: str = SESSION,
        links: Sequence[SentLink] = (),
    ) -> str:
        """Make one call, and give its text, out of the wrapper for outside text."""
        (result,) = self.run(asked, session=session, links=links)
        return plain_text(result)


def _first_made(calls: Sequence[ToolCallPart | Say]) -> int | None:
    """Give the place of the first call that makes something, unless it asks how."""
    for place, asked in enumerate(calls):
        if isinstance(asked, ToolCallPart) and asked.name == "make_artifact":
            return place if "text" in (asked.arguments or {}) else None
    return None


def _told_how(calls: tuple[ToolCallPart | Say, ...]) -> tuple[ToolCallPart | Say, ...]:
    """Put the call that asks how to write one before the first that makes one."""
    first = _first_made(calls)
    if first is None:
        return calls
    asked = calls[first]
    assert isinstance(asked, ToolCallPart) and asked.arguments is not None
    how = call("make_artifact", type=asked.arguments["type"])
    return (*calls[:first], how, *calls[first:])


def plain_text(result: JsonObject) -> str:
    """Give a result's text, out of the wrapper for outside text."""
    text = str(result["text"])
    if result.get("outside") is True:
        return str(json.loads(text)["outside_text"])
    return text


def _results_since_you(request: ModelRequest) -> list[str]:
    texts: list[str] = []
    for message in request.messages:
        for part in message.parts:
            if part.kind == "tool_result":
                texts.append(part.text)
            elif part.kind == "text" and message.role == "user":
                texts = []
    return texts


async def _page(arguments: JsonObject) -> ToolResult:
    del arguments
    return ToolResult("Soup is free today for all 14.", is_error=False, effect="none")


def open_chat(folder: Path, spec: RunSpec = SPEC) -> ArtifactChat:
    """Open a chat on new stores, with a tool that brings text from outside."""
    world = open_world(folder)
    tools = ScriptedTools([ScriptedTool(PAGE, _page, taints=True, outside=True)])
    loop = in_memory(ModelByRequest(lambda _: ScriptedReply((), "end")), tools=tools)
    loop.artifacts = ArtifactParts(
        world.store,
        world.library,
        world.comments,
        FORMS,
        FakeWorkbookReader(),
        FakeWordReader(),
        NO_EXCEL,
    )
    return ArtifactChat(world, loop, artifact_run_spec(spec, FORMS))
