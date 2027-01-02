"""Several runs of one job, one after the other, each on the loop's own code.

Each run is claimed, told what came before it and carried out as the service
does it, on stores in memory. The model says what the test gives it.
"""

import asyncio
import dataclasses
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from lamplighter.adapters import ScriptedReply
from lamplighter.core import (
    JobStores,
    RunSpec,
    Turned,
    came_before,
    job_run_spec,
    run_turn,
)
from lamplighter.core.day_tally import NONE_REACHED, CapsReached
from lamplighter.core.job_ending import END_JOB
from lamplighter.core.job_runs import job_inbound
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.core.rehearsals import owner_rehearsal_inbound
from lamplighter.ports import (
    CLAIMS,
    AtTimes,
    CameBefore,
    Event,
    Failure,
    Inbound,
    JobPut,
    JsonValue,
    OccurrenceRow,
    ScheduledJob,
    Standing,
    TextPart,
    ToldLine,
    ToolCallPart,
    ToolProvider,
    job_hash,
    job_json,
    utc_text,
)
from tests.ladder_kit import on_this_mac
from tests.loop_kit import Loop, in_memory
from tests.memory_kit import YOU
from tests.model_by_request import Choose, ModelByRequest
from tests.model_samples import PROFILE
from tests.run_history import SPEC, inbound
from tests.saved_jobs_kit import store_of
from tests.waiting_clock import JumpingClock

VENUE = ScheduledJob(
    id="venue",
    name="Venue",
    zone="UTC",
    starts=(AtTimes(("09:00",), ("mon", "tue", "wed", "thu", "fri", "sat", "sun")),),
    told=(ToldLine("Find a made-up venue."),),
    check=CLAIMS,
)
START = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
CHAT = SPEC


def says(text: str) -> ScriptedReply:
    return ScriptedReply((TextPart(text),), "end")


def ends(
    headline: str = "Asked two venues", ending: str = "done", **more: JsonValue
) -> ScriptedReply:
    """Give the call that says how the job went."""
    news = {"user_must": "", "otherwise": ""}
    arguments = {"ending": ending, "headline": headline, **news, **more}
    return ScriptedReply((ToolCallPart("e1", END_JOB, arguments),), "tool_calls")


def asks(text: str, *answers: str) -> dict[str, JsonValue]:
    return {"text": text, "answers": list(answers)}


class JobLife:
    """A job, its runs so far, and the next one."""

    def __init__(
        self,
        job: ScheduledJob = VENUE,
        tools: Callable[[JumpingClock], ToolProvider] | None = None,
        spec: RunSpec = SPEC,
    ) -> None:
        self.spec = spec
        self.caps = NONE_REACHED
        self.script: list[ScriptedReply] = []
        # The next reply of the script, or for a test that sets it, by the request.
        self.choose: Choose = lambda _request: self.script.pop(0)
        clock = self.clock = JumpingClock()
        on_mac = dataclasses.replace(PROFILE, stays_on_mac=job.kept_here)
        self.model = ModelByRequest(
            lambda request: self.choose(request), clock, profile=on_mac
        )
        self.loop: Loop = in_memory(
            self.model, clock, None if tools is None else tools(clock)
        )
        self.saved = store_of(job)
        self.stores = JobStores(
            self.saved, self.loop.jobs, self.loop.log, artifacts=None
        )
        self.days = 0

    @property
    def job(self) -> ScheduledJob:
        (found,) = _of(asyncio.run(self.saved.all()))
        return found.job

    @property
    def standing(self) -> Standing | None:
        (found,) = _of(asyncio.run(self.saved.all()))
        return found.standing

    def change(self, **fields: object) -> None:
        """Save the job with these fields changed."""
        job = self.job
        put = JobPut(
            dataclasses.replace(job, **fields),  # pyright: ignore[reportArgumentType]
            job_hash(job_json(job)),
            YOU,
        )
        assert asyncio.run(self.saved.put(put, utc_text(START))) is None

    def claim(self, late: timedelta = timedelta()) -> OccurrenceRow:
        """Give the row of the job's next day, saved as claimed this late."""
        at = START + timedelta(days=self.days)
        self.days += 1
        self.clock.wall_step += at + late - self.clock.now()
        row = facts_of(self.job, {}, at).claimed(at + late, "on_time")
        assert asyncio.run(self.loop.jobs.record_tick((row,), {}, ())) is None
        return row

    def before(self, row: OccurrenceRow) -> CameBefore | None:
        return _of(asyncio.run(came_before(row, self.stores)))

    def run(self, *replies: ScriptedReply) -> OccurrenceRow:
        """Claim the next day and carry its run out, and settle it as done."""
        row = self.claim()
        self.carry_on(row, *replies)
        at = utc_text(self.loop.clock.now())
        assert asyncio.run(self.loop.jobs.move(row.key, "ok", None, at)) is None
        return row

    def carry_on(self, row: OccurrenceRow, *replies: ScriptedReply) -> None:
        brief = job_inbound(row, None, self.before(row))
        _of(asyncio.run(self.loop.inbox.accept(brief)))
        spec = (
            on_this_mac(self.spec, kept_here=True) if self.job.kept_here else self.spec
        )
        self.turn(row, job_run_spec(spec), *replies)

    def rehearse(self, row: OccurrenceRow) -> CameBefore | None:
        return owner_rehearsal_inbound(row, self.before(row)).before

    def write(
        self,
        row: OccurrenceRow,
        text: str,
        answers: str | None = None,
        outside: bool = False,
    ) -> None:
        """Send a message in the chat of a run, and let a chat's run answer it."""
        native_id = f"m{len(self.events(row))}"
        message = inbound(native_id, text, row.session_id or "")
        message = dataclasses.replace(message, answers=answers, outside=outside)
        _of(asyncio.run(self.loop.inbox.accept(message)))
        self.turn(row, CHAT, says("Noted."))

    def put_in(self, row: Inbound) -> None:
        """Put a row in the inbox, as a channel or the app does."""
        _of(asyncio.run(self.loop.inbox.accept(row)))

    def answer(
        self, row: OccurrenceRow, text: str, spec: RunSpec, *replies: ScriptedReply
    ) -> Turned:
        """Type an answer to the question that waits, and carry the session on."""
        at = self.now()
        typed = inbound(f"a{len(self.events(row))}", text, row.session_id or "")
        self.put_in(dataclasses.replace(typed, sent_at=at, received_at=at))
        return self.turn(row, spec, *replies)

    def now(self) -> str:
        return utc_text(self.clock.now())

    async def _caps_reached(self) -> CapsReached | Failure:
        return self.caps

    def turn(
        self, row: OccurrenceRow, spec: RunSpec, *replies: ScriptedReply
    ) -> Turned:
        self.script = list(replies)
        deps = dataclasses.replace(
            self.loop.deps,
            jobs=self.loop.jobs,
            saved_jobs=self.saved,
            daily_cap=self._caps_reached,
        )
        turned = _of(asyncio.run(run_turn(row.session_id or "", spec, deps)))
        assert self.script == [], "the model was asked fewer times than the test says"
        return turned

    def events(self, row: OccurrenceRow) -> tuple[Event, ...]:
        return asyncio.run(self.loop.events(row.session_id or ""))


def _of[T](found: T | Failure) -> T:
    assert not isinstance(found, Failure), found
    return found
