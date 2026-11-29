"""The `propose_job` tool: what it writes to jobs.toml, and each refusal."""

import asyncio
import dataclasses
from collections.abc import Mapping
from pathlib import Path

from lamplighter.adapters import JobProposals, ScriptedReply
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.adapters.job_proposal import (
    NO_ZONE,
    NOT_WRITABLE,
    OLD_FILE_PROBLEM,
    PROPOSE_JOB,
    added_as_written,
)
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import TurnEnd, Waiting, run_turn
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    Event,
    Failure,
    JobLimits,
    JobsFile,
    JsonObject,
    JsonValue,
    Plan,
    ToolCallPart,
    ToolResult,
    read_jobs_file,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, of_type, results
from tests.run_history import SESSION, SPEC, inbound
from tests.stub_tools import StubTools
from tests.test_job_runs import row_of as job_row
from tests.waiting_clock import JumpingClock

LIMITS = JobLimits(max_steps=30, max_seconds=600, max_micro_dollars=1_000_000)
ZONE = "Pacific/Auckland"
OLD = (
    "# Made-up jobs.\n"
    f'v = 1\nzone = "{ZONE}"\n\n'
    '[[jobs]]\nid = "morning-notes"\ntimes = ["07:30"]\nbrief = "Read my notes."\n'
)
SAVED = (
    "Saved job {}. The service runs it from its next tick, and lamplighter jobs"
    " list shows its next time."
)


def proposed(**fields: JsonValue) -> JsonObject:
    made_up: JsonObject = {
        "id": "evening-walk",
        "times": ["18:00"],
        "brief": "Remind me to walk.",
        "private": False,
        "outside": False,
    }
    return {**made_up, **fields}


def tool(
    store: Path, zone: str | None = ZONE, ledger: InMemoryJobLedger | None = None
) -> JobProposals:
    return JobProposals(store, zone, LIMITS, ledger or InMemoryJobLedger())


def propose(made: JobProposals, arguments: JsonObject) -> ToolResult | Failure:
    async def both() -> ToolResult | Failure:
        plan = await made.plan(PROPOSE_JOB, arguments)
        assert isinstance(plan, Plan)
        return await made.apply(PROPOSE_JOB, arguments, plan)

    return asyncio.run(both())


def jobs_in(store: Path) -> JobsFile:
    found = read_jobs_file((store / "jobs.toml").read_bytes(), LIMITS)
    assert not isinstance(found, Failure), found
    return found


def saved(job_id: str) -> ToolResult:
    return ToolResult(SAVED.format(job_id), is_error=False, effect="done")


def refused(found: ToolResult | Failure) -> str:
    assert isinstance(found, ToolResult) and found.is_error, found
    assert found.effect == "none"
    return found.text


def test_the_entry_is_a_standing_change_that_cannot_be_undone(tmp_path: Path) -> None:
    (entry,) = tool(tmp_path).list_tools()
    assert entry.spec.name == PROPOSE_JOB
    assert entry.action_class == "irreversible"
    assert entry.standing
    assert not (entry.taints or entry.outward or entry.outside)
    assert tool(tmp_path).target(PROPOSE_JOB, proposed()) == "job:evening-walk"
    found = asyncio.run(tool(tmp_path).call(PROPOSE_JOB, proposed()))
    assert refused(found) == "propose_job is not a read."


def test_a_first_job_starts_the_file_in_the_zone_known(tmp_path: Path) -> None:
    found = propose(tool(tmp_path), proposed(days=["sat", "sun"], max_dollars=0.25))
    assert found == saved("evening-walk")
    read = jobs_in(tmp_path)
    assert read.zone == ZONE
    (job,) = read.jobs
    assert (job.id, job.times, job.days) == ("evening-walk", ("18:00",), ("sat", "sun"))
    assert job.brief == "Remind me to walk."
    assert job.max_micro_dollars == 250_000


def test_a_job_is_added_after_the_old_text_which_is_kept_as_it_was(
    tmp_path: Path,
) -> None:
    (tmp_path / "jobs.toml").write_text(OLD.rstrip("\n"))
    assert propose(tool(tmp_path), proposed()) == saved("evening-walk")
    text = (tmp_path / "jobs.toml").read_text()
    assert text.startswith(OLD)
    assert [job.id for job in jobs_in(tmp_path).jobs] == [
        "morning-notes",
        "evening-walk",
    ]


def test_a_brief_that_closes_its_own_string_stays_one_job(tmp_path: Path) -> None:
    brief = 'Hi" \\ \n[[jobs]]\nid = "planted"\nonce = "2030-01-01 00:00"\n\t\x7f'
    assert propose(tool(tmp_path), proposed(brief=brief)) == saved("evening-walk")
    (job,) = jobs_in(tmp_path).jobs
    assert job.brief == brief


