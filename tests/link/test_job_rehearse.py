"""A rehearsal of a job you ask for over the link: its brief, its wait, its end."""

import asyncio
import dataclasses
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryJobLedger,
    InMemoryRolloutLedger,
)
from lamplighter.app.check_hashes import check_hashes, file_bytes
from lamplighter.app.link import JobsParts
from lamplighter.app.link.job_rehearse import (
    JOB_GONE,
    LOCAL_MODEL_DOWN,
)
from lamplighter.app.link.job_rehearsing import (
    CAP_REACHED,
    JobRehearsing,
    no_local_model,
)
from lamplighter.app.link.saved_job import NO_SUCH_JOB
from lamplighter.core import (
    CapsReached,
    owner_rehearsal_inbound,
    rehearsal_row,
)
from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.event_types import USER_MESSAGE
from lamplighter.core.policy import SHADOW_RUN
from lamplighter.ports import (
    Event,
    Failure,
    HealthCheck,
    Inbound,
    ModelProfile,
    NewEvent,
    OperationRow,
    ScheduledJob,
    Standing,
    rehearsal_session_id,
)
from lamplighter.ports.owner_records import JobRehearseParams, OperationCancelParams
from scripts.made_up_jobs import jobs_in
from tests.fake_clock import FakeClock
from tests.ladder_kit import SteeredHealth
from tests.link.act_kit import Linked, linked
from tests.link.version_kit import put_in_use, version_stores
from tests.model_samples import PROFILE
from tests.no_changes import NoChanges
from tests.run_history import History, call
from tests.saved_jobs_kit import store_of
from tests.schedule_kit import NO_REPOS
from tests.settings_text import GOOD, with_local_first, with_paid_first
from tests.watch_kit import NoFindings

JOBS = jobs_in("""
zone = "UTC"

[[jobs]]
id = "notes"
times = ["07:30"]
brief = "Read my made-up notes."

[[jobs]]
id = "diary"
times = ["21:00"]
brief = "Read my made-up diary."
kept_here = true
channel = "mac"

[[jobs]]
id = "report"
times = ["20:00"]
brief = "Write my made-up report."
skill = "weekly-report"
""")
# The fake clock's start, at the second: the rehearsal's key names it.
KEY = "notes@2026-11-26T07:35:12Z#rehearsal"
SESSION = rehearsal_session_id(KEY)
WAIT_S = 10.0


class YieldingClock(FakeClock):
    """A made-up clock whose sleep lets the test's other tasks run."""

    async def sleep(self, seconds: float) -> None:
        await super().sleep(seconds)
        await asyncio.sleep(0.001)


class FakeHealth:
    """A model of this Mac that is up or down as the test says."""

    def __init__(self, up: bool) -> None:
        self.up = up

    async def health(self) -> Failure | None:
        if self.up:
            return None
        return Failure(kind="unavailable", effect="none", message="down", source="t")


@dataclass
class Rehearsing:
    """A store's folder, the link, and what a rehearsal asked of the service."""

    store: Path
    log: InMemoryEventLog
    link: Linked
    reached: list[CapsReached]
    local: FakeHealth
    # The own model of each job whose models on this Mac were asked for.
    asked_for: list[str | None]
    skills: list[frozenset[str] | None]
    woken: list[None]
    stopped: list[str]

    async def start(self, job: str = "notes", request: str = "r-1") -> Any:
        params = JobRehearseParams(job=job, request_id=request)
        return await self.link.runner.run("job.rehearse", params, "Made-up Mac app")

    async def started(self, job: str = "notes") -> str:
        found = await self.start(job)
        assert isinstance(found, dict), found
        return cast(dict[str, Any], found["operation"])["id"]

    async def ended(self, operation_id: str) -> OperationRow:
        store = self.link.context.operations
        for _ in range(int(WAIT_S / 0.01)):
            if operation_id not in store.running():
                row = await store.store.get(operation_id)
                assert isinstance(row, OperationRow), row
                return row
            await asyncio.sleep(0.01)
        raise AssertionError(f"{operation_id} never ended")

    async def pending(self) -> list[Inbound]:
        found = await self.link.context.inbox.pending()
        assert not isinstance(found, Failure), found
        return [entry.inbound for entry in found]

    async def worked(self, history: History) -> None:
        # The worker's events of the rehearsal's session, as it saves them.
        saved = await self.log.read(SESSION, 0)
        assert not isinstance(saved, Failure), saved
        # The brief's own message is left out: its id is made from the inbox
        # row, which these made-up events do not come from.
        events = [e for e in history.events if e.type != USER_MESSAGE]
        new = [_as_new(event) for event in events[len(saved) :]]
        assert not isinstance(await self.log.append(SESSION, new, len(saved)), Failure)


