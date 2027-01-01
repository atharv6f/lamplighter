"""A made-up job that may post in one channel by itself, and how its texts are read."""

import asyncio
import dataclasses
import json
from collections.abc import Sequence

from lamplighter.adapters import MadeUpWorld, ScriptedReply, WorldTools
from lamplighter.core import Turned, job_run_spec
from lamplighter.core.accounts import Account
from lamplighter.core.connector_grant import GrantedSet
from lamplighter.core.put_aside import follow_up_spec
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    Failure,
    InboxEntry,
    JsonObject,
    LookUp,
    OccurrenceRow,
    Plan,
    ScheduledJob,
    SendLine,
    SendRule,
    ToldLine,
    ToolCallPart,
    ToolEntry,
    ToolResult,
)
from tests.job_life_kit import VENUE, JobLife, ends, says
from tests.question_kit import asks
from tests.run_history import SPEC
from tests.waiting_clock import JumpingClock

SEND = "slack__send_message"
READ = "slack__read_channel"
NOTES = "notes__read"
CLUB = "C0123ABC"
FINDS = LookUp("slack__search_channels", "query", "Name:", "ID:")
RULE = SendRule("to", ("text",), FINDS)
LINE = SendLine(SEND, CLUB, "#book-club", 1)
BRIEF = "Every month, tell the book club the next book and the date."
CLUB_JOB = dataclasses.replace(
    VENUE,
    id="book-club",
    name="Book club",
    told=(ToldLine(BRIEF),),
    connector_tools=(NOTES, READ, SEND),
    sends=(LINE,),
)
TOLD = "Next is Dune, at the library."
# A card waits for three days, as a job's does.
SLACK = Account("slack", "slack", "Slack", "Slack")
WAITING = dataclasses.replace(
    SPEC,
    approval_ms=3 * 86_400_000,
    connector_sets=(
        GrantedSet("notes.all", "Notes.", (NOTES,)),
        GrantedSet("slack.all", "A chat app.", (READ, SEND), SLACK),
    ),
    preloaded_sets=("notes.all", "slack.all"),
)


class ClubTools:
    """A made-up chat app's two tools, and notes. Satisfies ToolProvider.

    `texts` is what each read gives, by the tool's name. `reached` names each tool
    that was carried out.
    """

    def __init__(self, world: MadeUpWorld, clock: JumpingClock) -> None:
        self.texts = {READ: TOLD, NOTES: "Nothing here."}
        self.reached: list[str] = []
        self._world = WorldTools(world, clock)

    def list_tools(self) -> tuple[ToolEntry, ...]:
        found = {each.spec.name: each for each in self._world.list_tools()}
        send = _named(found["post"], SEND)
        reads = [_named(found["page"], name) for name in (NOTES, READ)]
        schema = send.spec.arguments_schema
        assert isinstance(schema["properties"], dict)
        # A post may be an answer in a thread, which no line covers.
        more: JsonObject = {**schema["properties"], "thread": {"type": "string"}}
        wider = dataclasses.replace(
            send.spec, arguments_schema={**schema, "properties": more}
        )
        return (*reads, dataclasses.replace(send, spec=wider, sends=RULE))

    def target(self, name: str, arguments: JsonObject) -> str:
        return self._world.target("post" if name == SEND else "page", arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        self.reached.append(name)
        return ToolResult(self.texts.get(name, "Hello."), is_error=False, effect="none")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        return await self._world.plan("post", arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        self.reached.append(name)
        return await self._world.apply("post", arguments, plan)

    async def check(self, probe: JsonObject) -> bool | None:
        return None


def _named(entry: ToolEntry, name: str) -> ToolEntry:
    return dataclasses.replace(entry, spec=dataclasses.replace(entry.spec, name=name))


class Club(JobLife):
    """The job, its runs, and what was posted."""

    def __init__(
        self,
        spec: RunSpec = WAITING,
        provider: type[ClubTools] = ClubTools,
        job: ScheduledJob = CLUB_JOB,
    ) -> None:
        self.world = MadeUpWorld(texts={})
        self.tools: ClubTools

        def tools(clock: JumpingClock) -> ClubTools:
            self.tools = provider(self.world, clock)
            return self.tools

        super().__init__(job=job, tools=tools, spec=spec)

    @property
    def posted(self) -> list[tuple[str, str]]:
        return self.world.posted

    def writes(self, *calls: ToolCallPart, ending: str = "done") -> OccurrenceRow:
        """Run the job once: it reads the channel, and these calls are put aside."""
        return self.run(
            asks(ToolCallPart("r1", READ, {}), ToolCallPart("r2", NOTES, {})),
            asks(*calls),
            ends(ending=ending),
            says("The text is written."),
        )

    def follow(self, row: OccurrenceRow, *replies: ScriptedReply) -> Turned:
        """Carry the session's follow-up on, on the settings the worker gives it."""
        return self.turn(row, follow_up_spec(job_run_spec(self.spec)), *replies)

    def reads(self, row: OccurrenceRow) -> list[JsonObject]:
        """Give what each reading of a text found, as saved."""
        found = [e.payload["read"] for e in self.events(row) if e.type == "send_read"]
        return [each for each in found if isinstance(each, dict)]

    def cards(self, row: OccurrenceRow) -> list[str]:
        """Give what each question of the session shows."""
        return [
            f"{e.payload['summary']}\n{e.payload.get('reason')}"
            for e in self.events(row)
            if e.type == "approval_asked"
        ]

    def waiting(self, row: OccurrenceRow) -> list[InboxEntry]:
        pending = asyncio.run(self.loop.pending())
        return [each for each in pending if each.inbound.conversation == row.session_id]

    def sent_effects(self, row: OccurrenceRow) -> list[str]:
        found = asyncio.run(self.loop.deps.ledger.effects_of(row.session_id or ""))
        assert not isinstance(found, Failure)
        return [each.state for each in found]


def post(text: str = TOLD, to: str = CLUB, call_id: str = "c1") -> ToolCallPart:
    return ToolCallPart(call_id, SEND, {"to": to, "text": text})


def finds(
    *said: tuple[str, Sequence[str]], meant: bool = True, because: str = ""
) -> ScriptedReply:
    """Give a reading's answer: each thing the text says, and the words it rests on."""
    says_ = [{"what": what, "from": list(of), "meant": meant} for what, of in said]
    return says(json.dumps({"says": says_, "stop": because != "", "because": because}))


FINE = finds(("the next book is Dune, at the library", [TOLD]))