def test_with_no_zone_known_a_first_job_is_refused(tmp_path: Path) -> None:
    assert refused(propose(tool(tmp_path, zone=None), proposed())) == NO_ZONE
    assert not (tmp_path / "jobs.toml").exists()
    # A file that has its zone needs none known.
    (tmp_path / "jobs.toml").write_text(OLD)
    assert propose(tool(tmp_path, zone=None), proposed()) == saved("evening-walk")


def test_an_id_used_before_is_refused(tmp_path: Path) -> None:
    (tmp_path / "jobs.toml").write_text(OLD)
    again = proposed(id="morning-notes")
    used = "The id {} was used before. Pick a new one."
    assert refused(propose(tool(tmp_path), again)) == used.format("morning-notes")
    assert (tmp_path / "jobs.toml").read_text() == OLD
    # A job taken out of the file keeps its rows, so its id is used too.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    ledger = InMemoryJobLedger()
    assert asyncio.run(ledger.record_tick((job_row(),), {}, ())) is None
    found = propose(tool(elsewhere, ledger=ledger), again)
    assert refused(found) == used.format("morning-notes")
    assert not (elsewhere / "jobs.toml").exists()


def test_a_job_the_reader_refuses_is_not_written(tmp_path: Path) -> None:
    (tmp_path / "jobs.toml").write_text(OLD)
    for fields, problem in (
        ({"times": ["7:30"]}, 'jobs.toml: job "evening-walk": times must be'),
        ({"id": "Evening"}, "jobs.toml: job 2: id must be"),
        ({"max_steps": 31}, 'jobs.toml: job "evening-walk": max_steps must be'),
    ):
        assert refused(propose(tool(tmp_path), proposed(**fields))).startswith(problem)
    assert (tmp_path / "jobs.toml").read_text() == OLD


def test_a_value_no_job_holds_is_refused(tmp_path: Path) -> None:
    for fields in ({"times": [7]}, {"days": [None]}, {"max_dollars": float("inf")}):
        assert refused(propose(tool(tmp_path), proposed(**fields))) == NOT_WRITABLE
    assert not (tmp_path / "jobs.toml").exists()


def test_a_file_that_does_not_read_is_left_alone_and_its_jobs_unnamed(
    tmp_path: Path,
) -> None:
    # Its problem would name the private job, and the result goes to the model.
    private = (
        '[[jobs]]\nid = "diary"\ntimes = ["21:00"]\nbrief = "Read my diary."\n'
        'private = true\nchannel = "terminal"\nmax_steps = 0\n'
    )
    for broken in (
        (OLD + private).encode(),
        OLD.replace("\n", "\r").encode(),
        OLD.encode() + b"# \xff\n",
    ):
        (tmp_path / "jobs.toml").write_bytes(broken)
        found = refused(propose(tool(tmp_path), proposed()))
        assert found == OLD_FILE_PROBLEM
        assert (tmp_path / "jobs.toml").read_bytes() == broken


def test_the_old_file_is_kept_byte_for_byte(tmp_path: Path) -> None:
    windows = OLD.replace("\n", "\r\n").encode()
    (tmp_path / "jobs.toml").write_bytes(windows)
    assert propose(tool(tmp_path), proposed()) == saved("evening-walk")
    assert (tmp_path / "jobs.toml").read_bytes().startswith(windows)


def test_a_new_text_is_taken_only_as_the_old_with_the_one_job_added() -> None:
    job: JsonObject = {"id": "evening-walk", "once": "2030-01-01 09:00", "brief": "Hi."}
    table = '[[jobs]]\nid = "evening-walk"\nonce = "2030-01-01 09:00"\nbrief = "Hi."\n'
    assert added_as_written(OLD, OLD + table, job)
    # A brief that closed its own string and planted a second job.
    planted = table + '[[jobs]]\nid = "planted"\nonce = "2030-01-01 09:00"\n'
    assert not added_as_written(OLD, OLD + planted + 'brief = "x"\n', job)
    # Or a key of its own.
    assert not added_as_written(OLD, OLD + table + "enabled = false\n", job)
    # Or a change to the top level.
    moved = OLD.replace("Pacific/Auckland", "UTC")
    assert not added_as_written(OLD, moved + table, job)
    # Or to a job already there.
    assert not added_as_written(OLD, OLD.replace("07:30", "08:30") + table, job)