def _as_new(event: Event) -> NewEvent:
    return NewEvent(
        type=event.type,
        v=event.v,
        payload=event.payload,
        at=event.at,
        run_id=event.run_id,
        step=event.step,
        duration_ms=event.duration_ms,
        cause=event.cause,
    )


def rehearsing(tmp_path: Path, settings: str = GOOD, *more: ScheduledJob) -> Rehearsing:
    """Give a link that rehearses `JOBS` on the config of `settings`."""
    store = tmp_path / "store"
    store.mkdir()
    reached = [NONE_REACHED]
    local = FakeHealth(True)
    asked_for: list[str | None] = []
    skills: list[frozenset[str] | None] = [frozenset({"weekly-report"})]
    woken: list[None] = []
    stopped: list[str] = []

    async def caps() -> CapsReached | Failure:
        return reached[0]

    async def local_models(
        own_model: str | None,
    ) -> Mapping[str, HealthCheck] | None | Failure:
        asked_for.append(own_model)
        return {"local": local}

    async def in_use(kept_here: bool) -> frozenset[str] | None | Failure:
        del kept_here
        return skills[0]

    async def profiles() -> Mapping[str, ModelProfile] | None | Failure:
        return {"local": dataclasses.replace(PROFILE, stays_on_mac=True)}

    parts = JobRehearsing(
        caps=caps,
        local_models=local_models,
        skills=in_use,
        profiles=profiles,
        wake=lambda: woken.append(None),
        stop=stopped.append,
    )
    jobs = JobsParts(
        InMemoryJobLedger(),
        store_of(*JOBS, *more),
        store,
        NO_REPOS,
        InMemoryRolloutLedger(),
        NoChanges(),
        NoFindings(),
    )
    log = InMemoryEventLog({}, 1_000_000)
    version = version_stores(tmp_path / "version", settings)
    put_in_use(version)
    link = linked(tmp_path / "link", YieldingClock(), jobs, parts, version, log=log)
    return Rehearsing(
        store, log, link, reached, local, asked_for, skills, woken, stopped
    )


