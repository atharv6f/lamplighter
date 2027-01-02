"""A made-up chat whose model has the real tools that set up and change checks."""

import asyncio
import dataclasses
from datetime import timedelta
from pathlib import Path

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.app.check_changing import CHANGE_CHECK, CheckChanges
from lamplighter.app.check_setting_up import ASK_FIRST, SET_UP_CHECK, CheckSetups
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import GrantedSet, RunSpec, run_turn
from lamplighter.ports import (
    Event,
    Failure,
    JsonObject,
    JsonValue,
    ModelRequest,
    ScheduledJob,
    ToolCallPart,
    ToolResult,
    ToolResultPart,
    ToolSpec,
    utc_text,
)
from tests.job_tools_kit import JobsBench
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, of_type, typed
from tests.run_history import SPEC
from tests.waiting_clock import JumpingClock
from tests.watch_kit import CHAT, begin_chat

SEARCH = "gmail__search"
ROSA: JsonObject = {"name": "Rosa", "address": "rosa@larkspur.example"}
OFFICE: JsonObject = {"name": "the building office", "address": "larkspur.example"}
PASSPORTS: JsonObject = {"name": "the page", "address": "https://passports.example/t"}
LEASE: JsonObject = {
    "name": "The lease",
    "email": {"account": "gmail", "senders": [ROSA, OFFICE]},
    "tells": [{"about": "the lease"}],
}
PAGE: JsonObject = {
    "name": "Passport times",
    "pages": {"pages": [PASSPORTS], "times": ["08:00"], "days": ["mon", "fri"]},
    "tells": [{"about": "free times in January"}],
}
_ANY: JsonObject = {"type": "object", "properties": {}}


class CheckDesk:
    """The chat, the model's tools and the store of checks. It is 07:35 UTC."""

    def __init__(self, folder: Path, spec: RunSpec = SPEC) -> None:
        self.bench = JobsBench(folder, "")
        begin_chat(self.bench.connection)
        self.bench.accounts = {
            "gmail": (SEARCH,),
            "calendar": ("calendar__list_events",),
        }
        self.zone: str | None = "UTC"
        self.spec = spec
        self.script: list[ScriptedReply] = []
        self.clock = JumpingClock()
        self.search_fails = False
        self.written = 0
        model = ModelByRequest(self._next)
        loop = in_memory(model, self.clock)
        self.parts = dataclasses.replace(
            self.bench.parts(), log=loop.log, clock=self.clock
        )
        checks = JoinedTools(
            CheckSetups(self.parts, lambda: self.zone), CheckChanges(self.parts)
        )
        tools = JoinedTools(self._mail(), checks)
        self.loop = dataclasses.replace(loop, tools=tools)

    def _next(self, request: ModelRequest) -> ScriptedReply:
        # Told to look once more whether to ask, it sends the same call again.
        newest = request.messages[-1].parts
        if any(
            isinstance(part, ToolResultPart) and part.text == ASK_FIRST
            for part in newest
        ):
            (call,) = self._last.parts
            assert isinstance(call, ToolCallPart)
            return asks(dataclasses.replace(call, id=f"{call.id}-again"))
        self._last = self.script.pop(0)
        return self._last

    def _mail(self) -> ScriptedTools:
        async def answer(arguments: JsonObject) -> ToolResult:
            del arguments
            text = "Rosa: the lease is attached."
            return ToolResult(text, self.search_fails, "none")

        spec = ToolSpec(SEARCH, "Search the made-up email.", _ANY)
        return ScriptedTools([ScriptedTool(spec, answer, taints=True)])

    def open_mail(self) -> None:
        """Let the model use the account's tools, as after it opened the account."""
        mail = GrantedSet("gmail", "Made-up mail.", (SEARCH,))
        self.spec = dataclasses.replace(
            self.spec, connector_sets=(mail,), preloaded_sets=("gmail",)
        )

    def without_checks(self) -> None:
        """Take the tools for checks away from the model."""
        self.loop = dataclasses.replace(self.loop, tools=self._mail())

    def write(self, text: str, *replies: ScriptedReply, chat: str = CHAT) -> None:
        """Send a message in the chat, and carry its run on as far as it goes."""
        self.script = list(replies)
        self.clock.wall_step += timedelta(minutes=1)
        self.written += 1
        message = typed(f"m{self.written}", text, utc_text(self.clock.now()))
        message = dataclasses.replace(message, conversation=chat)

        async def body() -> None:
            accepted = await self.loop.inbox.accept(message)
            assert not isinstance(accepted, Failure), accepted
            failed = await run_turn(chat, self.spec, self.loop.deps)
            assert not isinstance(failed, Failure), failed

        asyncio.run(body())
        assert self.script == [], "the model was asked fewer times than the test says"

    def set_up(self, **changes: JsonValue) -> None:
        """Set the lease check up, with these fields changed, and press Start."""
        self.write("Watch it.", calls(SET_UP_CHECK, {**LEASE, **changes}))
        self.write("yes", DONE)

    def change(self, *more: ScriptedReply, **fields: JsonValue) -> None:
        """Ask for a change of the lease check. `more` is what the model says after."""
        call = calls(CHANGE_CHECK, {"check": "the-lease", **fields})
        self.write("Change it.", call, *more)

    @property
    def events(self) -> tuple[Event, ...]:
        return asyncio.run(self.loop.events(CHAT))

    @property
    def questions(self) -> list[JsonObject]:
        """What you were asked, oldest first."""
        return [event.payload for event in of_type(self.events, "approval_asked")]

    @property
    def told(self) -> list[str]:
        """What the calls of tools gave the model, oldest first."""
        results = of_type(self.events, "tool_result")
        return [str(event.payload["text"]) for event in results]

    @property
    def checks(self) -> tuple[ScheduledJob, ...]:
        return self.bench.jobs()


def calls(name: str, arguments: JsonObject, call_id: str = "c1") -> ScriptedReply:
    return asks(ToolCallPart(id=call_id, name=name, arguments=arguments))
