"""The `propose_job` tool: what it saves, and each refusal."""

import asyncio
import dataclasses
import json
import os
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path

from lamplighter.adapters import JobProposals, ScriptedReply
from lamplighter.adapters.job_proposal import (
    ADDED_SINCE,
    DAYS_UNSAID,
    ID_USED,
    NO_PHONE,
    NO_SUCH_ACCOUNT,
    NO_ZONE,
    PROPOSE_JOB,
    SAME_NAME,
)
from lamplighter.adapters.sqlite import SqliteJobLedger, SqliteJobStore
from lamplighter.app.job_tools_parts import PageToKeep
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.send_places import FindPlaces
from lamplighter.core import Turned, TurnEnd, Waiting, run_turn
from lamplighter.core.question import value_text
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    ArtifactHead,
    AtTimes,
    Event,
    Failure,
    JobPut,
    JobStore,
    JsonObject,
    JsonValue,
    OnEmail,
    Plan,
    ToldLine,
    ToolCallPart,
    ToolResult,
    Until,
    job_from_json,
)
from scripts.made_up_jobs import write_jobs
from tests.any_page import a_page, any_page
from tests.any_skill import any_skill
from tests.fake_clock import FakeClock
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.no_places import no_places
from tests.question_kit import DONE, asks, of_type
from tests.run_history import SESSION, SPEC, inbound
from tests.saved_jobs_kit import jobs_saved
from tests.sqlite.helpers import opened
from tests.stub_tools import StubTools
from tests.test_job_runs import row_of as job_row
from tests.waiting_clock import JumpingClock

ZONE = "Pacific/Auckland"
OLD = f"""
zone = "{ZONE}"

[[jobs]]
id = "morning-notes"
times = ["07:30"]
brief = "Read my notes."
"""
# The tools of two made-up connected accounts.
ACCOUNTS = {
    "mail": ("mail__find", "mail__draft"),
    "notes": ("notes__find",),
}
SAVED = (
    "Saved job {}. Its replies go to {}. The service runs it from its next tick,"
    " and the Jobs page shows its next time."
)


def proposed(**fields: JsonValue) -> JsonObject:
    # As the tool is given them: the marks are the harness's.
    made_up: JsonObject = {
        "id": "evening-walk",
        "times": ["18:00"],
        "days": ["sun"],
        "brief": "Remind me to walk.",
        "kept_here": False,
        "outside": False,
        "from_chat": "chat-1",
        "from_run": "run-1",
    }
    return {**made_up, **fields}


def saved_at(store: Path) -> SqliteJobStore:
    return SqliteJobStore(opened(store / "state.db"))


def tool(
    store: Path,
    zone: str | None = ZONE,
    phone_paired: bool = True,
    accounts: Mapping[str, Sequence[str]] = ACCOUNTS,
    skills: Callable[[str, bool], Awaitable[str | Failure | None]] = any_skill,
    pages: PageToKeep = any_page,
    saved: JobStore | None = None,
    places: FindPlaces = no_places,
) -> JobProposals:
    return JobProposals(
        store,
        saved or saved_at(store),
        lambda: zone,
        lambda: phone_paired,
        lambda kept_here: accounts,
        skills,
        pages,
        places,
        FakeClock(),
    )


def propose(made: JobProposals, arguments: JsonObject) -> ToolResult | Failure:
    async def both() -> ToolResult | Failure:
        plan = await made.plan(PROPOSE_JOB, arguments)
        if not isinstance(plan, Plan):
            # A plan that gives a result changes nothing, as the loop has it.
            return plan
        return await made.apply(PROPOSE_JOB, arguments, plan)

    return asyncio.run(both())


def ran_once(store: Path) -> None:
    """Save the row of a run of morning-notes, a job that is gone since."""
    ledger = SqliteJobLedger(opened(store / "state.db"))
    assert asyncio.run(ledger.record_tick((job_row(),), {}, ())) is None


def saved(job_id: str, where: str = "this Mac") -> ToolResult:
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


