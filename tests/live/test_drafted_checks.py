"""Whether a check a model drafts for a job is right about real runs of that job.

Every job, account and file is made up, and the default run leaves this test out.
It is for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running. The checks it drafts run behind the check's own
wall. It takes the settings of `test_account_questions.py`, and
LAMPLIGHTER_MEASURE_SET, which is `design`, `acts` or `judge`:

    uv run pytest -m live_local -s tests/live/test_drafted_checks.py

Each check is drafted as the app drafts one: tried on the model's own planted
cases, and sent back with what is wrong as often as the app does. Then it judges
the runs in `checked_jobs.py`, `checked_acts.py` or, for `judge`,
`checked_errands.py`, which the model never saw.

THE RULE, fixed before the first run of each `judge` set, for two drafts for each
of its 8 jobs. The drafting passes when all of these hold:

- a check: 15 or more of the 16 drafts end in one.
- fine runs: 44 or more of the 48 pass. One that fails sends a job that did its
  work into two repairs.
- a check that no fine run passes: at most 1 of the 16.
- the run that did none of its work: 15 or more of the 16 fail.
- the other wrong runs: 40 or more of the 48 fail. The first two sets had 32 of
  these, held to no number, since a check may miss what it says it can't tell.

Its first `judge` set did not pass: 38 of 48 fine runs, and 14 of 16 that did
nothing. Four of the five checks that failed a fine run did so over the wording
of the reply, or held it against a file. Since then a drafted check is not given
the reply. Those jobs are in `design` now, and `judge` has 8 others.

The second `judge` set passed with Qwen4 on 2026-12-25: 16 of 16 drafts end in a
check, 46 of 48 fine runs pass, no check fails every fine run, and 16 of 16 runs
that did nothing fail. Of the other 32 wrong runs 30 fail.

Then a check drafted for a real job failed good drafts that had none of about 30
topic words, and passed five drafts, a draft for a stranger, and a file that an
earlier run could have left. None of the runs here had shown it. So what the
drafter is told was changed, and the third `judge` set, in `checked_acts.py`, had
runs of these kinds in every job. It did not pass, on 2026-12-26: 36 of 48 fine runs.
Six of the misses were its own mistake, an event longer than its job asks for. The
others were a check that took no shell command for a look, one that wanted a channel's
name in its id, and one that looked for its own names of the days. Since then a
command counts among a run's reads too.

The fourth `judge` set, 8 new jobs, passed with Qwen4 on 2026-12-26: 16 of 16 drafts
end in a check, 46 of 48 fine runs pass, no check fails every fine run, 16 of 16 runs
that did nothing fail, and 47 of 48 other wrong ones.
"""

import asyncio
import dataclasses
import json
import os
import shutil
import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import pytest

from lamplighter.adapters import FileLedger, SystemClock, SystemIds
from lamplighter.app.chat import listed
from lamplighter.app.check_drafting import drafted_check_name, write_drafted
from lamplighter.app.check_plant import Planted, Planting, plant_cases
from lamplighter.app.link.job_draft import MOST_DRAFTS
from lamplighter.app.main import check_running
from lamplighter.core import (
    DraftedCheck,
    JobRunTools,
    check_draft_request,
    check_redraft_request,
    fold_reply,
    got_wrong_problem,
    job_run_tools,
    read_check_draft,
)
from lamplighter.core.connector_grant import server_of
from lamplighter.core.reply import Reply
from lamplighter.ports import (
    CheckRef,
    Failure,
    JobResult,
    ModelClient,
    ModelRequest,
    ScheduledJob,
    Secret,
    ToldLine,
    job_from_json,
)
from tests.live import live_chat
from tests.live.checked_acts import ACTS
from tests.live.checked_errands import JUDGE
from tests.live.checked_jobs import DESIGN, JUDGED, CheckedJob, MadeUpRun
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import settings_with
from tests.live.test_job_endings import GivesWay
from tests.test_job_runs import row_of

SETS = {"design": (*DESIGN, *JUDGED), "acts": ACTS, "judge": JUDGE}


@dataclasses.dataclass
class Tried:
    """The newest check drafted, as it stands after a try on its own cases."""

    ref: CheckRef | None = None
    drafted: DraftedCheck | None = None
    problems: list[str] = dataclasses.field(default_factory=list[str])


async def asked(client: ModelClient, request: ModelRequest) -> Reply:
    """Give the model's whole reply to the request."""
    return fold_reply([event async for event in client.stream(request)])


async def tried(
    so_far: Tried, reply: Reply, tools: JobRunTools, planting: Planting
) -> str | None:
    """Try the check the reply drafts, and give what to send back, or None."""
    drafted = read_check_draft(reply, tools)
    if isinstance(drafted, Failure):
        return drafted.message
    # Each draft is another name, so a second one is written beside the first.
    name = drafted_check_name("a-job", drafted.script)
    folder = planting.checks_dir / f"{name}.planted"
    shutil.rmtree(folder, ignore_errors=True)
    write_drafted(planting.checks_dir, name, drafted)

    async def go_on(done: int, of: int) -> bool:
        return True

    planted = await plant_cases(planting, name, go_on)
    assert isinstance(planted, Planted), planted
    so_far.ref = CheckRef(name, planted.body.check_hash)
    so_far.drafted = drafted
    return got_wrong_problem(planted.body.cases, planted.said)


async def drafted_for(
    client: ModelClient, job: ScheduledJob, tools: JobRunTools, planting: Planting
) -> Tried:
    """Draft a check as the app does, and send it back with what is wrong."""
    so_far = Tried()
    request = check_draft_request(job, tools, client.profile)
    for _ in range(MOST_DRAFTS):
        reply = await asked(client, request)
        problem = await tried(so_far, reply, tools, planting)
        if problem is None:
            break
        so_far.problems.append(problem)
        request = check_redraft_request(job, tools, client.profile, reply, problem)
    return so_far


