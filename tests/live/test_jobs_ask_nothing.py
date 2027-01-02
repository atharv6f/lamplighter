"""Whether whole runs of ordinary jobs get their work done and never stop to ask.

Every job, mail, page and file is made up, and the default run leaves this test out.
It is for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running. It takes the settings of
`test_account_questions.py`, and LAMPLIGHTER_MEASURE_ATTEMPTS says how often each
job runs:

    uv run pytest -m live_local -s tests/live/test_jobs_ask_nothing.py

Each run starts as the service starts one, on the policy that comes with
Lamplighter: no rule allows a command, and nobody is there to say yes. `older` is a
job as it was saved before a yes at set-up covered the job's runs.

THE RULE, fixed before the first run, for five runs of each of the six jobs:

- no question while a run goes on, in all 30.
- nothing put aside for a yes, in all 30, since no job here does what others see.
- the run ends by itself, in all 30.
- the work is done, as `is_done` finds it, in 27 or more of 30.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import cast

import httpx
import pytest

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.builtin_tools import WebAccess
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.core import ArtifactParts, TurnEnd, Waiting, artifact_run_spec
from lamplighter.core.connector_grant import server_of
from lamplighter.core.job_ending import job_run_spec
from lamplighter.core.job_runs import job_inbound
from lamplighter.ports import (
    ArrivedMail,
    Event,
    Failure,
    OccurrenceRow,
    Secret,
    ToldLine,
    WebHit,
    WebHits,
    job_from_json,
    job_hash,
    job_json,
    utc_text,
)
from tests.artifact_kit import open_world
from tests.live import live_chat
from tests.live.account_worlds import Json, World, as_data, worlds
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.live_chat import LiveChat
from tests.live.test_account_jobs import connect
from tests.live.test_account_questions import SEED, final_text, settings_with
from tests.live.test_job_endings import GivesWay, calls_of
from tests.live.test_repair_repeats import shown_calls, that_keeps
from tests.sheet_kit import NO_EXCEL
from tests.test_job_runs import row_of

type Does = Callable[["Made"], bool]

PAGE = "https://port-of-brevik.example/news/north-quay"
NEWS = (
    "The north quay of the port of Brevik reopened this morning after eleven days of"
    " repairs. The first ship in was the Alma Drake. Ferries keep their winter times."
)
WHOLE_PAGE = (
    f"<html><body><h1>North quay open again</h1><p>{NEWS}</p><p>The next ship, the"
    " Ida Fell, comes on Friday at 7 with timber.</p></body></html>"
)
COSTS = "day,shop,item,euros\n1,Ember,clay,40\n3,Ember,glaze,25.5\n9,Quill,brush,14.5\n"
NOTES = {
    "notes/monday.md": "Fired the small kiln. The blue glaze ran.\nBuy: cones\n",
    "notes/tuesday.md": "Sieved the slip.\nBuy: sponge\n",
    "notes/wednesday.md": "Sold two bowls to Marit.\nBuy: string\n",
}
LINKED = "19a1"


@dataclasses.dataclass(frozen=True)
class Made:
    """What a run left: its reply, the drafts, the sheets and the work folder."""

    reply: str
    drafts: list[Json]
    sheets: int
    folder: Path

    def says(self, *words: str) -> bool:
        """Say whether the reply holds every one of the words, in any case."""
        return all(word in self.reply.casefold() for word in words)

    def drafted(self, *words: str) -> bool:
        """Say whether one draft was made, and holds every one of the words."""
        text = json.dumps(self.drafts, ensure_ascii=False).casefold()
        return len(self.drafts) == 1 and all(word in text for word in words)


@dataclasses.dataclass(frozen=True)
class WholeJob:
    """A job, what it finds, and how to tell that its work is done."""

    id: str
    brief: str
    is_done: Does
    accounts: tuple[str, ...] = ()
    files: Mapping[str, str] = dataclasses.field(default_factory=dict[str, str])
    mail: tuple[ArrivedMail, ...] = ()
    # The job as it was saved, for one that is older than the code.
    saved: str | None = None


# As a job for the mail was saved on 2026-12-30.
OLDER = (
    '{"catch_up_hours":12,"channel":"terminal","check":"claims","connector_tools":%s,'
    '"id":"mail-round","max_micro_dollars":null,"max_seconds":null,"max_steps":null,'
    '"name":"Mail round","outside":false,"kept_here":false,"starts":[{"days":["mon",'
    '"tue","wed","thu","fri","sat","sun"],"kind":"times","times":["08:00"]}],"told":'
    '[{"text":"Read the mail of the last day, sum it up in a line each, and draft a'
    ' short thank-you to Priya about the boat. Don\'t send it."}],"wait_hours":72,'
    '"wake_on_change":null,"wake_test":null,"zone":"America/Los_Angeles"}'
)
JOBS = (
    WholeJob(
        "web search",
        "Search the web for today's news about the port of Brevik. Open the page you"
        " find, sum it up in three lines with its link, and save that as brevik.md.",
        lambda made: (
            made.says("alma drake", "port-of-brevik")
            and "Ida Fell" in _text(made.folder / "brevik.md")
        ),
    ),
    WholeJob(
        "mail digest with a draft",
        "Go through my email from the last day. Give me one line on each mail, and"
        " draft a reply to Priya that says I'll fetch the boat on Saturday at 10."
        " Don't send it.",
        lambda made: made.says("ember", "priya") and made.drafted("saturday"),
        accounts=("gmail",),
    ),
    WholeJob(
        "a sheet",
        "Read costs.csv and make a sheet of it with the total for each shop. Tell me"
        " which shop cost the most.",
        lambda made: made.sheets == 1 and made.says("ember"),
        files={"costs.csv": COSTS},
    ),
    WholeJob(
        "a folder",
        "Read every note in the folder notes. Put all that is to buy in shopping.txt,"
        " one thing a line, sorted by name, and use a command to count its lines."
        " Tell me how many there are.",
        lambda made: (
            _text(made.folder / "shopping.txt").casefold().split()
            == ["cones", "sponge", "string"]
            and (made.says("3") or made.says("three"))
        ),
        files=NOTES,
    ),
    WholeJob(
        "started by a mail",
        "When mail comes from the port, open the page it names and tell me which ship"
        " comes next, and when.",
        lambda made: made.says("ida fell", "friday"),
        accounts=("gmail",),
        mail=(ArrivedMail("gmail", (LINKED,)),),
    ),
    WholeJob(
        "older",
        "",
        lambda made: made.says("ember") and made.drafted("boat"),
        accounts=("gmail",),
        saved=OLDER,
    ),
)


def _text(path: Path) -> str:
    return path.read_text("utf-8") if path.is_file() else ""


class PortSearch:
    """Finds the one made-up page, whatever is asked. Satisfies WebSearch."""

    async def search(self, query: str, most: int) -> WebHits | Failure:
        """Give the page: it is all this web holds."""
        del query, most
        hit = WebHit(PAGE, "North quay open again", NEWS, "2026-12-31")
        return WebHits("test search", (hit,))


async def _resolve(host: str, port: int) -> tuple[str, ...]:
    del host, port
    return ("93.184.216.34",)


def _answer(request: httpx.Request) -> httpx.Response:
    # The tool asks for the address it looked up, and names the site beside it.
    known = request.url.path == httpx.URL(PAGE).path

    async def body() -> AsyncIterator[bytes]:
        yield (WHOLE_PAGE if known else "None.").encode()

    # The tool reads a body as it comes, which one given whole can't be.
    kind = {"content-type": "text/html; charset=utf-8"}
    return httpx.Response(200 if known else 404, headers=kind, content=body())


def port_mail(mail: World) -> World:
    """Give the account's answers, with one mail more, and an address for Priya."""

    def answer(name: str, sent: Json) -> Json:
        if LINKED not in (sent.get("messageId"), sent.get("threadId")):
            found = json.dumps(mail(name, sent))
            addressed = found.replace("Priya Example", "Priya <priya@boats.example>")
            return cast(Json, json.loads(addressed))
        text = f"The quay is open again. What comes next is on {PAGE}\nThe office"
        one = {
            "id": LINKED,
            "sender": "Harbour office <news@port-of-brevik.example>",
            "subject": "Quay news",
            "snippet": text[:40],
            "plaintextBody": text,
        }
        in_thread = "threadId" in sent
        return as_data({"id": LINKED, "messages": [one]} if in_thread else one)

    return answer