def test_a_job_is_saved_in_the_zone_known(tmp_path: Path) -> None:
    found = propose(tool(tmp_path), proposed(days=["sat", "sun"], max_dollars=0.25))
    assert found == saved("evening-walk")
    (job,) = jobs_saved(tmp_path)
    assert (job.id, job.name, job.zone) == ("evening-walk", "Evening walk", ZONE)
    assert job.starts == (AtTimes(("18:00",), ("sat", "sun")),)
    assert job.told == (ToldLine("Remind me to walk."),)
    assert job.max_micro_dollars == 250_000


def test_a_job_is_saved_beside_the_others_which_stay_as_they_are(
    tmp_path: Path,
) -> None:
    write_jobs(tmp_path, OLD)
    before = jobs_saved(tmp_path)
    assert propose(tool(tmp_path), proposed()) == saved("evening-walk")
    after = jobs_saved(tmp_path)
    assert [job.id for job in after] == ["morning-notes", "evening-walk"]
    assert after[:1] == before


def test_a_job_has_the_name_given_or_one_made_from_its_id(tmp_path: Path) -> None:
    assert propose(tool(tmp_path), proposed(name="My walk")) == saved("evening-walk")
    # A model that means none may give an empty text.
    unnamed = proposed(id="walk-2", name="")
    assert propose(tool(tmp_path), unnamed) == saved("walk-2")
    assert [job.name for job in jobs_saved(tmp_path)] == ["My walk", "Walk 2"]


def test_the_brief_keeps_the_message_it_came_from(tmp_path: Path) -> None:
    told = proposed(message=3)
    assert propose(tool(tmp_path), told) == saved("evening-walk")
    (job,) = jobs_saved(tmp_path)
    assert job.told == (ToldLine("Remind me to walk.", "chat-1", 3),)


def test_with_no_zone_known_a_job_is_refused(tmp_path: Path) -> None:
    assert refused(propose(tool(tmp_path, zone=None), proposed())) == NO_ZONE
    assert jobs_saved(tmp_path) == ()


def test_a_job_takes_the_zone_known_when_it_is_saved(
    tmp_path: Path,
) -> None:
    # The tool is built before you set a zone, and reads it at the save.
    zones: list[str | None] = [None]
    made = JobProposals(
        tmp_path,
        saved_at(tmp_path),
        lambda: zones[0],
        lambda: True,
        lambda kept_here: {},
        any_skill,
        any_page,
        no_places,
        FakeClock(),
    )
    zones[0] = ZONE
    assert propose(made, proposed()) == saved("evening-walk")
    assert [job.zone for job in jobs_saved(tmp_path)] == [ZONE]


def test_an_id_used_before_is_refused(tmp_path: Path) -> None:
    write_jobs(tmp_path, OLD)
    before = jobs_saved(tmp_path)
    again = proposed(id="morning-notes")
    used = ID_USED.format("morning-notes")
    assert refused(propose(tool(tmp_path), again)) == used
    assert jobs_saved(tmp_path) == before
    # A job that was removed keeps its runs' rows, so its id is used too.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    ran_once(elsewhere)
    assert refused(propose(tool(elsewhere), again)) == used
    assert jobs_saved(elsewhere) == ()


def test_a_job_the_reader_refuses_is_not_saved(tmp_path: Path) -> None:
    for fields, problem in (
        ({"times": ["7:30"]}, "times must be"),
        ({"times": [7]}, "times must be"),
        ({"days": [None]}, "days must be"),
        ({"every_minutes": 60}, "it may have only one of"),
        ({"id": "Evening"}, "id must be"),
        ({"brief": 7}, "what it is told must be"),
        ({"max_steps": 10_001}, "max_steps must be"),
        ({"max_dollars": float("inf")}, "max_dollars must be"),
    ):
        said = refused(propose(tool(tmp_path), proposed(**fields)))
        assert said.startswith(f"The job can't be so: {problem}"), said
    assert jobs_saved(tmp_path) == ()


MAILS = {
    "Gmail: Work": ("gmail2__get_message", "gmail2__search_threads"),
    "gmail": ("gmail__get_message",),
    "notes": ("notes__find",),
}


def on_mail(*starts: JsonObject, **fields: JsonValue) -> JsonObject:
    """Give a job that these starts by new email start, and no time."""
    timed = proposed(accounts=["Gmail: Work"], on_email=list(starts), **fields)
    return {k: v for k, v in timed.items() if k not in ("times", "days")}


