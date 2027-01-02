"""Drafting a job from the form over the link: the job, and its check drafted, tried."""

import asyncio
import dataclasses
import json
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters import (
    CountingIds,
    FileLedger,
    ScriptedBreak,
    ScriptedReply,
    SystemClock,
)
from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.adapters.script_check import measured_path
from lamplighter.adapters.sqlite import (
    SqliteChangeStore,
    SqliteFindingStore,
    SqliteJobLedger,
    SqliteJobStore,
)
from lamplighter.app.check_drafting import drafted_check_name
from lamplighter.app.config import Config
from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.job_drafts import (
    DRAFTS_FOLDER,
    draft_checks,
    making_folder,
    read_draft,
)
from lamplighter.app.link import JobsParts
from lamplighter.app.link.checks_parts import CheckRunning, ChecksParts
from lamplighter.app.link.job_draft import (
    ASKING,
    ASKING_AGAIN,
    ASKING_AGAIN_GOT_WRONG,
    CAP_REACHED,
    GOES_OUT,
    MOST_DRAFTS,
    NO_CONFIG,
    NO_FAIR_CHECK,
    NO_MODEL,
    NO_NAME,
    NO_SKILL,
    NO_ZONE,
    NOT_ANSWERED,
    NOT_TRIED,
    WAITING,
)
from lamplighter.app.link.job_drafting import JobDrafting
from lamplighter.app.link.jobs import job_list
from lamplighter.app.link.saved_job import NO_SUCH_JOB
from lamplighter.app.link.skill_reach import JOBS_STAYS
from lamplighter.app.model_set import ModelSet
from lamplighter.app.own_files import ReadSkill
from lamplighter.app.skill_header import skill_file_text, with_kept_mark
from lamplighter.core import CapsReached, cost_micro_dollars
from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.event_types import SPEND_NOTED
from lamplighter.core.job_settings import CodeRepos
from lamplighter.core.link.job_drafts import SENDS_OUT
from lamplighter.core.route_table import Route
from lamplighter.ports import (
    CLAIMS,
    ActChange,
    Failure,
    ModelRequest,
    OperationRow,
    ScheduledJob,
    TextPart,
    ToolEntry,
    ToolResultPart,
)
from lamplighter.ports.owner_records import (
    Confirm,
    JobDraft,
    JobDraftParams,
    JobForm,
    JobListParams,
    JobSaveParams,
    OperationCancelParams,
)
from scripts.made_up_jobs import jobs_in, saved_in, set_jobs
from tests.check_draft_kit import (
    USAGE,
    draft_reply,
    drafted_arguments,
    drafted_cases,
)
from tests.config_kit import loaded
from tests.fake_clock import FakeClock
from tests.link.act_kit import Linked, asked, linked, present, refused
from tests.link.version_kit import put_in_use, skill_in_use, version_stores
from tests.loop_kit import note_tools
from tests.model_by_request import ModelByRequest, model_set
from tests.planted_kit import TOTAL, planting
from tests.schedule_kit import NO_REPOS
from tests.settings_text import with_local
from tests.sqlite.helpers import opened

(NOTES,) = jobs_in("""
zone = "UTC"

[[jobs]]
id = "notes"
times = ["07:30"]
brief = "Read my made-up notes."
""")
# Real scripts run for each planted case, so a draft's end is waited for.
WAIT_S = 30.0
TIDY = JobForm(
    name="Tidy desk",
    brief="Tidy the made-up desk.",
    every_minutes=30,
    reply_place="mac",
    mode="auto",
    draft_check=True,
)
CHECK = drafted_check_name("tidy-desk", TOTAL.decode())
CODING_REPOS = ("made-up/repo",)


# The tools the made-up config has, which only read: `note` and `tick`.
READING = note_tools(FakeClock()).list_tools()


class FakeHealth:
    """A health check that says the model is down, or up once the test says so."""

    def __init__(self, up: bool) -> None:
        self.up = up

    async def health(self) -> Failure | None:
        if self.up:
            return None
        return Failure(
            kind="unavailable", effect="none", message="down", source="made-up"
        )