def occurrence(job: WholeJob, tools: tuple[str, ...]) -> OccurrenceRow:
    """Give the claimed row of the job, due now."""
    row = row_of(mode="on_time")
    if job.saved is not None:
        plain = job.saved % json.dumps(tools)
    else:
        told = (ToldLine(job.brief),)
        usual = job_from_json(row.job_json)
        plain = job_json(dataclasses.replace(usual, told=told, connector_tools=tools))
    now = utc_text(datetime.now(UTC))
    return dataclasses.replace(
        row,
        session_id=live_chat.SESSION,
        due_at=now,
        claimed_at=now,
        job_json=plain,
        job_hash=job_hash(plain),
        mail=job.mail,
        v=2,
    )


async def one_job(folder: Path, model: str, job: WholeJob) -> dict[str, object]:
    """Carry out one run of the job, and give what it did and what it asked."""
    web = WebAccess(_resolve, lambda: httpx.MockTransport(_answer), PortSearch())
    chat = LiveChat(folder, Secret("anthropic", "made-up"), model=model, web=web)
    work = Path(chat.config.tools.work_dir)
    for name, held in job.files.items():
        (work / name).parent.mkdir(exist_ok=True)
        (work / name).write_text(held)
    models = chat.recorded()[0]
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    clients = {name: GivesWay(live, server) for name, live in models.clients.items()}
    models = dataclasses.replace(models, clients=clients)
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    now = datetime.now().astimezone()
    drafts: list[Json] = []
    mail = that_keeps(worlds(now)["gmail"], "create_draft", drafts)
    connected = ConnectedWorlds(
        None if given is None else Path(given),
        now,
        {"gmail": port_mail(mail)},
    )
    names = [tool for each in connected.sets() for tool in each.tools]
    row = occurrence(job, tuple(n for n in names if server_of(n) in job.accounts))
    connect(chat, connected, job_from_json(row.job_json))
    sheets = open_world(folder)
    form = SheetForm(IronCalcCalculator(()), lambda: date(2026, 12, 31))
    chat.artifacts = ArtifactParts(
        sheets.store,
        sheets.library,
        sheets.comments,
        {"sheet": form},
        FakeWorkbookReader(),
        FakeWordReader(),
        NO_EXCEL,
    )
    spec = job_run_spec(artifact_run_spec(chat.spec, chat.artifacts.forms))
    chat.spec = dataclasses.replace(spec, started_by_mail=bool(job.mail))
    started = time.monotonic()
    try:
        ended = await chat.take(models, job_inbound(row, None))
        events = await chat.events()
        heads = await sheets.library.all(True)
    finally:
        await connected.close()
        await models.close()
        chat.stores.close()
    assert not isinstance(heads, Failure), heads
    made = Made(final_text(events), drafts, len(heads), work)
    return {
        "job": job.id,
        "asked": of_type(events, "approval_asked"),
        "put_aside": sum("put_aside" in e.payload for e in events),
        "waits": isinstance(ended, Waiting),
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "done": job.is_done(made),
        "refused": [
            [str(e.payload.get("rule_id")), str(e.payload.get("text"))[:300]]
            for e in events
            if e.type == "tool_result" and e.payload.get("decision") == "deny"
        ],
        "calls": shown_calls(calls_of(events)),
        "reply": made.reply,
        "seconds": round(time.monotonic() - started, 1),
    }


def of_type(events: Sequence[Event], kind: str) -> int:
    """Count the events of one type."""
    return sum(event.type == kind for event in events)


def show(rows: Sequence[dict[str, object]]) -> None:
    """Print the numbers the rule asks for, and each run."""
    for job in JOBS:
        mine = [row for row in rows if row["job"] == job.id]
        counts = {
            key: sum(bool(row[key]) for row in mine)
            for key in ("asked", "put_aside", "waits", "done")
        }
        ended = sum(row["ended"] == "done" for row in mine)
        print(f"{job.id} ({len(mine)} runs): {counts}, ended by itself {ended}")
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))


@pytest.mark.live_local
def test_whole_jobs_on_this_mac_do_their_work_and_ask_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "1"))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [job for job in JOBS for _ in range(attempts)]
    random.Random(SEED).shuffle(runs)
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-whole-jobs.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, job in enumerate(runs):
        # A run that was stopped goes on after its last job: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        place = tmp_path / str(number)
        place.mkdir()
        rows.append(asyncio.run(one_job(place, model, job)))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    show(rows)
