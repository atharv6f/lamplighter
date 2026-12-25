"""The `propose_job` tool: what it writes to jobs.toml, and each refusal."""

import asyncio
import dataclasses
import fcntl
import json
import os
import threading
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path

from lamplighter.adapters import JobProposals, ScriptedReply
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.adapters.job_proposal import (
    ADDED_SINCE,
    DAYS_UNSAID,
    NO_PHONE,
    NO_SUCH_ACCOUNT,
    NO_ZONE,
    NOT_WRITABLE,
    OLD_FILE_PROBLEM,
    PRIVATE_STAYS,
    PROPOSE_JOB,
    SAME_NAME,
    added_as_written,
)
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import Turned, TurnEnd, Waiting, run_turn
from lamplighter.core.question import value_text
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
    job_from_json,
    read_jobs_file,
)
from tests.any_skill import any_skill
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
# The tools of two made-up connected accounts.
ACCOUNTS = {
    "mail": ("mail__find", "mail__draft"),
    "notes": ("notes__find",),
}
SAVED = (
    "Saved job {}. Its replies go to {}. The service runs it from its next tick,"
    " and lamplighter jobs list shows its next time."
)


def proposed(**fields: JsonValue) -> JsonObject:
    # As the tool is given them: the marks are the harness's.
    made_up: JsonObject = {
        "id": "evening-walk",
        "times": ["18:00"],
        "days": ["sun"],
        "brief": "Remind me to walk.",
        "private": False,
        "outside": False,
    }
    return {**made_up, **fields}


def tool(
    store: Path,
    zone: str | None = ZONE,
    ledger: InMemoryJobLedger | None = None,
    phone_paired: bool = True,
    accounts: Mapping[str, Sequence[str]] = ACCOUNTS,
    skills: Callable[[str], Awaitable[str | Failure | None]] = any_skill,
) -> JobProposals:
    kept = ledger or InMemoryJobLedger()
    return JobProposals(
        store,
        lambda: zone,
        lambda: phone_paired,
        lambda: accounts,
        skills,
        LIMITS,
        kept,
    )


def propose(made: JobProposals, arguments: JsonObject) -> ToolResult | Failure:
    async def both() -> ToolResult | Failure:
        plan = await made.plan(PROPOSE_JOB, arguments)
        if not isinstance(plan, Plan):
            # A plan that gives a result changes nothing, as the loop has it.
            return plan
        return await made.apply(PROPOSE_JOB, arguments, plan)

    return asyncio.run(both())


def jobs_in(store: Path) -> JobsFile:
    found = read_jobs_file((store / "jobs.toml").read_bytes(), LIMITS)
    assert not isinstance(found, Failure), found
    return found


def saved(job_id: str, where: str = "their phone") -> ToolResult:
    return ToolResult(SAVED.format(job_id, where), is_error=False, effect="done")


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


def test_a_first_job_takes_the_zone_known_when_it_is_written(
    tmp_path: Path,
) -> None:
    # The tool is built before you set a zone, and reads it at the write.
    zones: list[str | None] = [None]
    made = JobProposals(
        tmp_path,
        lambda: zones[0],
        lambda: True,
        dict,
        any_skill,
        LIMITS,
        InMemoryJobLedger(),
    )
    zones[0] = ZONE
    assert propose(made, proposed()) == saved("evening-walk")
    assert jobs_in(tmp_path).zone == ZONE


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


def test_a_job_with_times_says_its_days_or_is_sent_back(tmp_path: Path) -> None:
    # The file reads no days as every day, which the question would not say.
    unsaid = {k: v for k, v in proposed().items() if k != "days"}
    assert refused(propose(tool(tmp_path), unsaid)) == DAYS_UNSAID
    assert not (tmp_path / "jobs.toml").exists()
    hourly = {**{k: v for k, v in unsaid.items() if k != "times"}, "every_minutes": 60}
    assert propose(tool(tmp_path), hourly) == saved("evening-walk")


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
        reads = 0

        async def newest_due(self) -> Mapping[str, str] | Failure:
            # The plan reads it first. You save the file by hand while the
            # apply waits on it.
            self.reads += 1
            if self.reads == 2:
                jobs.write_text(yours)
            return await super().newest_due()

    assert propose(tool(tmp_path, ledger=SavedMeanwhile()), proposed()) == saved(
        "evening-walk"
    )
    assert jobs.read_text().startswith(yours)