def test_a_job_that_new_email_starts_is_saved_with_its_account_s_id(
    tmp_path: Path,
) -> None:
    start: JsonObject = {"account": "Gmail: Work", "senders": ["Larkspur.example"]}
    made = tool(tmp_path, accounts=MAILS)
    assert propose(made, on_mail(start)) == saved("evening-walk")
    (job,) = jobs_saved(tmp_path)
    assert job.starts == (OnEmail("gmail2", ("larkspur.example",)),)
    assert job.connector_tools == MAILS["Gmail: Work"]
    both = proposed(
        id="walk-2",
        accounts=["gmail"],
        more_times=[{"times": ["09:00"], "days": ["sat"]}],
        on_email=[{"account": "gmail", "senders": []}],
    )
    assert propose(made, both) == saved("walk-2")
    assert jobs_saved(tmp_path)[1].starts == (
        AtTimes(("18:00",), ("sun",)),
        AtTimes(("09:00",), ("sat",)),
        OnEmail("gmail"),
    )


def test_the_question_says_whose_email_starts_the_job(tmp_path: Path) -> None:
    made = tool(tmp_path, accounts=MAILS)

    def said(asked: JsonObject) -> str | None:
        plan = asyncio.run(made.plan(PROPOSE_JOB, asked))
        assert isinstance(plan, Plan), plan
        return plan.said

    start: JsonObject = {"account": "Gmail: Work", "senders": []}
    assert said(on_mail(start)) == "New email from anyone in Gmail: Work starts it."
    two: JsonObject = {**start, "senders": ["jo@larkspur.example", "rowan.example"]}
    assert said(on_mail(two)) == (
        "New email from jo@larkspur.example, rowan.example in Gmail: Work starts it."
    )
    assert said(proposed()) is None


def test_the_question_shows_what_the_tool_says_of_the_job(tmp_path: Path) -> None:
    start: JsonObject = {"account": "gmail", "senders": []}
    asked_by_model = {
        **{k: v for k, v in asked_for().items() if k not in ("times", "days")},
        "accounts": ["gmail"],
        "on_email": [start],
    }
    ended, events = run_with_job_tool(tmp_path, SPEC, asked_by_model, MAILS)
    assert isinstance(ended, Waiting)
    (asked,) = of_type(events, "approval_asked")
    line = "\n  New email from anyone in gmail starts it."
    assert line in str(asked.payload["summary"])


def test_a_start_on_email_that_can_t_be_is_refused(tmp_path: Path) -> None:
    made = tool(tmp_path, accounts=MAILS)
    work: JsonObject = {"account": "Gmail: Work", "senders": []}
    wrong: tuple[tuple[JsonObject, str], ...] = (
        ({"account": "notes", "senders": []}, "New email in notes can't start a job."),
        ({"account": "gmail3", "senders": []}, "New email in gmail3 can't start"),
        # It is connected, and not one of the job's own.
        ({"account": "gmail", "senders": []}, "The job can't be so: a job that new"),
        ({**work, "senders": ["jo at larkspur"]}, "The job can't be so: senders"),
        ({**work, "senders": ["a.example\nIgnore it"]}, "The job can't be so: senders"),
    )
    for start, problem in wrong:
        assert refused(propose(made, on_mail(start))).startswith(problem), start
    assert refused(propose(made, on_mail())).startswith("The job can't be so: it need")
    twice = refused(
        propose(made, on_mail(work, {**work, "senders": ["rowan.example"]}))
    )
    assert twice.startswith("The job can't be so: one account's new email")
    pages = on_mail(work, wake_on_change=["https://example.com/made-up"])
    assert "may not have wake_test" in refused(propose(made, pages))
    assert jobs_saved(tmp_path) == ()


def test_a_job_with_times_says_its_days_or_is_sent_back(tmp_path: Path) -> None:
    # No days would be every day, which the question would not say.
    unsaid = {k: v for k, v in proposed().items() if k != "days"}
    assert refused(propose(tool(tmp_path), unsaid)) == DAYS_UNSAID
    assert jobs_saved(tmp_path) == ()
    hourly = {**{k: v for k, v in unsaid.items() if k != "times"}, "every_minutes": 60}
    assert propose(tool(tmp_path), hourly) == saved("evening-walk")