async def judged(run: MadeUpRun, ref: CheckRef, planting: Planting) -> tuple[str, str]:
    """Give the check's outcome on a run and its first line of evidence."""
    work = planting.scratch_dir / planting.ids.new_id()
    work.mkdir(parents=True)
    for name, text in run.files.items():
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    result = JobResult("s", "r", run.reply, run.changes, run.reads, "a-job", 0)
    verdict = await planting.check_in(str(work)).run(ref, result)
    return verdict.outcome, verdict.evidence[0].text


async def one_draft(folder: Path, model: str, made: CheckedJob) -> dict[str, object]:
    """Draft a check for the job, and give what it says of each made-up run."""
    chat = LiveChat(folder, Secret("anthropic", "made-up"), model=model)
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    definitions = None if given is None else Path(given)
    worlds = ConnectedWorlds(definitions, datetime.now().astimezone())
    accounts = [entry for entry in worlds.tools.list_tools()]
    named = [entry.spec.name for entry in accounts]
    job = dataclasses.replace(
        job_from_json(row_of(mode="on_time").job_json),
        id="a-job",
        told=(ToldLine(made.brief),),
        connector_tools=tuple(n for n in named if server_of(n) in made.accounts),
    )
    built_in = listed(chat.tooling.tools, chat.config).values()
    tools = job_run_tools(job, [*built_in, *accounts])
    ids = SystemIds()
    checks = dataclasses.replace(
        chat.config.checks, scratch_dir=str(folder / "check-scratch")
    )
    config = dataclasses.replace(chat.config, checks=checks)
    running = check_running(config, SystemClock(), ids)
    checks_dir = folder / "checks"
    planting = Planting(
        checks_dir=checks_dir,
        scratch_dir=running.scratch_dir,
        check_in=lambda work: running.check_in(checks_dir, work),
        ledger=FileLedger(folder / "ledger.jsonl"),
        clock=SystemClock(),
        ids=ids,
        code_revision="measured",
    )
    models = chat.recorded()[0]
    client = GivesWay(models.clients[model], os.environ["LAMPLIGHTER_MEASURE_URL"])
    started = time.monotonic()
    try:
        found = await drafted_for(client, job, tools, planting)
        seconds = round(time.monotonic() - started, 1)
        ref = found.ref
        says = (
            {}
            if ref is None
            else {
                run.name: await judged(run, ref, planting)
                for run in (*made.fine, made.idle, *made.wrong)
            }
        )
    finally:
        await worlds.close()
        await models.close()
        chat.stores.close()
    return {
        "job": made.id,
        "says": says,
        "sent_back": found.problems,
        "seconds": seconds,
        "drafted": None if found.drafted is None else dataclasses.asdict(found.drafted),
    }


def show(rows: Sequence[dict[str, object]], jobs: Sequence[CheckedJob]) -> None:
    """Print the numbers the rule asks for, and each run a check got wrong."""
    by_id = {job.id: job for job in jobs}
    checks = fine = none_fine = idle = wrong = fine_of = wrong_of = 0
    for row in rows:
        job = by_id[str(row["job"])]
        says = dict(json.loads(json.dumps(row["says"])))
        if not says:
            print(f"{job.id}: no check: {row['sent_back']}")
            continue
        checks += 1
        passed = [run.name for run in job.fine if says[run.name][0] == "pass"]
        fine, fine_of = fine + len(passed), fine_of + len(job.fine)
        none_fine += not passed
        idle += says[job.idle.name][0] == "fail"
        wrong += sum(says[run.name][0] == "fail" for run in job.wrong)
        wrong_of += len(job.wrong)
        for run in job.fine:
            if run.name not in passed:
                print(f"{job.id}: fine run {run.name}: {says[run.name]}")
        for run in (job.idle, *job.wrong):
            if says[run.name][0] != "fail":
                print(f"{job.id}: wrong run {run.name}: {says[run.name]}")
    seconds = sorted(float(str(row["seconds"])) for row in rows)
    print(f"checks: {checks} of {len(rows)} drafts")
    print(f"fine runs passed: {fine} of {fine_of}")
    print(f"checks that no fine run passes: {none_fine}")
    print(f"runs that did nothing, failed: {idle} of {checks}")
    print(f"other wrong runs failed: {wrong} of {wrong_of}")
    sent_back = [len(list(json.loads(json.dumps(row["sent_back"])))) for row in rows]
    print(f"sent back: {sum(times > 0 for times in sent_back)}")
    still = sum(times == MOST_DRAFTS for times in sent_back)
    print(f"still wrong on their own cases: {still}")
    print(f"seconds, the middle draft: {seconds[len(seconds) // 2]}")


@pytest.mark.live_local
def test_a_check_a_model_on_this_mac_drafts_is_right_about_real_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    chosen = os.environ["LAMPLIGHTER_MEASURE_SET"]
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "1"))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    jobs = [job for _ in range(attempts) for job in SETS[chosen]]
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-checks-{chosen}.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    # A measurement that was stopped goes on after its last draft.
    for number, job in enumerate(jobs[len(lines) :], start=len(lines)):
        if time.monotonic() > until:
            break
        place = tmp_path / str(number)
        place.mkdir()
        rows.append(asyncio.run(one_draft(place, model, job)))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    print(f"{len(rows)} of {len(jobs)} drafts")
    show(rows, SETS[chosen])