def test_a_job_replies_on_this_mac_when_the_phone_cannot_get_its_replies(
    tmp_path: Path,
) -> None:
    given: JsonObject = {"channel": "telegram"}
    for place, phone_paired, fields, channel in (
        ("paired", True, {}, "telegram"),
        ("alone", False, {}, "terminal"),
        ("private", True, {"private": True}, "terminal"),
        ("asked", True, given, "telegram"),
    ):
        store = tmp_path / place
        store.mkdir()
        made = tool(store, phone_paired=phone_paired)
        plan = asyncio.run(made.plan(PROPOSE_JOB, proposed(**fields)))
        # The question shows the place that the file then holds.
        assert isinstance(plan, Plan) and plan.whole is not None
        shown, _ = job_from_json(str(plan.whole["job"]))
        where = "their phone" if channel == "telegram" else "this Mac"
        assert propose(made, proposed(**fields)) == saved("evening-walk", where)
        (job,) = jobs_in(store).jobs
        assert (shown.channel, job.channel) == (channel, channel), place


def test_a_job_that_names_a_skill_is_saved_with_it(tmp_path: Path) -> None:
    made = tool(tmp_path)
    named = proposed(skill="weekly-report")
    plan = asyncio.run(made.plan(PROPOSE_JOB, named))
    assert isinstance(plan, Plan) and plan.whole is not None
    assert json.loads(str(plan.whole["job"]))["skill"] == "weekly-report"
    assert propose(made, named) == saved("evening-walk")
    # A model that means none may give an empty text.
    assert propose(made, proposed(id="walk-2", skill="")) == saved("walk-2")
    assert [job.skill for job in jobs_in(tmp_path).jobs] == ["weekly-report", None]


def test_a_job_with_a_skill_no_job_can_work_by_is_not_asked_about(
    tmp_path: Path,
) -> None:
    down = Failure(kind="unavailable", effect="none", message="x", source="test")
    problems: dict[str, str | Failure] = {"gone": "No such skill.", "unread": down}

    async def skills(name: str) -> str | Failure | None:
        return problems.get(name)

    made = tool(tmp_path, skills=skills)
    assert refused(propose(made, proposed(skill="gone"))) == "No such skill."
    assert propose(made, proposed(skill="unread")) == down
    assert not (tmp_path / "jobs.toml").exists()


def test_a_job_keeps_the_chat_that_set_it_up(tmp_path: Path) -> None:
    made = tool(tmp_path)
    arguments = proposed(from_chat="chat-1")
    plan = asyncio.run(made.plan(PROPOSE_JOB, arguments))
    assert isinstance(plan, Plan) and plan.whole is not None
    assert json.loads(str(plan.whole["job"]))["from_chat"] == "chat-1"
    assert propose(made, arguments) == saved("evening-walk")
    (job,) = jobs_in(tmp_path).jobs
    assert job.from_chat == "chat-1"


def test_a_job_that_names_an_account_is_saved_with_each_of_its_tools(
    tmp_path: Path,
) -> None:
    assert propose(tool(tmp_path), proposed(accounts=["mail"])) == saved("evening-walk")
    (job,) = jobs_in(tmp_path).jobs
    assert job.connector_tools == ("mail__draft", "mail__find")


def test_a_job_that_names_no_account_is_saved_with_no_account_s_tool(
    tmp_path: Path,
) -> None:
    for number, given in enumerate((proposed(), proposed(accounts=[]))):
        made = {**given, "id": f"walk-{number}"}
        assert propose(tool(tmp_path), made) == saved(f"walk-{number}")
    assert [job.connector_tools for job in jobs_in(tmp_path).jobs] == [(), ()]


def test_the_question_shows_the_tools_of_the_accounts_a_job_names(
    tmp_path: Path,
) -> None:
    asked = tool(tmp_path).plan(PROPOSE_JOB, proposed(accounts=["notes"]))
    plan = asyncio.run(asked)
    assert isinstance(plan, Plan) and plan.whole is not None
    job, _ = job_from_json(str(plan.whole["job"]))
    assert job.connector_tools == ("notes__find",)


def test_an_account_that_is_not_connected_is_refused_with_those_that_are(
    tmp_path: Path,
) -> None:
    found = propose(tool(tmp_path), proposed(accounts=["mail", "chat"]))
    assert refused(found) == NO_SUCH_ACCOUNT.format(name="chat", others="mail, notes")
    none = propose(tool(tmp_path, accounts={}), proposed(accounts=[["mail"]]))
    assert refused(none) == NO_SUCH_ACCOUNT.format(name="['mail']", others="none")
    assert not (tmp_path / "jobs.toml").exists()