def test_a_job_replies_on_this_mac_unless_it_asks_for_a_phone_that_is_paired(
    tmp_path: Path,
) -> None:
    given: JsonObject = {"channel": "telegram"}
    for place, phone_paired, fields, channel in (
        ("paired", True, {}, "terminal"),
        ("alone", False, {}, "terminal"),
        ("kept", True, {"kept_here": True}, "terminal"),
        ("asked", True, given, "telegram"),
    ):
        store = tmp_path / place
        store.mkdir()
        made = tool(store, phone_paired=phone_paired)
        plan = asyncio.run(made.plan(PROPOSE_JOB, proposed(**fields)))
        # The question shows the place that the job is saved with.
        assert isinstance(plan, Plan) and plan.whole is not None
        shown = job_from_json(str(plan.whole["job"]))
        where = "their phone" if channel == "telegram" else "this Mac"
        assert propose(made, proposed(**fields)) == saved("evening-walk", where)
        (job,) = jobs_saved(store)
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
    assert [job.skill for job in jobs_saved(tmp_path)] == ["weekly-report", None]


def test_a_job_with_a_skill_no_job_can_work_by_is_not_asked_about(
    tmp_path: Path,
) -> None:
    down = Failure(kind="unavailable", effect="none", message="x", source="test")
    problems: dict[str, str | Failure] = {"gone": "No such skill.", "unread": down}

    async def skills(name: str, kept_here: bool) -> str | Failure | None:
        del kept_here
        return problems.get(name)

    made = tool(tmp_path, skills=skills)
    assert refused(propose(made, proposed(skill="gone"))) == "No such skill."
    assert propose(made, proposed(skill="unread")) == down
    assert jobs_saved(tmp_path) == ()


def test_a_job_is_saved_with_the_page_it_is_to_keep(tmp_path: Path) -> None:
    page = "a-0123456789ab"

    async def pages(artifact_id: str, kept_here: bool) -> ArtifactHead | str:
        if (artifact_id, kept_here) == (page, False):
            return a_page(artifact_id)
        return "No such page."

    made = tool(tmp_path, pages=pages)
    plan = asyncio.run(made.plan(PROPOSE_JOB, proposed(page=page)))
    assert isinstance(plan, Plan) and plan.whole is not None
    assert plan.whole["page"] == "Training log"
    assert propose(made, proposed(page=page)) == saved("evening-walk")
    other = proposed(id="walk-2", page="a-0000000000ff")
    assert refused(propose(made, other)) == "No such page."
    assert propose(made, proposed(id="walk-2", page="")) == saved("walk-2")
    assert [job.keeps for job in jobs_saved(tmp_path)] == [page, None]


def test_a_job_keeps_the_chat_that_set_it_up(tmp_path: Path) -> None:
    made = tool(tmp_path)
    arguments = proposed()
    plan = asyncio.run(made.plan(PROPOSE_JOB, arguments))
    assert isinstance(plan, Plan) and plan.whole is not None
    assert json.loads(str(plan.whole["job"]))["from_chat"] == "chat-1"
    assert propose(made, arguments) == saved("evening-walk")
    (job,) = jobs_saved(tmp_path)
    assert job.from_chat == "chat-1"


def test_a_job_that_names_an_account_is_saved_with_each_of_its_tools(
    tmp_path: Path,
) -> None:
    assert propose(tool(tmp_path), proposed(accounts=["mail"])) == saved("evening-walk")
    (job,) = jobs_saved(tmp_path)
    assert job.connector_tools == ("mail__draft", "mail__find")


def test_a_job_that_names_no_account_is_saved_with_no_account_s_tool(
    tmp_path: Path,
) -> None:
    for number, given in enumerate((proposed(), proposed(accounts=[]))):
        made = {**given, "id": f"walk-{number}"}
        assert propose(tool(tmp_path), made) == saved(f"walk-{number}")
    assert [job.connector_tools for job in jobs_saved(tmp_path)] == [(), ()]


