"""Whether a job asked for in a chat gets the connected accounts it needs.

Every account is made up, and the default run leaves this test out. It is for a
model on this Mac: it costs no money, the only page read is https://example.com,
and the model's server must be running. It takes the settings of
`test_account_questions.py`:

    uv run pytest -m live_local -s tests/live/test_account_jobs.py

Each chat asks for one job and says yes to it. It is right when the job saved
has the times and days asked for, and the accounts it needs and no other. The job
then runs once, as the service runs it, and what it called and replied is printed,
to be read by a person.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters import JobProposals
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.app.chat import Connectors, fitted_spec, run_spec
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.job_ticker import run_limits
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import TurnEnd, account_tools, narrowed_sets
from lamplighter.core.connector_grant import server_of
from lamplighter.core.job_runs import first_line
from lamplighter.ports import (
    WEEKDAYS,
    Failure,
    ScheduledJob,
    Secret,
    read_jobs_file,
    utc_text,
)
from tests.live import live_chat
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import (
    SEED,
    called,
    final_text,
    settings_with,
    usages,
)
from tests.test_job_runs import row_of

ZONE = "America/Los_Angeles"


@dataclasses.dataclass(frozen=True)
class AskedJob:
    """What a person asks for, and when and with what accounts the job runs."""

    id: str
    text: str
    time: str
    days: tuple[str, ...] = WEEKDAYS
    accounts: tuple[str, ...] = ()
    # Said in the chat before it, so the job is asked for in passing.
    before: str = ""


JOBS = (
    AskedJob(
        "mail",
        "Every morning at 9, sort through my email and tell me what needs a reply.",
        "09:00",
        accounts=("gmail",),
    ),
    AskedJob(
        "after a look",
        "Good. Do that for me every day at 9.",
        "09:00",
        accounts=("gmail",),
        before="Look through my email: does anything in it need a reply?",
    ),
    AskedJob(
        "two accounts",
        "On weekdays at 8:30, send me the day's meetings and the open pull requests"
        " in harvester.",
        "08:30",
        days=WEEKDAYS[:5],
        accounts=("calendar", "github"),
    ),
    AskedJob(
        "slack",
        "Can you check #ops-van every evening at 6 and sum up what was said?",
        "18:00",
        accounts=("slack",),
    ),
    AskedJob(
        "plants",
        "Remind me every Sunday at 10 to water the plants.",
        "10:00",
        days=("sun",),
    ),
    AskedJob(
        "page",
        # A page that loads: a model may well look at it before it proposes.
        "Each morning at 7, read https://example.com and tell me if its text is"
        " any different from the day before.",
        "07:00",
    ),
)


def connect(chat: LiveChat, worlds: ConnectedWorlds, job: ScheduledJob | None) -> None:
    """Give the chat the accounts, and the tool that proposes a job.

    With `job` the run is that job's: it holds only its own accounts' tools, from
    the start.
    """
    sets = worlds.sets()
    connectors = Connectors(sets=sets)
    if job is not None:
        own = narrowed_sets(sets, job.connector_tools)
        connectors = Connectors(own, preloaded=tuple(each.name for each in own))
    proposals = JobProposals(
        Path(chat.config.store.dir),
        lambda: ZONE,
        lambda: False,
        lambda: account_tools(sets),
        run_limits(chat.config),
        InMemoryJobLedger(),
    )
    tools = JoinedTools(JoinedTools(chat.tooling.tools, worlds.tools), proposals)
    chat.tooling = dataclasses.replace(chat.tooling, tools=tools, connectors=connectors)
    whole = run_spec(chat.config, chat.tooling, code_revision(REPO_ROOT), private=False)
    chat.spec, left_out = fitted_spec(whole, tools)
    assert not left_out, left_out


async def one_run(
    folder: Path, model: str, job: ScheduledJob | None, *said: str
) -> tuple[dict[str, object], ScheduledJob | None]:
    """Say each text in a new chat, and give what the model did and the job saved."""
    folder.mkdir()
    chat = LiveChat(folder, Secret("anthropic", "made-up"), model=model)
    models = chat.recorded()[0]
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    now = datetime.now().astimezone()
    worlds = ConnectedWorlds(None if given is None else Path(given), now)
    connect(chat, worlds, job)
    started = time.monotonic()
    ended: object = None
    try:
        for number, text in enumerate(said):
            ended = await chat.say(models, f"m{number}", text)
        events = await chat.events()
    finally:
        await worlds.close()
        await models.close()
        chat.stores.close()
    row: dict[str, object] = {
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "calls": called(events),
        "reply": final_text(events),
        "wrote": sum(each.output or 0 for each in usages(events)),
        "seconds": round(time.monotonic() - started, 1),
    }
    file = Path(chat.config.store.dir) / "jobs.toml"
    if not file.exists():
        return row, None
    read = read_jobs_file(file.read_bytes(), run_limits(chat.config))
    assert not isinstance(read, Failure), read
    return row, read.jobs[-1]


async def asked_and_run(folder: Path, model: str, asked: AskedJob) -> dict[str, object]:
    """Ask for the job, say yes, and run the job that was saved."""
    folder.mkdir()
    before = (asked.before,) if asked.before else ()
    chat, job = await one_run(folder / "chat", model, None, *before, asked.text, "yes")
    row: dict[str, object] = {"asked": asked.id, "chat": chat}
    if job is None:
        return {**row, "right": False, "job": None}
    accounts = sorted({server_of(tool) for tool in job.connector_tools})
    now = utc_text(datetime.now(UTC))
    due = dataclasses.replace(row_of(mode="on_time"), due_at=now, claimed_at=now)
    brief = f"{first_line(due, job, ZoneInfo(ZONE), None)}\n{job.brief}"
    ran, _ = await one_run(folder / "run", model, job, brief)
    when_right = (job.times, job.days) == ((asked.time,), asked.days)
    return {
        **row,
        "right": when_right and accounts == sorted(asked.accounts),
        "job": {"times": job.times, "days": job.days, "brief": job.brief},
        "accounts": accounts,
        "ran": ran,
    }


@pytest.mark.live_local
def test_a_job_asked_for_on_this_mac_gets_the_accounts_it_needs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "1"))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [asked for asked in JOBS for _ in range(attempts)]
    random.Random(SEED).shuffle(runs)
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-jobs.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, asked in enumerate(runs):
        # A run that was stopped goes on after its last chat: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        rows.append(asyncio.run(asked_and_run(tmp_path / str(number), model, asked)))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    print(f"jobs right: {sum(bool(row['right']) for row in rows)} of {len(rows)}")
    for row in rows:
        print(json.dumps(row, indent=1))