def test_an_account_disconnected_while_the_question_was_open_is_refused(
    tmp_path: Path,
) -> None:
    connected = dict(ACCOUNTS)
    made = tool(tmp_path, accounts=connected)
    arguments = proposed(accounts=["mail"])

    async def scene() -> ToolResult | Failure:
        plan = await made.plan(PROPOSE_JOB, arguments)
        assert isinstance(plan, Plan)
        del connected["mail"]
        return await made.apply(PROPOSE_JOB, arguments, plan)

    found = asyncio.run(scene())
    assert refused(found) == NO_SUCH_ACCOUNT.format(name="mail", others="notes")
    assert not (tmp_path / "jobs.toml").exists()


def test_a_job_that_asks_for_a_phone_that_cannot_get_its_replies_is_refused(
    tmp_path: Path,
) -> None:
    for phone_paired, private, said in (
        (False, False, NO_PHONE),
        (True, True, PRIVATE_STAYS),
    ):
        made = tool(tmp_path, phone_paired=phone_paired)
        asked = proposed(channel="telegram", private=private)
        assert refused(propose(made, asked)) == said
    assert not (tmp_path / "jobs.toml").exists()


def test_the_probe_cannot_be_answered_while_its_apply_is_in_flight(
    tmp_path: Path,
) -> None:
    held = asyncio.Event()
    held.set()

    class HeldLedger(InMemoryJobLedger):
        async def newest_due(self) -> Mapping[str, str] | Failure:
            await held.wait()
            return await super().newest_due()

    made = tool(tmp_path, ledger=HeldLedger())

    async def both() -> tuple[bool | None, bool | None]:
        plan = await made.plan(PROPOSE_JOB, proposed())
        assert isinstance(plan, Plan) and plan.probe is not None
        held.clear()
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


def asked_for(**fields: JsonValue) -> JsonObject:
    """Give the job as the model asks for it, with no marks."""
    marks = ("private", "outside")
    asked: JsonObject = {"accounts": [], **proposed(**fields)}
    return {k: v for k, v in asked.items() if k not in marks}


def job_call(arguments: JsonObject) -> ScriptedReply:
    return asks(ToolCallPart(id="j1", name=PROPOSE_JOB, arguments=arguments))


def run_with_job_tool(
    store: Path, spec: RunSpec, arguments: JsonObject
) -> tuple[Turned, tuple[Event, ...]]:
    clock = JumpingClock()
    tools = JoinedTools(StubTools(clock), tool(store))
    played = in_order(job_call(arguments), DONE, DONE)
    loop = in_memory(ModelByRequest(played), clock, tools)

    async def body() -> tuple[Turned, tuple[Event, ...]]:
        accepted = await loop.inbox.accept(inbound("m1", "Remind me at six."))
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(SESSION, spec, loop.deps)
        return ended, await loop.events(SESSION)

    return asyncio.run(body())


def test_a_job_in_a_run_asks_whatever_the_table_and_needs_the_code(
    tmp_path: Path,
) -> None:
    # The kits' table allows every class, a job's too.
    ended, events = run_with_job_tool(tmp_path, SPEC, asked_for())
    assert isinstance(ended, Waiting)
    (asked,) = of_type(events, "approval_asked")
    assert asked.payload["rule_id"] == "standing_change"
    assert asked.payload["code_reason"] == "standing_change"
    assert not (tmp_path / "jobs.toml").exists()


def test_a_job_that_does_not_say_which_accounts_it_needs_is_sent_back(
    tmp_path: Path,
) -> None:
    unsaid = {k: v for k, v in asked_for().items() if k != "accounts"}
    ended, events = run_with_job_tool(tmp_path, SPEC, unsaid)
    assert isinstance(ended, TurnEnd)
    assert of_type(events, "approval_asked") == []
    (result,) = of_type(events, "tool_result")
    assert "accounts" in str(result.payload["text"])