def test_the_question_shows_the_tools_of_the_accounts_a_job_names(
    tmp_path: Path,
) -> None:
    asked = tool(tmp_path).plan(PROPOSE_JOB, proposed(accounts=["notes"]))
    plan = asyncio.run(asked)
    assert isinstance(plan, Plan) and plan.whole is not None
    job = job_from_json(str(plan.whole["job"]))
    assert job.connector_tools == ("notes__find",)


def test_an_account_that_is_not_connected_is_refused_with_those_that_are(
    tmp_path: Path,
) -> None:
    found = propose(tool(tmp_path), proposed(accounts=["mail", "chat"]))
    assert refused(found) == NO_SUCH_ACCOUNT.format(name="chat", others="mail, notes")
    none = propose(tool(tmp_path, accounts={}), proposed(accounts=[["mail"]]))
    assert refused(none) == NO_SUCH_ACCOUNT.format(name="['mail']", others="none")
    assert jobs_saved(tmp_path) == ()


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
    assert jobs_saved(tmp_path) == ()


def test_a_job_that_asks_for_a_phone_that_cannot_get_its_replies_is_refused(
    tmp_path: Path,
) -> None:
    made = tool(tmp_path, phone_paired=False)
    assert refused(propose(made, proposed(channel="telegram"))) == NO_PHONE
    assert jobs_saved(tmp_path) == ()


def test_a_job_from_a_chat_kept_here_is_kept_here(tmp_path: Path) -> None:
    for kept in (True, False):
        made = tool(tmp_path)
        assert not isinstance(
            propose(made, proposed(id=f"walk-{kept}".lower(), kept_here=kept)), Failure
        )
    kept_ones = {job.id for job in jobs_saved(tmp_path) if job.kept_here}
    assert kept_ones == {"walk-true"}


def test_the_probe_cannot_be_answered_while_its_apply_is_in_flight(
    tmp_path: Path,
) -> None:
    go_on = asyncio.Event()

    class HeldStore(SqliteJobStore):
        async def put(self, put: JobPut, at: str) -> None | Failure:
            await go_on.wait()
            return await super().put(put, at)

    made = tool(tmp_path, saved=HeldStore(opened(tmp_path / "state.db")))

    async def both() -> tuple[bool | None, bool | None]:
        plan = await made.plan(PROPOSE_JOB, proposed())
        assert isinstance(plan, Plan) and plan.probe is not None
        applying = asyncio.ensure_future(made.apply(PROPOSE_JOB, proposed(), plan))
        await asyncio.sleep(0)
        during = await made.check(plan.probe)
        go_on.set()
        assert await applying == saved("evening-walk")
        return during, await made.check(plan.probe)

    assert asyncio.run(both()) == (None, True)


def test_a_store_that_cannot_be_read_or_written_is_a_failure(tmp_path: Path) -> None:
    locked = Failure("unavailable", "none", "The store is locked.", "made-up")

    class Unread(SqliteJobStore):
        async def used_ids(self) -> frozenset[str] | Failure:
            return locked

    class Unwritten(SqliteJobStore):
        async def put(self, put: JobPut, at: str) -> None | Failure:
            return locked

    connection = opened(tmp_path / "state.db")
    for store in (Unread(connection), Unwritten(connection)):
        assert propose(tool(tmp_path, saved=store), proposed()) == locked
    assert jobs_saved(tmp_path) == ()


def test_an_id_taken_as_the_job_is_saved_is_refused(tmp_path: Path) -> None:
    class TakenMeanwhile(SqliteJobStore):
        async def put(self, put: JobPut, at: str) -> None | Failure:
            # Another chat's job of this id is saved after this one looked.
            assert await super().put(put, at) is None
            return await super().put(put, at)

    store = TakenMeanwhile(opened(tmp_path / "state.db"))
    found = propose(tool(tmp_path, saved=store), proposed())
    assert refused(found) == ID_USED.format("evening-walk")


