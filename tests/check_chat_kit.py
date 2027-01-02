"""A made-up chat with a check in it, on a store on the drive, for tests of telling."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable
from pathlib import Path
from zoneinfo import ZoneInfo

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.sqlite import (
    SqliteEventLog,
    SqliteFindingStore,
    SqliteJobStore,
    SqliteOutbox,
)
from lamplighter.app.finding_teller import FindingTeller, FindingTellerParts
from lamplighter.core import run_turn
from lamplighter.core.link import Outside, SessionFold, fold, new_fold
from lamplighter.core.upcasters import UPCASTERS
from lamplighter.ports import (
    Event,
    Failure,
    Finding,
    JobPut,
    ModelRequest,
    SavedFinding,
    ScheduledJob,
    TextPart,
    Watch,
    job_hash,
    job_json,
)
from tests.loop_kit import in_memory
from tests.memory_kit import YOU
from tests.model_by_request import ModelByRequest
from tests.run_history import SPEC, inbound
from tests.sqlite.helpers import AT, opened
from tests.waiting_clock import JumpingClock
from tests.watch_kit import CHAT, EMAIL, check_job

MOST = 1_000_000


class CheckChat:
    """The chat, its check, and the teller that brings the two together.

    It starts with one run of the chat, the one that set the check up. `busy` says
    that another chat is carried on now.
    """

    def __init__(self, folder: Path, watch: Watch = EMAIL) -> None:
        connection = self.connection = opened(folder / "state.db")
        self.clock = JumpingClock()
        self.script: list[ScriptedReply] = []
        self.asked: list[ModelRequest] = []
        loop = in_memory(ModelByRequest(self._next, self.clock), self.clock)
        self.log = SqliteEventLog(connection, UPCASTERS, MOST)
        self.outbox = SqliteOutbox(connection, self.clock, MOST)
        self.loop = dataclasses.replace(loop, log=self.log, outbox=self.outbox)
        self.jobs = SqliteJobStore(connection)
        self.findings = SqliteFindingStore(connection)
        self.busy = False
        self.chat_spec = SPEC
        self.zone = ZoneInfo("UTC")
        self.write("Tell me about the lease.", says("I will."))
        self.check = check_job(watch)
        assert run(self.jobs.put(JobPut(self.check, None, YOU), AT)) is None
        self.teller = FindingTeller(self.parts())

    def _next(self, request: ModelRequest) -> ScriptedReply:
        self.asked.append(request)
        return self.script.pop(0)

    def parts(self) -> FindingTellerParts:
        return FindingTellerParts(
            saved=self.jobs,
            findings=self.findings,
            log=self.log,
            outbox=self.outbox,
            clock=self.clock,
            ids=self.loop.ids,
            zone=lambda: self.zone,
            if_idle=self._if_idle,
            wake=lambda: None,
        )

    async def _if_idle(
        self, work: Callable[[], Awaitable[Failure | None]]
    ) -> Failure | None:
        return None if self.busy else await work()

    def write(
        self, text: str, *replies: ScriptedReply, answers: str | None = None
    ) -> None:
        """Send a message in the chat, and let its run answer."""
        self.script = list(replies)
        message = inbound(f"m{len(self.asked)}", text, CHAT)
        message = dataclasses.replace(message, answers=answers)
        assert not isinstance(run(self.loop.inbox.accept(message)), Failure)
        found = run(run_turn(CHAT, self.chat_spec, self.loop.deps))
        assert not isinstance(found, Failure), found

    def change(self, **fields: object) -> None:
        """Save the check with these fields changed."""
        changed = dataclasses.replace(self.check, **fields)  # pyright: ignore[reportArgumentType]
        put = JobPut(changed, job_hash(job_json(self.check)), YOU)
        assert run(self.jobs.put(put, AT)) is None
        self.check: ScheduledJob = changed

    def found(self, *findings: Finding) -> None:
        assert run(self.findings.save(findings)) is None

    def tick(self) -> None:
        failed = run(self.teller.tick())
        assert failed is None, failed

    @property
    def waiting(self) -> tuple[SavedFinding, ...]:
        waiting = run(self.findings.waiting())
        assert not isinstance(waiting, Failure), waiting
        return waiting

    @property
    def events(self) -> tuple[Event, ...]:
        events = run(self.log.read(CHAT, 0))
        assert not isinstance(events, Failure), events
        return events

    @property
    def replies(self) -> list[str]:
        """What stands in the chat as replies, oldest first."""
        ready = [e for e in self.events if e.type == "reply_ready"]
        return [str(event.payload["text"]) for event in ready]

    @property
    def sent(self) -> list[str]:
        """What is in the outbox for the chat, oldest first."""
        rows = run(self.outbox.due())
        assert not isinstance(rows, Failure), rows
        return [row.text for row in rows]

    @property
    def folded(self) -> SessionFold:
        """The chat as the app is shown it. Every event has to find its place."""
        state = new_fold(CHAT, Outside())
        for event in self.events:
            folded = fold(state, event)
            assert folded.placed, event.type
            state = folded.fold
        return state


def says(text: str) -> ScriptedReply:
    return ScriptedReply((TextPart(text),), "end")


def run[T](work: Awaitable[T]) -> T:
    async def waited() -> T:
        return await work

    return asyncio.run(waited())