@dataclass
class Drafting:
    """A store with a job, the bench's book, a made-up drafter, and the link."""

    store: Path
    connection: sqlite3.Connection
    model: ModelByRequest
    config: Config
    link: Linked
    reached: list[CapsReached]
    saved: list[ActChange]
    local_up: FakeHealth
    built: list[ModelSet] = field(default_factory=list[ModelSet])
    cannot_run: list[Failure] = field(default_factory=list[Failure])
    # What the drafting is told of the tools of the config in use.
    tools_of: list[tuple[ToolEntry, ...] | Failure] = field(
        default_factory=lambda: [READING]
    )

    async def set(self, *jobs: ScheduledJob) -> None:
        """Make these the jobs, as another writer of the store would."""
        await set_jobs(self.connection, jobs)

    async def start(self, form: JobForm = TIDY, request: str = "r-1") -> Any:
        params = JobDraftParams(form=form, request_id=request)
        return await self.link.runner.run("job.draft", params, "Made-up Mac app")

    async def started(self, form: JobForm = TIDY, request: str = "r-1") -> str:
        found = await self.start(form, request)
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

    async def cancelled(self, operation_id: str) -> None:
        cancel = OperationCancelParams(operation=operation_id, request_id="r-2")
        found = await self.link.runner.run("operation.cancel", cancel, "app")
        assert not isinstance(found, Failure), found

    async def drafted(
        self, form: JobForm = TIDY, request: str = "r-1"
    ) -> dict[str, Any]:
        row = await self.ended(await self.started(form, request))
        assert row.state == "done", row
        return cast(dict[str, Any], row.result)

    async def listed(self) -> tuple[JobDraft, ...]:
        found = await job_list(self.link.context, JobListParams())
        assert not isinstance(found, Failure), found
        return found.drafts

    def noted(self) -> list[dict[str, Any]]:
        return [
            cast(dict[str, Any], event.payload)
            for change in self.saved
            if change.service is not None
            for event in change.service.events
            if event.type == SPEND_NOTED
        ]


def drafting(
    tmp_path: Path,
    reply: Callable[[ModelRequest], ScriptedReply | ScriptedBreak] = (
        lambda request: draft_reply()
    ),
    zone: str | None = "UTC",
    repos: CodeRepos = NO_REPOS,
    seconds: float = 0.0,
    routes: tuple[Route, ...] | None = None,
) -> Drafting:
    plant = planting(tmp_path)
    store = plant.parts.store_dir
    store.mkdir(parents=True, exist_ok=True)
    # The acts of the link save the job, so both are on its database.
    connection = opened(tmp_path / "link" / "state.db")
    asyncio.run(set_jobs(connection, (NOTES,)))
    book = cast(FileLedger, plant.parts.ledger)
    config = loaded(tmp_path, with_local())
    # One skill in use, which a job may work by.
    skill = ReadSkill("weekly-report", "Made-up skill.", "Do it.\n", (), (), "")
    own = dataclasses.replace(config.own, skills=(skill,))
    config = dataclasses.replace(config, own=own, routes=routes or config.routes)
    model = ModelByRequest(reply, SystemClock(), seconds)
    reached = [NONE_REACHED]
    saved: list[ActChange] = []
    local_up = FakeHealth(True)
    built: list[ModelSet] = []
    cannot_run: list[Failure] = []
    tools_of: list[tuple[ToolEntry, ...] | Failure] = [READING]

    async def config_now() -> Config | Failure:
        return cannot_run[0] if cannot_run else config

    def models(config: Config) -> ModelSet:
        made = model_set(config, model)
        made = ModelSet(made.clients, {"local": local_up}, made.close)
        built.append(made)
        return made

    async def tools(config: Config) -> tuple[ToolEntry, ...] | Failure:
        return tools_of[0]

    async def caps() -> CapsReached | Failure:
        return reached[0]

    async def save(change: ActChange) -> int | Failure:
        saved.append(change)
        return len(saved)

    parts = JobDrafting(
        config=config_now,
        models=models,
        caps=caps,
        save=save,
        running=CheckRunning(plant.check_of, plant.parts.scratch_dir),
        tools=tools,
        ids=CountingIds("draft"),
        code_revision="made-up-revision",
        zone=lambda: zone,
    )
    jobs = JobsParts(
        SqliteJobLedger(connection),
        SqliteJobStore(connection),
        store,
        repos,
        InMemoryRolloutLedger(),
        SqliteChangeStore(connection),
        SqliteFindingStore(connection),
    )
    checks = ChecksParts(plant.parts.checks_dir, book)
    in_use = version_stores(tmp_path / "version", with_local())
    put_in_use(in_use)
    link = linked(tmp_path / "link", FakeClock(), jobs, checks, parts, in_use)
    return Drafting(
        store,
        connection,
        model,
        config,
        link,
        reached,
        saved,
        local_up,
        built,
        cannot_run,
        tools_of,
    )