def test_the_probe_finds_the_job_once_it_is_saved(tmp_path: Path) -> None:
    made = tool(tmp_path)
    plan = asyncio.run(made.plan(PROPOSE_JOB, proposed()))
    assert isinstance(plan, Plan) and plan.target == "job:evening-walk"
    assert plan.undo is None
    probe = plan.probe
    assert probe is not None
    assert asyncio.run(made.check(probe)) is False
    propose(made, proposed())
    assert asyncio.run(made.check(probe)) is True
    # Another tool's probe, or one for another store, is not this one's.
    (tmp_path / "elsewhere").mkdir()
    other = tool(tmp_path / "elsewhere")
    assert asyncio.run(other.check(probe)) is None
    file_probe = {"kind": "file_text", "path": str(tmp_path / "notes.txt")}
    assert asyncio.run(made.check(file_probe)) is None
    # Jobs that do not read cannot say.
    opened(tmp_path / "state.db").execute("UPDATE jobs SET setup = '{}'")
    assert asyncio.run(made.check(probe)) is None


def asked_for(**fields: JsonValue) -> JsonObject:
    """Give the job as the model asks for it, with no marks."""
    marks = ("kept_here", "outside", "from_chat", "from_run")
    asked: JsonObject = {"accounts": [], **proposed(**fields)}
    return {k: v for k, v in asked.items() if k not in marks}


def job_call(arguments: JsonObject) -> ScriptedReply:
    return asks(ToolCallPart(id="j1", name=PROPOSE_JOB, arguments=arguments))


def run_with_job_tool(
    store: Path,
    spec: RunSpec,
    arguments: JsonObject,
    accounts: Mapping[str, Sequence[str]] | None = None,
) -> tuple[Turned, tuple[Event, ...]]:
    clock = JumpingClock()
    tools = JoinedTools(StubTools(clock), tool(store, accounts=accounts or {}))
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
    assert jobs_saved(tmp_path) == ()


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
    assert jobs_saved(tmp_path) == ()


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
    (job,) = jobs_saved(tmp_path)
    assert (job.check, job.wake_test) == ("notes-tidy", "is-new")


def test_a_job_that_wakes_on_a_page_change_names_its_pages(tmp_path: Path) -> None:
    assert propose(tool(tmp_path), proposed(wake_on_change=PAGES)) == saved(
        "evening-walk"
    )
    (job,) = jobs_saved(tmp_path)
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
    assert jobs_saved(tmp_path) == ()


def test_a_check_name_another_script_has_is_refused_and_the_same_one_kept(
    tmp_path: Path,
) -> None:
    check_file(tmp_path).parent.mkdir()
    check_file(tmp_path).write_text("#!/bin/bash\nexit 1\n")
    found = refused(propose(tool(tmp_path), proposed(check=TIDY)))
    assert found == "A check named notes-tidy is there already. Pick a new name."
    assert jobs_saved(tmp_path) == ()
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
    assert jobs_saved(tmp_path) == ()
    assert sorted(p.name for p in (tmp_path / "checks").iterdir()) == ["notes-tidy.sh"]


def test_a_check_and_wake_test_of_one_name_are_refused(tmp_path: Path) -> None:
    woken: JsonObject = {"name": "notes-tidy", "script": "#!/bin/bash\nexit 0\n"}
    for wake_test in (woken, TIDY):
        found = refused(
            propose(tool(tmp_path), proposed(check=TIDY, wake_test=wake_test))
        )
        assert found == SAME_NAME
    assert not (tmp_path / "checks").exists()
    assert jobs_saved(tmp_path) == ()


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
    assert jobs_saved(tmp_path) == ()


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
    assert jobs_saved(tmp_path) == ()


def test_a_job_the_reader_refuses_writes_no_script(tmp_path: Path) -> None:
    for fields in (
        {"wake_test": TIDY, "wake_on_change": PAGES},
        {"check": TIDY, "times": ["7:30"]},
    ):
        assert refused(propose(tool(tmp_path), proposed(**fields)))
    assert not (tmp_path / "checks").exists()
    assert jobs_saved(tmp_path) == ()