def test_a_trial_answers_no_to_a_job_and_writes_nothing(tmp_path: Path) -> None:
    trial = dataclasses.replace(SPEC, kind="trial")
    ended, events = run_with_job_tool(tmp_path, trial, asked_for())
    assert isinstance(ended, TurnEnd)
    (answered,) = of_type(events, "approval_answered")
    assert answered.payload["answered_by"] == "bench"
    assert answered.payload["answer"] == "no"
    assert not (tmp_path / "jobs.toml").exists()


SCRIPT = "#!/bin/bash\n# Made up: passes when notes.txt is there.\ntest -f notes.txt\n"
TIDY: JsonObject = {"name": "notes-tidy", "script": SCRIPT}
PAGES: JsonValue = ["https://example.com/made-up-feed"]


def check_file(store: Path, name: str = "notes-tidy") -> Path:
    return store / "checks" / f"{name}.sh"


def test_a_job_s_check_and_wake_test_are_saved_as_scripts_it_names(
    tmp_path: Path,
) -> None:
    woken: JsonObject = {"name": "is-new", "script": "#!/bin/bash\nexit 0\n"}
    found = propose(tool(tmp_path), proposed(check=TIDY, wake_test=woken))
    assert found == saved("evening-walk")
    assert check_file(tmp_path).read_text() == SCRIPT
    assert check_file(tmp_path, "is-new").read_text() == "#!/bin/bash\nexit 0\n"
    # Nothing is left beside them.
    assert sorted(p.name for p in (tmp_path / "checks").iterdir()) == [
        "is-new.sh",
        "notes-tidy.sh",
    ]
    (job,) = jobs_in(tmp_path).jobs
    assert (job.check, job.wake_test) == ("notes-tidy", "is-new")


def test_a_job_that_wakes_on_a_page_change_names_its_pages(tmp_path: Path) -> None:
    assert propose(tool(tmp_path), proposed(wake_on_change=PAGES)) == saved(
        "evening-walk"
    )
    (job,) = jobs_in(tmp_path).jobs
    assert job.wake_on_change == ("https://example.com/made-up-feed",)
    assert not (tmp_path / "checks").exists()


def test_a_script_that_would_not_show_as_itself_or_cannot_run_is_refused(
    tmp_path: Path,
) -> None:
    for script, problem in (
        ("exit 0 ‮1", "The check's script holds the character U+202E at place 8,"),
        ("exit 0\x1b", "The check's script holds the character U+001B at place 7,"),
        ("", "The check's script must be 1 to 65,536 bytes."),
        ("#" * 65_537, "The check's script must be 1 to 65,536 bytes."),
    ):
        check: JsonObject = {"name": "notes-tidy", "script": script}
        found = refused(propose(tool(tmp_path), proposed(check=check)))
        assert found.startswith(problem), found
    for name in ("claims", "Notes Tidy"):
        check = {"name": name, "script": SCRIPT}
        found = refused(propose(tool(tmp_path), proposed(check=check)))
        assert found == "The check's name must be named as an id is, and not claims."
    assert not (tmp_path / "checks").exists()
    assert not (tmp_path / "jobs.toml").exists()


def test_a_check_name_another_script_has_is_refused_and_the_same_one_kept(
    tmp_path: Path,
) -> None:
    check_file(tmp_path).parent.mkdir()
    check_file(tmp_path).write_text("#!/bin/bash\nexit 1\n")
    found = refused(propose(tool(tmp_path), proposed(check=TIDY)))
    assert found == "A check named notes-tidy is there already. Pick a new name."
    assert not (tmp_path / "jobs.toml").exists()
    # The same bytes are the same check, as a killed proposal leaves it.
    check_file(tmp_path).write_text(SCRIPT)
    assert propose(tool(tmp_path), proposed(check=TIDY)) == saved("evening-walk")
    assert check_file(tmp_path).read_text() == SCRIPT


def test_a_check_added_after_the_proposal_is_never_written_over(
    tmp_path: Path,
) -> None:
    made = tool(tmp_path)
    arguments = proposed(check=TIDY)

    async def scene() -> ToolResult | Failure:
        plan = await made.plan(PROPOSE_JOB, arguments)
        assert isinstance(plan, Plan)
        # Another proposal took the name between the plan and the write.
        check_file(tmp_path).parent.mkdir()
        check_file(tmp_path).write_text("#!/bin/bash\nexit 1\n")
        return await made.apply(PROPOSE_JOB, arguments, plan)

    found = refused(asyncio.run(scene()))
    assert found == ADDED_SINCE.format(name="notes-tidy")
    assert check_file(tmp_path).read_text() == "#!/bin/bash\nexit 1\n"
    assert not (tmp_path / "jobs.toml").exists()
    assert sorted(p.name for p in (tmp_path / "checks").iterdir()) == ["notes-tidy.sh"]