def scene(test: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(asyncio.wait_for(test(), WAIT_S * 2))


def begun_run() -> History:
    history = History(SESSION)
    history.start(trigger="shadow")
    # As the worker saves it: with the code the run is on.
    started = history.events[1]
    payload = {**started.payload, "code_revision": "made-up-revision"}
    history.events[1] = dataclasses.replace(started, payload=payload)
    return history


def rehearsed_run(*results: str, given_up: int = 0) -> History:
    """The rehearsal's run, with one skipped call for each rule given.

    Then `given_up` outward calls held while all work is kept on this Mac,
    which a rehearsal gives up at once.
    """
    history = begun_run()
    for place, rule in enumerate(results):
        made = call(f"c{place}", "web_fetch")
        history.step_with(made)
        history.intent(made)
        history.add(
            "tool_result",
            {
                "call_id": made.id,
                "text": "Skipped.",
                "is_error": True,
                "harness": "shadow_skipped",
                "decision": "skipped",
                "rule_id": rule,
            },
        )
    for place in range(given_up):
        held = call(f"h{place}", "web_fetch")
        history.step_with(held)
        history.add(
            "tool_result",
            {
                "call_id": held.id,
                "text": "web_fetch was not run: all work is kept on this Mac.",
                "is_error": True,
                "harness": "lapsed",
            },
        )
    history.answered("I read them.")
    return history


def failed_run() -> History:
    """The rehearsal's run when its model never answered, so the harness says why."""
    history = begun_run()
    history.request()
    history.ready("The model did not answer.", "failed", "model_unavailable")
    history.end("failed", "model_unavailable")
    return history


def test_a_rehearsal_saves_its_brief_with_its_work_and_wakes_the_workers(
    tmp_path: Path,
) -> None:
    made = rehearsing(tmp_path)

    async def test() -> None:
        await made.started()
        (brief,) = await made.pending()
        assert brief.conversation == SESSION
        assert brief.native_id == KEY
        assert brief.channel == "shadow"
        # The work wakes the workers once it starts, after the act's save.
        for _ in range(100):
            if made.woken:
                break
            await asyncio.sleep(0.01)
        assert made.woken == [None]

    scene(test)


def test_a_rehearsal_is_told_what_a_run_of_the_job_would_be(tmp_path: Path) -> None:
    made = rehearsing(tmp_path)
    standing = Standing(
        headline="Two notes were new.",
        line="",
        next=(),
        due_at="2026-11-25T07:30:00.000Z",
        session_id="s" * 64,
        outside=False,
        kept_here=False,
    )

    async def test() -> None:
        saved = made.link.context.own.get(JobsParts).saved
        assert await saved.stand("notes", standing) is None
        wrote = [_as_new(event) for event in History("s" * 64).start().events[:2]]
        assert not isinstance(await made.log.append("s" * 64, wrote, 0), Failure)
        await made.started()
        (brief,) = await made.pending()
        assert brief.before is not None
        assert "Two notes were new." in brief.before.told

    scene(test)


def test_a_rehearsal_gives_its_run_and_what_it_did_not_do(tmp_path: Path) -> None:
    made = rehearsing(tmp_path)

    async def test() -> None:
        operation = await made.started()
        await asyncio.sleep(0.05)
        await made.worked(rehearsed_run(SHADOW_RUN, SHADOW_RUN))
        row = await made.ended(operation)
        assert row.state == "done", row
        shown = cast(dict[str, Any], row.result)
        assert shown["session"] == SESSION
        assert shown["refused"] == 2
        assert shown["saw_nothing"] is False
        assert shown["run"]["id"] == "run-1"
        assert (shown["reply"]["text"], shown["reply"]["source"]) == (
            "I read them.",
            "model",
        )

    scene(test)


def test_a_rehearsal_that_failed_gives_why_and_no_reply(tmp_path: Path) -> None:
    made = rehearsing(tmp_path)

    async def test() -> None:
        operation = await made.started()
        await made.worked(failed_run())
        shown = cast(dict[str, Any], (await made.ended(operation)).result)
        assert shown.get("reply") is None
        assert shown["run"]["detail"]["source"] == "harness"

    scene(test)


def test_an_outward_call_held_while_work_is_kept_here_counts_as_refused(
    tmp_path: Path,
) -> None:
    # While all work is kept on this Mac, an outward call is held before
    # the rehearsal's own rule sees it, and a rehearsal gives it up at once.
    made = rehearsing(tmp_path)

    async def test() -> None:
        operation = await made.started()
        await made.worked(rehearsed_run(SHADOW_RUN, given_up=1))
        shown = cast(dict[str, Any], (await made.ended(operation)).result)
        # So it saw nothing of the web or an account.
        assert (shown["refused"], shown["saw_nothing"]) == (2, True)

    scene(test)


def test_a_rehearsal_whose_job_left_before_it_started_ends_refused(
    tmp_path: Path,
) -> None:
    made = rehearsing(tmp_path)

    async def test() -> None:
        operation = await made.started()
        # The worker used the brief up with no run, as it does for a job gone.
        (entry,) = await _entries(made)
        routed = await made.link.context.inbox.mark_routed(entry.inbox_id, SESSION, 1)
        assert not isinstance(routed, Failure), routed
        await made.worked(_started_only())
        row = await made.ended(operation)
        assert row.state == "failed", row
        assert row.failure is not None
        assert row.failure.detail == {"reason": "no_such"}
        assert row.failure.message == JOB_GONE

    scene(test)


async def _entries(made: Rehearsing) -> Any:
    found = await made.link.context.inbox.pending()
    assert not isinstance(found, Failure), found
    return found


def _started_only() -> History:
    history = History(SESSION)
    history.add("session_started", {"channel": "shadow", "conversation": SESSION})
    return history


def test_a_rehearsal_whose_run_has_not_started_keeps_waiting(tmp_path: Path) -> None:
    made = rehearsing(tmp_path)

    async def test() -> None:
        operation = await made.started()
        # The session has started, and its brief waits to be taken.
        await made.worked(_started_only())
        await asyncio.sleep(0.2)
        assert operation in made.link.context.operations.running()
        await made.worked(rehearsed_run())
        assert (await made.ended(operation)).state == "done"

    scene(test)


def test_a_cancel_stops_the_rehearsal_s_run_as_a_stop_does(tmp_path: Path) -> None:
    made = rehearsing(tmp_path)

    async def test() -> None:
        operation = await made.started()
        params = OperationCancelParams(operation=operation, request_id="c-1")
        await made.link.runner.run("operation.cancel", params, "Made-up Mac app")
        for _ in range(100):
            if made.stopped:
                break
            await asyncio.sleep(0.01)
        assert made.stopped == [SESSION]
        stops = [row for row in await made.pending() if row.command == "stop"]
        assert [(row.conversation, row.channel) for row in stops] == [
            (SESSION, "shadow")
        ]
        await made.worked(rehearsed_run())
        assert (await made.ended(operation)).state == "cancelled"

    scene(test)


def test_a_job_that_is_not_there_is_refused(tmp_path: Path) -> None:
    made = rehearsing(tmp_path)

    async def test() -> None:
        found = await made.start("weeding")
        assert (found.reason, found.message.text) == ("no_such", NO_SUCH_JOB)
        assert await made.pending() == []

    scene(test)


def test_half_the_day_s_cap_spent_refuses_a_rehearsal(tmp_path: Path) -> None:
    made = rehearsing(tmp_path)
    made.reached[0] = dataclasses.replace(NONE_REACHED, half_spent=True)

    async def test() -> None:
        found = await made.start()
        assert (found.reason, found.message.text) == ("cap_reached", CAP_REACHED)
        assert await made.pending() == []

    scene(test)


def test_half_the_cap_spent_refuses_no_rehearsal_on_a_model_of_this_mac(
    tmp_path: Path,
) -> None:
    made = rehearsing(tmp_path, with_local_first())
    made.reached[0] = dataclasses.replace(NONE_REACHED, half_spent=True)

    async def test() -> None:
        await made.start()
        assert len(await made.pending()) == 1

    scene(test)


def test_a_model_that_hangs_holds_up_your_other_acts_only_briefly() -> None:
    async def hung(own_model: str | None) -> dict[str, HealthCheck]:
        return {name: SteeredHealth(hang=True) for name in ("local", "other")}

    # Only the models are read here.
    parts = cast(JobRehearsing, SimpleNamespace(local_models=hung))
    began = time.monotonic()
    refused = asyncio.run(no_local_model(parts, None, "down"))
    assert refused is not None
    assert time.monotonic() - began < 3.0


def test_a_job_kept_here_needs_a_model_of_this_mac_up(tmp_path: Path) -> None:
    made = rehearsing(tmp_path)
    made.local.up = False

    async def test() -> None:
        found = await made.start("diary")
        assert (found.reason, found.message.text) == (
            "local_model_down",
            LOCAL_MODEL_DOWN,
        )
        # A job on a model elsewhere takes no model of this Mac.
        assert isinstance(await made.start("notes", "r-2"), dict)
        made.local.up = True
        assert isinstance(await made.start("diary", "r-3"), dict)

    scene(test)


def test_a_job_kept_here_with_a_model_of_its_own_needs_that_one_up(
    tmp_path: Path,
) -> None:
    diary = next(job for job in JOBS if job.id == "diary")
    own = dataclasses.replace(diary, id="own", model="local")
    made = rehearsing(tmp_path, GOOD, own)

    async def test() -> None:
        assert isinstance(await made.start("own"), dict)
        assert made.asked_for == ["local"]

    scene(test)


def test_a_job_whose_skill_is_not_in_use_is_not_rehearsed(tmp_path: Path) -> None:
    made = rehearsing(tmp_path)

    async def test() -> None:
        for number, in_use in enumerate((frozenset({"trips"}), None)):
            made.skills[0] = in_use
            found = await made.start("report", f"r-{number}")
            assert (found.reason, found.message.text) == (
                "no_such",
                "The skill weekly-report this job works by is not in use. Put it"
                " back, or change the job.",
            )
        assert await made.pending() == []
        made.skills[0] = frozenset({"weekly-report"})
        assert isinstance(await made.start("report", "r-2"), dict)
        (brief,) = await made.pending()
        assert brief.skill == "weekly-report"

    scene(test)


NOTES = next(job for job in JOBS if job.id == "notes")


def test_a_job_whose_model_or_repository_has_left_the_settings_is_not_rehearsed(
    tmp_path: Path,
) -> None:
    gone = dataclasses.replace(NOTES, id="gone", model="made-up-model")
    coding = dataclasses.replace(NOTES, id="coding", code="shop")
    here = dataclasses.replace(NOTES, id="here", model="local")
    made = rehearsing(tmp_path, GOOD, gone, coding, here)

    async def test() -> None:
        for job, why in (
            ("gone", "its model made-up-model is not in your settings"),
            ("coding", "it codes in shop, and your settings have no [code] table"),
        ):
            found = await made.start(job, job)
            assert found.reason == "no_such"
            assert found.message.text == (
                f"This job can't run: {why}. Put it back, or change the job."
            )
        assert await made.pending() == []
        assert isinstance(await made.start("here", "r-here"), dict)

    scene(test)


def test_half_the_cap_spent_refuses_no_rehearsal_on_the_job_s_own_free_model(
    tmp_path: Path,
) -> None:
    here = dataclasses.replace(NOTES, id="here", model="local")
    made = rehearsing(tmp_path, with_paid_first(), here)
    made.reached[0] = dataclasses.replace(NONE_REACHED, half_spent=True)

    async def test() -> None:
        assert (await made.start("notes")).reason == "cap_reached"
        assert isinstance(await made.start("here", "r-2"), dict)

    scene(test)


def test_the_brief_is_the_one_the_worker_builds_again_from_the_key(
    tmp_path: Path,
) -> None:
    made = rehearsing(tmp_path)

    async def test() -> None:
        await made.started("diary")
        (brief,) = await made.pending()
        assert brief.kept_here
        # The row is not stored: the worker builds it again from the key.
        hashes = check_hashes(made.store, JOBS, file_bytes)
        row = rehearsal_row(brief.native_id, JOBS, hashes)
        assert row is not None
        assert owner_rehearsal_inbound(row) == brief
        # A job that was removed gives no row.
        assert rehearsal_row(brief.native_id, (), {}) is None

    scene(test)


def test_the_same_request_sent_twice_puts_one_brief(tmp_path: Path) -> None:
    made = rehearsing(tmp_path)

    async def test() -> None:
        first = await made.start()
        second = await made.start()
        assert first == second
        assert len(await made.pending()) == 1

    scene(test)