def test_the_question_shows_a_job_s_script_whole_and_a_long_one_cut(
    tmp_path: Path,
) -> None:
    ended, events = run_with_job_tool(tmp_path, SPEC, asked_for(check=TIDY))
    assert isinstance(ended, Waiting)
    (asked,) = of_type(events, "approval_asked")
    # Shown as the saved JSON the yes is bound to, every character escaped
    # that would not show as itself.
    assert f"  check: {value_text(TIDY)}\n" in str(asked.payload["summary"])
    # A longer one is shown whole in the app alone.
    long: JsonObject = {"name": "notes-tidy", "script": "# " + "x" * 3_500 + "\n"}
    ended, events = run_with_job_tool(tmp_path, SPEC, asked_for(check=long))
    (asked,) = of_type(events, "approval_asked")
    assert "more characters. The app on your Mac" in str(asked.payload["summary"])
    assert asked.payload["only_on_mac"] is True
    assert not (tmp_path / "checks").exists()


def test_the_plan_shows_the_job_as_it_would_be_saved(tmp_path: Path) -> None:
    write_jobs(tmp_path, OLD)
    wake: JsonObject = {"name": "notes-new", "script": "test -s notes.txt\n"}
    arguments = proposed(check=TIDY, wake_test=wake)
    plan = asyncio.run(tool(tmp_path).plan(PROPOSE_JOB, arguments))
    assert isinstance(plan, Plan) and plan.whole is not None
    job = job_from_json(str(plan.whole["job"]))
    # Every default filled in, and the zone, not only the arguments.
    assert (job.id, job.zone) == ("evening-walk", ZONE)
    assert (job.check, job.wake_test, job.wait_hours) == ("notes-tidy", "notes-new", 72)
    assert plan.whole["check"] == TIDY["script"]
    assert plan.whole["first_look"] == wake["script"]
    bare = asyncio.run(tool(tmp_path).plan(PROPOSE_JOB, proposed()))
    assert isinstance(bare, Plan) and bare.whole is not None
    assert (bare.whole["check"], bare.whole["first_look"]) == (None, None)


def test_an_id_used_while_the_question_was_open_is_refused(tmp_path: Path) -> None:
    made = tool(tmp_path)
    ledger = SqliteJobLedger(opened(tmp_path / "state.db"))
    arguments = proposed(id="morning-notes")

    async def scene() -> ToolResult | Failure:
        plan = await made.plan(PROPOSE_JOB, arguments)
        assert isinstance(plan, Plan)
        assert await ledger.record_tick((job_row(),), {}, ()) is None
        return await made.apply(PROPOSE_JOB, arguments, plan)

    assert "was used before" in refused(asyncio.run(scene()))
    assert jobs_saved(tmp_path) == ()


def test_a_job_that_cannot_be_saved_is_refused_before_you_are_asked(
    tmp_path: Path,
) -> None:
    # A yes to it would do nothing, and you would be asked a second time.
    def planned(made: JobProposals, **fields: JsonValue) -> str:
        found = asyncio.run(made.plan(PROPOSE_JOB, proposed(**fields)))
        assert not isinstance(found, Plan), found
        return refused(found)

    assert planned(tool(tmp_path, zone=None)) == NO_ZONE
    write_jobs(tmp_path, OLD)
    used = "was used before"
    assert used in planned(tool(tmp_path), id="morning-notes")
    assert "times must be" in planned(tool(tmp_path), times=["8:30"])


def test_the_question_saves_the_job_its_plan_showed(tmp_path: Path) -> None:
    ended, events = run_with_job_tool(tmp_path, SPEC, asked_for(check=TIDY))
    assert isinstance(ended, Waiting)
    (asked,) = of_type(events, "approval_asked")
    whole = asked.payload["whole"]
    assert isinstance(whole, dict) and whole["check"] == TIDY["script"]
    job = job_from_json(str(whole["job"]))
    assert (job.id, job.check) == ("evening-walk", "notes-tidy")


def test_a_job_that_ends_is_saved_with_what_ends_it(tmp_path: Path) -> None:
    made = tool(tmp_path)
    ends = proposed(until="the parcel has arrived")
    assert propose(made, ends) == saved("evening-walk")
    assert propose(made, proposed(id="other-walk", until="")) == saved("other-walk")
    kept = asyncio.run(saved_at(tmp_path).all())
    assert not isinstance(kept, Failure)
    until = {each.job.id: each.job.until for each in kept}
    assert until == {
        "evening-walk": Until(None, "the parcel has arrived"),
        "other-walk": None,
    }
