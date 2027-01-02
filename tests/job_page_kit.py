"""A made-up job whose runs keep a page up to date, on real artifact stores."""

import asyncio
import dataclasses
import json
from collections.abc import Callable
from pathlib import Path

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader, ScriptedReply
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.core import ArtifactParts, RunSpec, Turned, artifact_run_spec
from lamplighter.ports import (
    ArtifactForm,
    ArtifactType,
    JsonObject,
    JsonValue,
    ModelRequest,
    OccurrenceRow,
    ToolCallPart,
    ToolProvider,
)
from tests.artifact_chat import plain_text
from tests.artifact_kit import ARTIFACT, RUN, YOU, World, open_world
from tests.job_life_kit import VENUE, JobLife, JumpingClock, ends, says
from tests.model_by_request import ModelByRequest
from tests.page_kit import LOG, SHEET_ID, SHEETS, make_page, make_sheet, page_form
from tests.run_history import SPEC, inbound
from tests.sheet_kit import NO_EXCEL


class JobPage(JobLife):
    """A job with the artifact tools, the training log, and the sheet under it."""

    def __init__(
        self,
        folder: Path,
        keeps: str | None = ARTIFACT,
        tools: Callable[[JumpingClock], ToolProvider] | None = None,
        kept_here: bool = False,
    ) -> None:
        job = dataclasses.replace(VENUE, keeps=keeps, kept_here=kept_here)
        super().__init__(job, tools)
        self.world: World = open_world(folder)
        make_sheet(self.world.store, by=RUN)
        make_page(self.world.store, self.world.library, by=RUN)
        library = self.world.library
        self.forms: dict[ArtifactType, ArtifactForm] = {
            "sheet": SHEETS,
            "page": page_form(library),
            "document": MarkdownDocuments(),
        }
        self.loop.artifacts = ArtifactParts(
            self.world.store,
            library,
            self.world.comments,
            self.forms,
            FakeWorkbookReader(),
            FakeWordReader(),
            NO_EXCEL,
        )
        self.stores = dataclasses.replace(self.stores, artifacts=library)

    def turn(
        self, row: OccurrenceRow, spec: RunSpec, *replies: ScriptedReply
    ) -> Turned:
        return super().turn(row, artifact_run_spec(spec, self.forms), *replies)

    def calls(self, *asked: ToolCallPart) -> list[JsonObject]:
        """Run the job's next day with these calls, and give their results."""
        row = self.run(*map(one_call, asked), ends(), says("Done."))
        return self.results(row)[: len(asked)]

    def run_in_turn(
        self, first: ToolCallPart, then: Callable[[str], ToolCallPart]
    ) -> OccurrenceRow:
        """Run the next day with two calls, the second from what the first gave."""
        steps: tuple[Callable[[str], ScriptedReply], ...] = (
            lambda _: one_call(first),
            lambda told: one_call(then(told)),
            lambda _: ends(),
            lambda _: says("Done."),
        )
        left = iter(steps)

        def choose(request: ModelRequest) -> ScriptedReply:
            return next(left)(_last_result(request))

        self.loop.model = ModelByRequest(choose, self.clock)
        return self.run()

    def ask(self, row: OccurrenceRow, text: str, asked: ToolCallPart) -> None:
        """Ask for something in the chat of a run, which makes this call."""
        sent = inbound(f"m{len(self.events(row))}", text, row.session_id or "")
        self.put_in(sent)
        self.turn(row, SPEC, one_call(asked), says("Done."))

    def results(self, row: OccurrenceRow) -> list[JsonObject]:
        """Give the payload of every tool result of a run."""
        return [e.payload for e in self.events(row) if e.type == "tool_result"]

    def said(self, asked: ToolCallPart) -> str:
        """Run the job's next day with one call, and give what it answers."""
        (result,) = self.calls(asked)
        return plain_text(result)

    def sheet_version(self) -> int:
        return self.world.now(SHEET_ID).version

    def rows(self) -> list[JsonObject]:
        """Give the rows of the sheet by their columns' names."""
        parts = self.world.now(SHEET_ID).parts
        names = {part.part_id: part.name for part in parts if part.kind == "column"}
        return [
            {names[column]: cell for column, cell in part.body.items()}
            for part in parts
            if part.kind == "row"
        ]

    def row_id(self, place: int) -> str:
        """Give the id of a row, the first being 0."""
        parts = self.world.now(SHEET_ID).parts
        return [part.part_id for part in parts if part.kind == "row"][place]

    def column_id(self, name: str) -> str:
        parts = self.world.now(SHEET_ID).parts
        return next(p.part_id for p in parts if p.kind == "column" and p.name == name)

    def changing(
        self, *changes: JsonObject, artifact_id: str = SHEET_ID, **more: JsonValue
    ) -> ToolCallPart:
        """Give the call that changes an artifact as it is now."""
        version = self.world.now(artifact_id).version
        arguments: JsonObject = {"id": artifact_id, "version": version, **more}
        if changes:
            arguments = {**arguments, "changes": list(changes)}
        return ToolCallPart("c1", "change_artifact", arguments)

    def add(self, *rows: JsonObject) -> JsonObject:
        """Give the change that adds rows, or writes over the ones with their key."""
        table = next(p for p in self.world.now(SHEET_ID).parts if p.kind == "table")
        text = json.dumps({"rows": list(rows)})
        return {"do": "add", "after": table.part_id, "text": text}


def outside_plain(text: str) -> str:
    """Give a result's text as the tool gave it, out of its wrapper."""
    return plain_text({"text": text, "outside": text.startswith('{"from"')})


def _last_result(request: ModelRequest) -> str:
    parts = [part for message in request.messages for part in message.parts]
    texts = [part.text for part in parts if part.kind == "tool_result"]
    return outside_plain(texts[-1]) if texts else ""


def one_call(asked: ToolCallPart) -> ScriptedReply:
    """Give the reply that makes one call."""
    return ScriptedReply((asked,), "tool_calls")


def squat(weight: float) -> JsonObject:
    """Give the row of the log that is there from the start, with this weight."""
    return {"Day": "2026-01-10", "Exercise": "Squat", "Weight": weight}


def make_call(html: str = LOG) -> ToolCallPart:
    """Give the call that makes a page."""
    arguments: JsonObject = {"type": "page", "title": "Log", "text": html}
    return ToolCallPart("c1", "make_artifact", arguments)


def deleted(world: World, artifact_id: str) -> None:
    """Delete an artifact, as you do in the app."""
    assert asyncio.run(world.store.delete(artifact_id, YOU, "you")) is None