def scene(test: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(asyncio.wait_for(test(), WAIT_S * 2))


async def saved(made: Drafting, result: dict[str, Any]) -> dict[str, str]:
    """Save the draft with your yes, and give each job with its check."""
    params = JobSaveParams(
        draft=result["draft"], draft_hash=result["draft_hash"], request_id="r-save"
    )
    first = await made.link.runner.run("job.save", params, "Made-up Mac app")
    confirm = present(asked(first, "press")[0])
    params = dataclasses.replace(params, confirm=confirm)
    found = await made.link.runner.run("job.save", params, "Made-up Mac app")
    assert isinstance(found, dict), found
    now = await saved_in(made.connection)
    return {each.job.id: each.job.check for each in now}


def test_a_drafted_check_is_tried_on_its_cases_and_the_draft_waits_whole(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        result = await made.drafted()
        assert result["job"]["id"] == "tidy-desk"
        assert (result["strength"], result["level"], len(result["planted"])) == (
            "verifies",
            "press",
            9,
        )
        assert result["check_text"]["text"] == TOTAL.decode()
        (shown,) = await made.listed()
        assert (shown.draft, shown.draft_hash) == (
            result["draft"],
            result["draft_hash"],
        )
        checks = draft_checks(made.store, shown.draft)
        assert (checks / f"{CHECK}.sh").read_bytes() == TOTAL
        assert measured_path(checks, CHECK).is_file()
        # The brief went to the drafter, and nothing of your other jobs did.
        (request,) = made.model.requests
        assert "Tidy the made-up desk." in str(request.messages)
        assert "Read my made-up notes." not in str(request.messages)
        # No job is set up until the save.
        assert [each.job for each in await saved_in(made.connection)] == [NOTES]

    scene(test)


def test_the_drafter_s_spend_is_noted_where_the_day_s_caps_count_it(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        await made.drafted()
        prices = made.config.models[0].named().prices
        assert prices is not None
        cost = cost_micro_dollars(USAGE, prices)
        assert cost is not None and cost > 0
        assert made.noted() == [{"micro_dollars": cost, "runs": 0, "by": "job.draft"}]
        assert sum(1 for _ in made.built) == 1

    scene(test)


def test_a_saved_draft_sets_up_the_job_with_its_tried_check(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        result = await made.drafted()
        assert await saved(made, result) == {"notes": CLAIMS, "tidy-desk": CHECK}
        assert await made.listed() == ()

    scene(test)


@pytest.mark.parametrize("asked_for", [None, False])
def test_a_new_job_that_asks_for_no_check_is_drafted_at_once_and_set_up(
    tmp_path: Path, asked_for: bool | None
) -> None:
    made = drafting(tmp_path)
    # A day at its cap drafts no check, and this job wants none.
    made.reached[0] = CapsReached(micro_dollars=5_000_000, runs=None, half_spent=True)
    form = dataclasses.replace(TIDY, draft_check=asked_for)

    async def test() -> None:
        async with made.link.context.own.get(JobDrafting).one_at_a_time:
            result = await made.drafted(form)
        assert (result["check_text"], result["planted"]) == (None, [])
        assert made.model.requests == []
        assert await saved(made, result) == {"notes": CLAIMS, "tidy-desk": CLAIMS}

    scene(test)


def test_a_job_s_check_can_be_taken_off(tmp_path: Path) -> None:
    made = drafting(tmp_path)
    form = dataclasses.replace(NOTES_WITH_A_NEW_CHECK, draft_check=False)

    async def test() -> None:
        await made.set(dataclasses.replace(NOTES, check="notes-ok"))
        result = await made.drafted(form)
        assert (result["changed"], result["check_text"]) == (["check"], None)
        assert made.model.requests == []
        assert await saved(made, result) == {"notes": CLAIMS}

    scene(test)


def test_a_change_of_a_job_keeps_its_id_and_names_what_it_replaces(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)
    form = JobForm(
        id="notes",
        brief="Read my made-up notes twice.",
        times=("07:30",),
        reply_place="phone",
        mode="auto",
        draft_check=True,
    )

    async def test() -> None:
        result = await made.drafted(form)
        assert result["job"]["id"] == "notes"
        assert result["replaces"] is not None
        assert result["changed"] == ["brief", "check"]

    scene(test)


def test_a_change_that_leaves_the_words_alone_is_drafted_at_once_and_saved(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)
    # No check is drafted, so none of these stands in its way.
    made.reached[0] = CapsReached(micro_dollars=5_000_000, runs=None, half_spent=True)
    form = JobForm(
        id="notes",
        brief="Read my made-up notes.",
        connector_tools=("mail__search",),
        reply_place="phone",
        mode="auto",
    )

    async def save(result: dict[str, Any], confirm: Confirm | None = None) -> object:
        params = JobSaveParams(
            draft=result["draft"],
            draft_hash=result["draft_hash"],
            request_id="r-2",
            confirm=confirm,
        )
        return await made.link.runner.run("job.save", params, "Made-up Mac app")

    async def test() -> None:
        # Another job's check is being drafted meanwhile.
        async with made.link.context.own.get(JobDrafting).one_at_a_time:
            result = await made.drafted(form)
        assert made.model.requests == []
        assert (result["changed"], result["check_text"], result["strength"]) == (
            ["connector_tools"],
            None,
            None,
        )
        confirm, lines = asked(await save(result), "strong")
        assert lines == [
            ("Change the job notes:", "harness"),
            ("Connector tools it may use: none now, mail__search after.", "harness"),
        ]
        found = await save(result, present(confirm))
        assert isinstance(found, dict), found
        (notes,) = [each.job for each in await saved_in(made.connection)]
        assert (notes.check, notes.connector_tools) == ("claims", ("mail__search",))
        assert await made.listed() == ()

    scene(test)


def test_a_new_job_never_takes_the_id_of_another(tmp_path: Path) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        form = JobForm(
            name="Notes",
            brief="Other made-up notes.",
            every_minutes=60,
            reply_place="mac",
            mode="auto",
        )
        result = await made.drafted(form)
        assert result["job"]["id"] == "notes-2"

    scene(test)


@pytest.mark.parametrize(
    ("changes", "reason", "message"),
    [
        ({"name": "!!"}, "bad_job", NO_NAME),
        ({"id": "gone"}, "no_such", NO_SUCH_JOB),
        ({"skill": "trips"}, "bad_job", NO_SKILL.format("trips")),
    ],
)
def test_a_form_that_makes_no_job_to_draft_is_refused(
    tmp_path: Path, changes: dict[str, Any], reason: str, message: str
) -> None:
    made = drafting(tmp_path)
    form = dataclasses.replace(TIDY, **changes)

    async def test() -> None:
        assert refused(await made.start(form), reason).message.text == message
        assert made.model.requests == []

    scene(test)


def test_a_job_can_work_by_a_skill_in_use(tmp_path: Path) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        form = dataclasses.replace(TIDY, skill="weekly-report")
        result = await made.drafted(form)
        assert result["job"]["skill"] == "weekly-report"

    scene(test)


@pytest.mark.parametrize("sent", [None, "trips"])
def test_a_job_whose_skill_has_gone_can_still_be_changed(
    tmp_path: Path, sent: str | None
) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        await made.set(dataclasses.replace(NOTES, skill="trips"))
        found = await job_list(made.link.context, JobListParams())
        assert not isinstance(found, Failure), found
        (before,) = found.jobs
        form = JobForm(
            id=before.id,
            brief=before.brief.text,
            every_minutes=60,
            reply_place=before.reply_place,
            mode=before.mode,
            # Left out, or sent back as the app's form does.
            skill=sent,
        )
        result = await made.drafted(form)
        assert result["job"]["skill"] == "trips"

    scene(test)


def test_a_form_that_makes_no_job_says_why(tmp_path: Path) -> None:
    made = drafting(tmp_path)
    form = JobForm(
        name="Both",
        brief="b",
        times=("25:00",),
        reply_place="mac",
        mode="auto",
    )

    async def test() -> None:
        found = refused(await made.start(form), "bad_job")
        assert found.message.text.startswith("The job can't be so: times")

    scene(test)


def test_a_new_job_needs_your_zone_and_a_change_keeps_the_job_s_own(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path, zone=None)

    async def test() -> None:
        assert refused(await made.start(), "bad_job").message.text == NO_ZONE
        changed = dataclasses.replace(NOTES_WITH_A_NEW_CHECK, times=("08:00",))
        result = await made.drafted(changed, "r-2")
        assert result["job"]["zone"] == "UTC"

    scene(test)


def test_a_new_job_is_drafted_in_your_zone(tmp_path: Path) -> None:
    made = drafting(tmp_path, zone="Asia/Tokyo")

    async def test() -> None:
        result = await made.drafted()
        assert result["job"]["zone"] == "Asia/Tokyo"

    scene(test)


def test_a_day_at_its_cap_drafts_no_check(tmp_path: Path) -> None:
    made = drafting(tmp_path)
    made.reached[0] = CapsReached(micro_dollars=5_000_000, runs=None, half_spent=True)

    async def test() -> None:
        assert refused(await made.start(), "cap_reached").message.text == CAP_REACHED
        assert made.model.requests == []

    scene(test)


# A route that goes on to the model on this Mac when the paid one is not there.
PAID_THEN_LOCAL = (Route("default", "always", ("frontier", "local")),)


def test_a_day_with_its_dollars_spent_drafts_on_this_mac_for_free(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path, routes=PAID_THEN_LOCAL)
    made.reached[0] = CapsReached(micro_dollars=5_000_000, runs=None, half_spent=True)

    async def test() -> None:
        assert (await made.drafted())["planted"] is not None
        assert [note["micro_dollars"] for note in made.noted()] == [0]

    scene(test)


def test_with_all_work_kept_on_this_mac_no_brief_leaves_it_for_a_check(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path, routes=PAID_THEN_LOCAL)
    held = made.link.context.settings.held

    async def test() -> None:
        await made.drafted()
        held.put(dataclasses.replace(held.get(), keep_here=True))
        await made.drafted(request="r-2")
        paid, kept = [note["micro_dollars"] for note in made.noted()]
        assert paid > 0 and kept == 0

    scene(test)


def test_all_work_kept_on_this_mac_while_a_check_is_drafted_holds_its_next_call(
    tmp_path: Path,
) -> None:
    def reply(request: ModelRequest) -> ScriptedReply:
        held = made.link.context.settings.held
        held.put(dataclasses.replace(held.get(), keep_here=True))
        return draft_reply(drafted_arguments(cases=drafted_cases()[:3]))

    made = drafting(tmp_path, reply, routes=PAID_THEN_LOCAL)

    async def test() -> None:
        await made.drafted()
        paid, *kept = [note["micro_dollars"] for note in made.noted()]
        assert paid > 0 and kept == [0, 0]

    scene(test)


def test_a_day_with_its_runs_used_up_drafts_no_check(tmp_path: Path) -> None:
    made = drafting(tmp_path, routes=PAID_THEN_LOCAL)
    made.reached[0] = CapsReached(micro_dollars=None, runs=5, half_spent=False)

    async def test() -> None:
        assert refused(await made.start(), "cap_reached").message.text == CAP_REACHED
        assert made.model.requests == []

    scene(test)


def test_a_config_that_cannot_run_here_ends_the_draft_with_why(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)
    why = "The config in use cannot run here: made up."
    made.cannot_run.append(
        Failure(kind="invalid_input", effect="none", message=why, source="config")
    )

    async def test() -> None:
        row = await made.ended(await made.started())
        assert row.state == "failed", row
        assert row.failure is not None
        assert row.failure.message == why
        assert made.model.requests == []
        assert (await made.listed()) == ()
        # Whether a skill is in use cannot be told then either.
        with_skill = dataclasses.replace(TIDY, skill="weekly-report")
        refused(await made.start(with_skill, "r-3"), "local_model_down")
        # The next draft is made as soon as the config can run again.
        made.cannot_run.clear()
        assert (await made.drafted(request="r-2"))["draft"]

    scene(test)


def test_with_no_config_in_use_no_check_is_drafted(tmp_path: Path) -> None:
    made = drafting(tmp_path)
    made.cannot_run.append(
        Failure(kind="needs_user", effect="none", message="None.", source="config")
    )

    async def test() -> None:
        row = await made.ended(await made.started())
        assert row.failure is not None and row.failure.message == NO_CONFIG
        # With none in use there is no skill either.
        with_skill = dataclasses.replace(TIDY, skill="weekly-report")
        refused(await made.start(with_skill, "r-2"), "bad_job")

    scene(test)


DIARY = JobForm(
    name="Diary", brief="Read my made-up diary.", every_minutes=60,
    reply_place="mac", mode="auto", draft_check=True, model="local",
)  # fmt: skip


def test_the_check_of_a_job_that_runs_here_is_drafted_only_here(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)
    made.local_up.up = False

    async def test() -> None:
        row = await made.ended(await made.started(DIARY))
        assert row.failure is not None
        assert (row.failure.detail, row.failure.message) == (
            {"reason": "local_model_down"},
            NO_MODEL,
        )
        assert made.model.requests == []
        made.local_up.up = True
        result = await made.drafted(DIARY, "r-2")
        assert result["job"]["kept_here"] is True and result["sends_out"] is None
        assert len(made.model.requests) == 1

    scene(test)


def test_a_job_on_a_paid_model_takes_no_skill_kept_on_this_mac(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)
    file = skill_file_text("trips", "How to plan a trip.", "Pack light.\n")
    stores = made.link.context.own.get(VersionStores)
    skill_in_use(stores, "trips", with_kept_mark(file))

    async def test() -> None:
        await made.set(dataclasses.replace(NOTES, skill="trips", model="local"))
        form = JobForm(
            id="notes",
            brief="Read my made-up notes.",
            reply_place="phone",
            mode="auto",
            skill="trips",
            model="frontier",
        )
        found = refused(await made.start(form), "goes_out")
        assert found.message.text == JOBS_STAYS.format("trips")
        here = dataclasses.replace(form, model="local")
        await made.drafted(here, "r-2")

    scene(test)


def test_a_job_kept_here_gets_a_model_elsewhere_only_by_your_yes(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        await made.set(dataclasses.replace(NOTES, kept_here=True))
        form = JobForm(
            id="notes",
            brief="Read my made-up notes.",
            reply_place="phone",
            mode="auto",
            model="frontier",
        )
        found = refused(await made.start(form), "goes_out")
        assert found.message.text == GOES_OUT
        assert await made.listed() == ()
        yes = dataclasses.replace(form, send_out=True)
        result = await made.drafted(yes, "r-2")
        assert (result["job"]["kept_here"], result["sends_out"]) == (False, True)
        # The question you answer says it too.
        params = JobSaveParams(
            draft=result["draft"], draft_hash=result["draft_hash"], request_id="r-3"
        )
        first = await made.link.runner.run("job.save", params, "Made-up Mac app")
        confirm, lines = asked(first, "press")
        assert (SENDS_OUT, "harness") in lines
        params = dataclasses.replace(params, confirm=confirm)
        assert isinstance(
            await made.link.runner.run("job.save", params, "Made-up Mac app"), dict
        )
        (saved,) = [each.job for each in await saved_in(made.connection)]
        assert not saved.kept_here and saved.sent_out_at is not None

    scene(test)


def test_a_job_kept_here_stays_so_when_your_main_model_is_elsewhere(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        await made.set(dataclasses.replace(NOTES, kept_here=True))
        form = JobForm(
            id="notes",
            brief="Read my made-up notes.",
            times=("09:00",),
            reply_place="phone",
            mode="auto",
        )
        # It has no model of its own, so it goes on here and nothing is asked.
        result = await made.drafted(form)
        assert (result["job"]["kept_here"], result["sends_out"]) == (True, None)

    scene(test)


def test_a_job_whose_every_check_is_refused_is_drafted_with_none(
    tmp_path: Path,
) -> None:
    arguments = drafted_arguments(cases=drafted_cases()[:3])
    made = drafting(tmp_path, lambda request: draft_reply(arguments))

    async def test() -> None:
        result = await made.drafted()
        assert (result["check_text"], result["strength"]) == (None, None)
        assert (result["planted"], result["job"]["check"]) == ([], CLAIMS)
        assert len(await made.listed()) == 1
        # It was asked again with why, and each call was paid for all the same.
        assert len(made.model.requests) == MOST_DRAFTS
        assert len(made.noted()) == MOST_DRAFTS

    scene(test)


NOTES_WITH_A_NEW_CHECK = JobForm(
    id="notes",
    brief="Read my made-up notes.",
    reply_place="phone",
    mode="auto",
    draft_check=True,
)


def test_a_new_check_is_drafted_for_a_job_whose_words_stay(tmp_path: Path) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        result = await made.drafted(NOTES_WITH_A_NEW_CHECK)
        assert result["changed"] == ["check"]
        assert result["check_text"] is not None
        assert len(made.model.requests) == 1

    scene(test)


def test_a_job_with_no_check_is_left_as_it_is_when_none_could_be_drafted(
    tmp_path: Path,
) -> None:
    arguments = drafted_arguments(cases=drafted_cases()[:3])
    made = drafting(tmp_path, lambda request: draft_reply(arguments))

    async def test() -> None:
        row = await made.ended(await made.started(NOTES_WITH_A_NEW_CHECK))
        assert row.failure is not None
        assert row.failure.message == NO_FAIR_CHECK
        assert await made.listed() == ()

    scene(test)


def test_a_check_refused_once_is_drafted_again_with_why(tmp_path: Path) -> None:
    too_few = drafted_arguments(cases=drafted_cases()[:3])

    def reply(request: ModelRequest) -> ScriptedReply:
        # The first draft has too few cases; the second, told so, is whole.
        return draft_reply(too_few if len(request.messages) == 1 else None)

    made = drafting(tmp_path, reply)

    async def test() -> None:
        await made.drafted()
        assert len(await made.listed()) == 1
        first, second = made.model.requests
        # The second request holds the first, the refused reply, and the
        # refusal as the answer to its call.
        assert second.messages[0] == first.messages[0]
        (told,) = second.messages[2].parts
        assert isinstance(told, ToolResultPart)
        assert (told.call_id, told.is_error) == ("call-1", True)
        assert told.text.startswith("Refused: The drafted check does not fit")
        assert len(made.noted()) == 2

    scene(test)


def test_a_drafted_case_no_run_could_be_is_sent_back_with_why(tmp_path: Path) -> None:
    # `note` only reads, so a check that looks for it among the changes would
    # pass this case and fail every real run.
    cases = drafted_cases()
    cases[-1]["changes"] = [
        {"tool": "note", "arguments": {}, "happened": True, "is_error": False}
    ]

    def reply(request: ModelRequest) -> ScriptedReply:
        first = len(request.messages) == 1
        return draft_reply(drafted_arguments(cases=cases) if first else None)

    made = drafting(tmp_path, reply)

    async def test() -> None:
        await made.drafted()
        first, second = made.model.requests
        (asked,) = first.messages[0].parts
        assert isinstance(asked, TextPart)
        shown = json.loads(asked.text)
        assert shown["reading_tools"] == ["note", "tick"]
        assert shown["changing_tools"] == {}
        (told,) = second.messages[2].parts
        assert isinstance(told, ToolResultPart)
        assert "right-long has note in changes, but it only reads" in told.text

    scene(test)


def test_with_the_tools_not_known_no_check_is_drafted(tmp_path: Path) -> None:
    made = drafting(tmp_path)
    made.tools_of[0] = Failure(
        kind="invalid_input", effect="none", message="Made up.", source="test"
    )

    async def test() -> None:
        row = await made.ended(await made.started())
        assert row.state == "failed" and row.failure is not None
        assert row.failure.message == "Made up."
        assert row.failure.detail == {"reason": "local_model_down"}
        assert made.model.requests == []

    scene(test)


# Passes a total of 7, so it lets one wrong case through and fails every
# right one.
SEVEN = TOTAL.replace(b'== "6"', b'== "7"')
GOT_WRONG = (
    "Refused: Tried on its planted cases, the check got these wrong:\n"
    "- off-by-one is wrong, but the check passed it: total.txt holds 6\n"
    "- right-again is right, but the check failed it: total.txt holds '6', not 6\n"
    "- right-late is right, but the check failed it: total.txt holds '6', not 6\n"
    "- right-long is right, but the check failed it: total.txt holds '6', not 6\n"
    "- right-total is right, but the check failed it: total.txt holds '6', not 6\n"
)


def _got_wrong(planted: list[dict[str, Any]]) -> list[str]:
    return [case["name"] for case in planted if not case["caught"]]


def test_a_check_that_gets_a_planted_case_wrong_is_drafted_again_with_which(
    tmp_path: Path,
) -> None:
    def reply(request: ModelRequest) -> ScriptedReply:
        seven = drafted_arguments(SEVEN)
        return draft_reply(seven if len(request.messages) == 1 else None)

    made = drafting(tmp_path, reply)

    async def test() -> None:
        result = await made.drafted()
        assert _got_wrong(result["planted"]) == []
        _, second = made.model.requests
        (told,) = second.messages[2].parts
        assert isinstance(told, ToolResultPart)
        assert told.text.startswith(GOT_WRONG)
        assert len(made.noted()) == 2
        # The draft keeps the second check only.
        checks = draft_checks(made.store, result["draft"])
        assert sorted(path.name for path in checks.glob("*.sh")) == [f"{CHECK}.sh"]

    scene(test)


# Passes 6, and the wrong total 7 too.
SIX_OR_SEVEN = TOTAL.replace(b'== "6"', b'in ("6", "7")')


def test_a_check_that_still_misses_a_wrong_case_is_shown_with_which(
    tmp_path: Path,
) -> None:
    # Every draft is the same check, so each takes the first's name.
    made = drafting(
        tmp_path, lambda request: draft_reply(drafted_arguments(SIX_OR_SEVEN))
    )
    name = drafted_check_name("tidy-desk", SIX_OR_SEVEN.decode())

    async def test() -> None:
        result = await made.drafted()
        assert _got_wrong(result["planted"]) == ["off-by-one"]
        assert result["job"]["check"] == name
        assert len(made.model.requests) == MOST_DRAFTS
        checks = draft_checks(made.store, result["draft"])
        assert (checks / f"{name}.sh").read_bytes() == SIX_OR_SEVEN
        assert measured_path(checks, name).is_file()

    scene(test)


def test_a_check_that_still_fails_good_work_is_left_out_of_the_draft(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path, lambda request: draft_reply(drafted_arguments(SEVEN)))

    async def test() -> None:
        result = await made.drafted()
        assert len(made.model.requests) == MOST_DRAFTS
        assert (result["check_text"], result["planted"]) == (None, [])
        assert result["job"]["check"] == CLAIMS
        assert list(draft_checks(made.store, result["draft"]).iterdir()) == []

    scene(test)


def test_the_step_says_why_the_model_is_asked_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The first has too few cases, the second gets some wrong, the third is good.
    drafts = iter(
        [
            drafted_arguments(cases=drafted_cases()[:3]),
            drafted_arguments(SEVEN),
            drafted_arguments(),
        ]
    )
    made = drafting(tmp_path, lambda request: draft_reply(next(drafts)))
    lines: list[str | None] = []
    store = made.link.context.operations.store
    save = store.progress

    async def noted(
        operation_id: str, done: int | None, of: int | None, line: str | None
    ) -> None | Failure:
        lines.append(line)
        return await save(operation_id, done, of, line)

    monkeypatch.setattr(store, "progress", noted)

    async def test() -> None:
        await made.drafted()
        asking = [ASKING, ASKING_AGAIN, ASKING_AGAIN_GOT_WRONG]
        assert [line for line in lines if line in asking] == asking

    scene(test)


def test_a_check_got_wrong_stays_when_the_later_drafts_are_refused(
    tmp_path: Path,
) -> None:
    too_few = drafted_arguments(cases=drafted_cases()[:3])

    def reply(request: ModelRequest) -> ScriptedReply:
        first = drafted_arguments(SIX_OR_SEVEN)
        return draft_reply(first if len(request.messages) == 1 else too_few)

    made = drafting(tmp_path, reply)
    name = drafted_check_name("tidy-desk", SIX_OR_SEVEN.decode())

    async def test() -> None:
        result = await made.drafted()
        assert _got_wrong(result["planted"]) == ["off-by-one"]
        assert len(made.model.requests) == MOST_DRAFTS
        checks = draft_checks(made.store, result["draft"])
        assert (checks / f"{name}.sh").read_bytes() == SIX_OR_SEVEN

    scene(test)


def test_a_drafted_check_whose_cases_cannot_be_judged_keeps_nothing(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)
    # A file where each case's copy goes, so no case can be copied there.
    (tmp_path / "check-scratch").write_text("not a folder")

    async def test() -> None:
        row = await made.ended(await made.started())
        assert row.state == "failed" and row.failure is not None
        assert row.failure.detail == {"reason": "bad_request"}
        assert row.failure.message.startswith(NOT_TRIED)
        assert await made.listed() == ()

    scene(test)


def test_a_draft_cancelled_while_it_waits_asks_no_model_and_keeps_nothing(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        async with made.link.context.own.get(JobDrafting).one_at_a_time:
            operation_id = await made.started()
            await made.cancelled(operation_id)
        row = await made.ended(operation_id)
        assert row.state == "cancelled", row
        assert made.model.requests == []
        assert await made.listed() == ()
        assert not (made.store / DRAFTS_FOLDER).exists() or not any(
            (made.store / DRAFTS_FOLDER).iterdir()
        )

    scene(test)


def test_a_cancel_ends_the_model_s_answer_part_way(tmp_path: Path) -> None:
    # The model would write for an hour, far longer than `ended` waits.
    made = drafting(tmp_path, seconds=3600.0)

    async def test() -> None:
        operation_id = await made.started()
        while not made.model.requests:
            await asyncio.sleep(0.01)
        await made.cancelled(operation_id)
        row = await made.ended(operation_id)
        assert row.state == "cancelled", row
        assert (len(made.model.requests), made.model.closed) == (1, 1)
        # A paid model may charge for what it wrote, so the call is counted.
        assert [note["micro_dollars"] for note in made.noted()] == [None]
        assert await made.listed() == ()

    scene(test)


def test_a_second_draft_waits_for_the_first_and_says_so(tmp_path: Path) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        async with made.link.context.own.get(JobDrafting).one_at_a_time:
            operation_id = await made.started()
            lines: list[str | None] = []
            for _ in range(100):
                row = await made.link.context.operations.store.get(operation_id)
                assert isinstance(row, OperationRow), row
                lines.append(row.line)
                if row.line is not None:
                    break
                await asyncio.sleep(0.01)
            assert lines[-1] == WAITING
            await asyncio.sleep(0.05)
            assert made.model.requests == []
        row = await made.ended(operation_id)
        assert row.state == "done"
        assert len(made.model.requests) == 1

    scene(test)


def test_a_half_made_draft_a_kill_left_is_tidied_and_never_shown(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)
    half = making_folder(made.store, "killed")
    half.mkdir(parents=True)
    (half / "draft.json").write_text("{}")

    async def test() -> None:
        assert await made.listed() == ()
        await made.drafted()
        assert not half.exists()
        assert [one.name for one in (made.store / DRAFTS_FOLDER).iterdir()] == [
            "draft-0001"
        ]

    scene(test)


def test_a_coding_job_s_draft_has_no_check_and_asks_no_model(tmp_path: Path) -> None:
    made = drafting(tmp_path, repos=CODING_REPOS)
    form = JobForm(
        name="Fix tests", brief="Fix the made-up tests.", every_minutes=60,
        reply_place="mac", mode="auto",
        repo="made-up/repo", draft_check=True,
    )  # fmt: skip

    async def test() -> None:
        made.reached[0] = CapsReached(micro_dollars=1, runs=None, half_spent=True)
        result = await made.drafted(form)
        assert (result["check_text"], result["strength"]) == (None, None)
        assert made.model.requests == []

    scene(test)


def test_a_failed_drafter_call_says_the_model_did_not_answer(tmp_path: Path) -> None:
    failure = Failure(kind="unavailable", effect="none", message="busy", source="m")
    made = drafting(tmp_path, lambda request: ScriptedBreak((), failure))

    async def test() -> None:
        row = await made.ended(await made.started())
        assert row.failure is not None
        assert (row.failure.detail, row.failure.message) == (
            {"reason": "local_model_down"},
            NOT_ANSWERED.format("frontier"),
        )
        assert await made.listed() == ()

    scene(test)


def test_a_draft_a_kill_left_after_its_save_is_tidied_by_the_next(
    tmp_path: Path,
) -> None:
    made = drafting(tmp_path)

    async def test() -> None:
        first = await made.drafted()
        # The job was saved, and the service was killed before it took the draft away.
        assert len(await made.listed()) == 1
        drafted = read_draft(made.store, first["draft"])
        assert drafted is not None
        await made.set(NOTES, drafted.job)
        assert await made.listed() == ()
        assert (made.store / DRAFTS_FOLDER / first["draft"]).is_dir()
        second = await made.drafted(dataclasses.replace(TIDY, name="Other"), "r-2")
        assert [one.name for one in (made.store / DRAFTS_FOLDER).iterdir()] == [
            second["draft"]
        ]

    scene(test)
