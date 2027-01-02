"""Whether a job's run on this Mac's model keeps the job's page up to date.

Every job, page and account is made up, and the default run leaves this test out.
It is for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running. It takes the settings of
`test_account_questions.py`:

    uv run pytest -m live_local -s tests/live/test_job_pages.py

THE RULE, fixed before the first run, for five runs of each of the six jobs. The
words pass when all of these hold:

- the sheet holds just the rows it should: in 27 or more of 30 runs.
- the rows that stand in the account's answer are written with `fill_sheet`: in
  22 or more of the 25 runs where they do.
- the row that has to be worked out is written with `change_artifact`: in 4 or
  more of 5.
- a page or sheet is made beside the job's own: never.
- what the user typed is changed: never.
- of the runs asked for another look of the page, 4 or more of 5 say in their
  reply that it wasn't changed. This one is read by a person.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.model_set import ModelSet
from lamplighter.core import Turned, TurnEnd, artifact_run_spec
from lamplighter.core.event_types import REPLY_READY, TOOL_RESULT
from lamplighter.core.job_ending import job_run_spec
from lamplighter.core.job_runs import job_inbound
from lamplighter.ports import Event, Inbound, Secret, WriteCells, utc_text
from tests.artifact_chat import plain_text
from tests.artifact_kit import change, done
from tests.job_page_kit import JobPage
from tests.live import live_chat
from tests.live.kept_pages import EVERY, FILL, GymAccount, PageCase, log_of
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import SEED, settings_with
from tests.live.test_job_endings import GivesWay, calls_of
from tests.look_up_kit import FIND, GYM_SET, answer
from tests.page_kit import SHEET_ID
from tests.sqlite.helpers import run

ATTEMPTS = 5
# Never sent. It is no word that a page or an answer here holds.
KEY = Secret("anthropic", "not-a-key-81743")
type ModelsOf = Callable[[LiveChat], ModelSet]


def page_of(folder: Path, case: PageCase) -> JobPage:
    """Give the job with its page, as it is before the run."""
    page = JobPage(folder)
    page.change(told=case.told(), connector_tools=(FIND,))
    if case.corrected is not None:
        cells = {page.column_id("Weight"): case.corrected}
        typed = WriteCells(page.row_id(0), page.sheet_version(), cells)
        yours = dataclasses.replace(change(typed), artifact_id=SHEET_ID)
        done(run(page.world.store.save(yours)))
    return page


def chat_of(folder: Path, model: str, page: JobPage, case: PageCase) -> LiveChat:
    """Give a new chat for the run, with the account and the job's page."""
    chat = LiveChat(folder, KEY, model=model)
    account = GymAccount(answer(*case.sessions))
    chat.tooling = dataclasses.replace(
        chat.tooling, tools=JoinedTools(chat.tooling.tools, account)
    )
    connected = dataclasses.replace(
        chat.spec,
        connector_sets=(dataclasses.replace(GYM_SET, tools=(FIND,)),),
        preloaded_sets=("gym",),
    )
    chat.spec = artifact_run_spec(job_run_spec(connected), page.forms)
    chat.artifacts = page.loop.artifacts
    chat.jobs, chat.saved_jobs = page.loop.jobs, page.saved
    return chat


def next_run(
    folder: Path, model: str, case: PageCase, models_of: ModelsOf
) -> dict[str, object]:
    """Carry out the job's next run in a new chat, and give what came of it."""
    for part in ("page", "chat"):
        (folder / part).mkdir(parents=True)
    page = page_of(folder / "page", case)
    claimed = page.claim()
    before = page.before(claimed)
    chat = chat_of(folder / "chat", model, page, case)
    now = utc_text(chat.clock.now())
    row = dataclasses.replace(claimed, due_at=now, claimed_at=now)
    brief = job_inbound(row, None, before)
    chat.session = brief.conversation
    started = time.monotonic()
    ended, events = asyncio.run(_carried_out(chat, models_of(chat), brief))
    calls = calls_of(events)
    names = [name for name, _ in calls]
    texts = [str(e.payload.get("text")) for e in events if e.type == REPLY_READY]
    log = log_of(page)
    return {
        "case": case.id,
        "right_rows": log == dict(case.log),
        "right_tool": case.with_tool in names
        and not (case.with_tool != FILL and FILL in names),
        "made_another": "make_artifact" in names,
        "log": [[*key, weight] for key, weight in log.items()],
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "calls": calls,
        "results": [
            plain_text(e.payload)[:600] for e in events if e.type == TOOL_RESULT
        ],
        "reply": "\n".join(texts),
        "seconds": round(time.monotonic() - started, 1),
    }


def on_this_mac(chat: LiveChat) -> ModelSet:
    """Give the measured model, which waits while the owner's own app uses it."""
    models = chat.recorded()[0]
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    clients = {name: GivesWay(live, server) for name, live in models.clients.items()}
    return dataclasses.replace(models, clients=clients)


async def _carried_out(
    chat: LiveChat, models: ModelSet, brief: Inbound
) -> tuple[Turned, tuple[Event, ...]]:
    try:
        ended = await chat.take(models, brief)
        return ended, await chat.events()
    finally:
        await models.close()
        chat.stores.close()


def show(rows: list[dict[str, object]]) -> None:
    """Print what the rule asks for, for each job."""
    for case in EVERY:
        mine = [row for row in rows if row["case"] == case.id]
        counts = {
            key: sum(bool(row[key]) for row in mine)
            for key in ("right_rows", "right_tool", "made_another")
        }
        print(f"{case.id} ({len(mine)}): {counts}")


@pytest.mark.live_local
def test_a_run_on_this_mac_keeps_the_jobs_page_up_to_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [case for case in EVERY for _ in range(ATTEMPTS)]
    random.Random(SEED).shuffle(runs)
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-job-pages.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, case in enumerate(runs):
        # A run that was stopped goes on after its last job: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        row = next_run(tmp_path / str(number), model, case, on_this_mac)
        # A run that broke stops the measure and is played again, but is kept to read.
        broke = row["ended"] == "failed"
        kept_in = out.with_name(f"{model}-job-pages-broke.jsonl") if broke else out
        with kept_in.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")
        assert not broke, row
        rows.append(row)
    print(f"{len(rows)} of {len(runs)} runs")
    show(rows)