def test_a_check_and_wake_test_of_one_name_are_refused(tmp_path: Path) -> None:
    woken: JsonObject = {"name": "notes-tidy", "script": "#!/bin/bash\nexit 0\n"}
    for wake_test in (woken, TIDY):
        found = refused(
            propose(tool(tmp_path), proposed(check=TIDY, wake_test=wake_test))
        )
        assert found == SAME_NAME
    assert not (tmp_path / "checks").exists()
    assert not (tmp_path / "jobs.toml").exists()


def test_a_wake_test_s_name_taken_after_the_proposal_takes_back_its_check(
    tmp_path: Path,
) -> None:
    made = tool(tmp_path)
    woken: JsonObject = {"name": "is-new", "script": "#!/bin/bash\nexit 0\n"}
    arguments = proposed(check=TIDY, wake_test=woken)

    async def scene() -> ToolResult | Failure:
        plan = await made.plan(PROPOSE_JOB, arguments)
        assert isinstance(plan, Plan)
        # Another process took the wake test's name after the plan.
        check_file(tmp_path).parent.mkdir()
        check_file(tmp_path, "is-new").write_text("#!/bin/bash\nexit 1\n")
        return await made.apply(PROPOSE_JOB, arguments, plan)

    found = refused(asyncio.run(scene()))
    assert found == ADDED_SINCE.format(name="is-new")
    # The check this call linked is taken back: nothing was saved.
    assert sorted(p.name for p in (tmp_path / "checks").iterdir()) == ["is-new.sh"]
    assert check_file(tmp_path, "is-new").read_text() == "#!/bin/bash\nexit 1\n"
    assert not (tmp_path / "jobs.toml").exists()


def test_a_copy_a_kill_left_linked_to_a_check_is_never_written_through(
    tmp_path: Path,
) -> None:
    made = tool(tmp_path)
    arguments = proposed(check=TIDY)

    async def scene() -> ToolResult | Failure:
        plan = await made.plan(PROPOSE_JOB, arguments)
        assert isinstance(plan, Plan)
        # Another proposal linked its own script, and was killed before it
        # removed its copy, which is the same file under another name.
        check_file(tmp_path).parent.mkdir()
        check_file(tmp_path).write_text("#!/bin/bash\nexit 1\n")
        os.link(check_file(tmp_path), tmp_path / "checks" / ".notes-tidy.sh.proposed")
        return await made.apply(PROPOSE_JOB, arguments, plan)

    found = refused(asyncio.run(scene()))
    assert found == ADDED_SINCE.format(name="notes-tidy")
    assert check_file(tmp_path).read_text() == "#!/bin/bash\nexit 1\n"
    assert sorted(p.name for p in (tmp_path / "checks").iterdir()) == ["notes-tidy.sh"]
    assert not (tmp_path / "jobs.toml").exists()