def test_a_save_of_yours_while_the_ledger_is_read_is_kept(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs.toml"
    jobs.write_text(OLD)
    yours = OLD + '\n[[jobs]]\nid = "yours"\nonce = "2030-01-01 09:00"\nbrief = "Hi."\n'

    class SavedMeanwhile(InMemoryJobLedger):
        async def newest_due(self) -> Mapping[str, str] | Failure:
            # You save the file by hand while the tool waits on the ledger.
            jobs.write_text(yours)
            return await super().newest_due()

    assert propose(tool(tmp_path, ledger=SavedMeanwhile()), proposed()) == saved(
        "evening-walk"
    )
    assert jobs.read_text().startswith(yours)


def test_the_probe_cannot_be_answered_while_its_apply_is_in_flight(
    tmp_path: Path,
) -> None:
    held = asyncio.Event()

    class HeldLedger(InMemoryJobLedger):
        async def newest_due(self) -> Mapping[str, str] | Failure:
            await held.wait()
            return await super().newest_due()

    made = tool(tmp_path, ledger=HeldLedger())

    async def both() -> tuple[bool | None, bool | None]:
        plan = await made.plan(PROPOSE_JOB, proposed())
        assert isinstance(plan, Plan) and plan.probe is not None
        applying = asyncio.ensure_future(made.apply(PROPOSE_JOB, proposed(), plan))
        await asyncio.sleep(0)
        during = await made.check(plan.probe)
        held.set()
        assert await applying == saved("evening-walk")
        return during, await made.check(plan.probe)

    assert asyncio.run(both()) == (None, True)


def test_a_ledger_that_cannot_be_read_writes_nothing(tmp_path: Path) -> None:
    ledger = InMemoryJobLedger()
    failure = Failure("unavailable", "none", "The store is locked.", "made-up")
    ledger.fail_next = failure
    assert propose(tool(tmp_path, ledger=ledger), proposed()) == failure
    assert not (tmp_path / "jobs.toml").exists()


def test_the_probe_finds_the_job_once_it_is_in_the_file(tmp_path: Path) -> None:
    made = tool(tmp_path)
    plan = asyncio.run(made.plan(PROPOSE_JOB, proposed()))
    assert isinstance(plan, Plan) and plan.target == "job:evening-walk"
    assert plan.undo is None
    probe = plan.probe
    assert probe is not None
    assert asyncio.run(made.check(probe)) is False
    propose(made, proposed())
    assert asyncio.run(made.check(probe)) is True
    # Another tool's probe, or one for another file, is not this one's.
    other = tool(tmp_path / "elsewhere")
    assert asyncio.run(other.check(probe)) is None
    file_probe = {"kind": "file_text", "path": str(tmp_path / "jobs.toml")}
    assert asyncio.run(made.check(file_probe)) is None
    # A file that does not read cannot say.
    (tmp_path / "jobs.toml").write_text("v = ")
    assert asyncio.run(made.check(probe)) is None


def job_call(arguments: JsonObject) -> ScriptedReply:
    return asks(ToolCallPart(id="j1", name=PROPOSE_JOB, arguments=arguments))


def run_with_job_tool(
    store: Path, spec: RunSpec, arguments: JsonObject
) -> tuple[TurnEnd | Waiting | Failure | None, tuple[Event, ...]]:
    clock = JumpingClock()
    tools = JoinedTools(StubTools(clock), tool(store))
    played = in_order(job_call(arguments), DONE, DONE)
    loop = in_memory(ModelByRequest(played), clock, tools)

    async def body() -> tuple[TurnEnd | Waiting | Failure | None, tuple[Event, ...]]:
        accepted = await loop.inbox.accept(inbound("m1", "Remind me at six."))
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(SESSION, spec, loop.deps)
        return ended, await loop.events(SESSION)

    return asyncio.run(body())


def test_a_job_in_a_run_asks_whatever_the_table_and_needs_the_code(
    tmp_path: Path,
) -> None:
    # The kits' table allows every class, a job's too.
    ended, events = run_with_job_tool(tmp_path, SPEC, proposed())
    assert isinstance(ended, Waiting)
    (asked,) = of_type(events, "approval_asked")
    assert asked.payload["rule_id"] == "standing_change"
    assert asked.payload["code_reason"] == "standing_change"
    assert not (tmp_path / "jobs.toml").exists()


def test_a_job_with_marks_not_the_session_s_is_denied_in_a_run(
    tmp_path: Path,
) -> None:
    ended, events = run_with_job_tool(tmp_path, SPEC, proposed(private=True))
    assert isinstance(ended, TurnEnd)
    denied = results(events)[-1]
    assert (denied["harness"], denied["rule_id"]) == ("denied", "standing_flags")
    assert of_type(events, "approval_asked") == []
    assert not (tmp_path / "jobs.toml").exists()


def test_a_trial_answers_no_to_a_job_and_writes_nothing(tmp_path: Path) -> None:
    trial = dataclasses.replace(SPEC, kind="trial")
    ended, events = run_with_job_tool(tmp_path, trial, proposed())
    assert isinstance(ended, TurnEnd)
    (answered,) = of_type(events, "approval_answered")
    assert answered.payload["answered_by"] == "bench"
    assert answered.payload["answer"] == "no"
    assert not (tmp_path / "jobs.toml").exists()