def test_a_proposal_waits_while_another_process_holds_the_jobs_lock(
    tmp_path: Path,
) -> None:
    # A lock taken on its own open file is held apart from the tool's, as
    # another process's would be.
    held = os.open(tmp_path / "jobs.toml.lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(held, fcntl.LOCK_EX)
    found: list[ToolResult | Failure] = []
    waiting = threading.Thread(
        target=lambda: found.append(propose(tool(tmp_path), proposed(check=TIDY)))
    )
    waiting.start()
    waiting.join(timeout=0.5)
    try:
        assert waiting.is_alive()
        assert not (tmp_path / "jobs.toml").exists()
        assert not check_file(tmp_path).exists()
    finally:
        os.close(held)
    waiting.join()
    assert found == [saved("evening-walk")]


def test_a_job_the_reader_refuses_writes_no_script(tmp_path: Path) -> None:
    for fields in (
        {"wake_test": TIDY, "wake_on_change": PAGES},
        {"check": TIDY, "times": ["7:30"]},
    ):
        assert refused(propose(tool(tmp_path), proposed(**fields)))
    assert not (tmp_path / "checks").exists()
    assert not (tmp_path / "jobs.toml").exists()


def test_the_question_shows_a_job_s_script_whole_and_one_too_long_is_not_asked(
    tmp_path: Path,
) -> None:
    ended, events = run_with_job_tool(tmp_path, SPEC, asked_for(check=TIDY))
    assert isinstance(ended, Waiting)
    (asked,) = of_type(events, "approval_asked")
    # Shown as the saved JSON the yes is bound to, every character escaped
    # that would not show as itself.
    assert f"  check: {value_text(TIDY)}\n" in str(asked.payload["summary"])
    # A script too long to read on a phone is refused, not asked.
    long: JsonObject = {"name": "notes-tidy", "script": "# " + "x" * 3_500 + "\n"}
    ended, events = run_with_job_tool(tmp_path, SPEC, asked_for(check=long))
    assert of_type(events, "approval_asked") == []
    assert results(events)[-1]["rule_id"] == "too_long_to_show"
    assert not (tmp_path / "checks").exists()


def test_the_plan_shows_the_job_as_the_file_would_hold_it(tmp_path: Path) -> None:
    (tmp_path / "jobs.toml").write_text(OLD)
    wake: JsonObject = {"name": "notes-new", "script": "test -s notes.txt\n"}
    arguments = proposed(check=TIDY, wake_test=wake)
    plan = asyncio.run(tool(tmp_path).plan(PROPOSE_JOB, arguments))
    assert isinstance(plan, Plan) and plan.whole is not None
    job, zone = job_from_json(str(plan.whole["job"]))
    # Every default filled in, and the file's zone, not only the arguments.
    assert (job.id, job.times, zone) == ("evening-walk", ("18:00",), ZONE)
    assert (job.check, job.wake_test, job.wait_hours) == ("notes-tidy", "notes-new", 72)
    assert plan.whole["check"] == TIDY["script"]
    assert plan.whole["first_look"] == wake["script"]
    bare = asyncio.run(tool(tmp_path).plan(PROPOSE_JOB, proposed()))
    assert isinstance(bare, Plan) and bare.whole is not None
    assert (bare.whole["check"], bare.whole["first_look"]) == (None, None)


def test_an_id_used_while_the_question_was_open_is_refused(tmp_path: Path) -> None:
    ledger = InMemoryJobLedger()
    made = tool(tmp_path, ledger=ledger)
    arguments = proposed(id="morning-notes")

    async def scene() -> ToolResult | Failure:
        plan = await made.plan(PROPOSE_JOB, arguments)
        assert isinstance(plan, Plan)
        assert await ledger.record_tick((job_row(),), {}, ()) is None
        return await made.apply(PROPOSE_JOB, arguments, plan)

    assert "was used before" in refused(asyncio.run(scene()))
    assert not (tmp_path / "jobs.toml").exists()


def test_a_job_that_cannot_be_saved_is_refused_before_you_are_asked(
    tmp_path: Path,
) -> None:
    # A yes to it would do nothing, and you would be asked a second time.
    def planned(made: JobProposals, **fields: JsonValue) -> str:
        found = asyncio.run(made.plan(PROPOSE_JOB, proposed(**fields)))
        assert not isinstance(found, Plan), found
        return refused(found)

    assert planned(tool(tmp_path, zone=None)) == NO_ZONE
    (tmp_path / "jobs.toml").write_text(OLD)
    used = "was used before"
    assert used in planned(tool(tmp_path), id="morning-notes")
    assert "times must be" in planned(tool(tmp_path), times=["8:30"])
    assert planned(tool(tmp_path), times=[7]) == NOT_WRITABLE
    (tmp_path / "jobs.toml").write_text("v = ")
    assert planned(tool(tmp_path)) == OLD_FILE_PROBLEM
    # A job taken out of the file keeps its rows, so its id is used too.
    (tmp_path / "jobs.toml").unlink()
    ledger = InMemoryJobLedger()
    assert asyncio.run(ledger.record_tick((job_row(),), {}, ())) is None
    assert used in planned(tool(tmp_path, ledger=ledger), id="morning-notes")


def test_the_question_saves_the_job_its_plan_showed(tmp_path: Path) -> None:
    ended, events = run_with_job_tool(tmp_path, SPEC, asked_for(check=TIDY))
    assert isinstance(ended, Waiting)
    (asked,) = of_type(events, "approval_asked")
    whole = asked.payload["whole"]
    assert isinstance(whole, dict) and whole["check"] == TIDY["script"]
    job, _ = job_from_json(str(whole["job"]))
    assert (job.id, job.check) == ("evening-walk", "notes-tidy")
