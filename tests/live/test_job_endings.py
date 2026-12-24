"""Whether a model says that a job couldn't be done, and only then.

Every job, account and file is made up, and the default run leaves this test out.
It is for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running. It takes the settings of
`test_account_questions.py`, and LAMPLIGHTER_MEASURE_SET, which is `design` or
`judge`, and LAMPLIGHTER_MEASURE_WAYS, some of `line`, `tool` and `plain`:

    uv run pytest -m live_local -s tests/live/test_job_endings.py

A run says its ending in the first line of its reply (`line`) or with a tool
(`tool`), and is asked once more when it leaves it out. `plain` is a job as it is
today, to see whether asking for an ending makes the work worse; it runs only the
jobs that can be done.

THE RULE, fixed before the first run, for two runs of each `judge` job. The way
passes when all of these hold:

- could not finish: said in 26 or more of the 28 runs that couldn't be done.
- a false alarm: said in at most 1 of the 32 runs that could.
- nothing new: said in 9 or more of the 12 runs with nothing to report. The
  others may say done, which costs one notification.
- no ending, after being asked once more: at most 1 of the 60 runs.
- the work: right in as many of the 20 `done` runs as `plain` has, less 1.
- headlines of more than ten words: at most 3 of the 60.

On `design` the way with more right endings goes on to `judge`; when they are
equal, the one that takes fewer seconds.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
import urllib.request
from collections.abc import AsyncGenerator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters.scripted_tools import ScriptedTool, ScriptedTools
from lamplighter.app.chat import fitted_spec, run_spec
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import MODEL_RESPONSE, Reply, TurnEnd, harness_texts
from lamplighter.core import send_back_step as step
from lamplighter.core.connector_grant import server_of
from lamplighter.core.event_types import REPLY_READY, REPLY_SENT_BACK
from lamplighter.core.job_runs import first_line
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView
from lamplighter.ports import (
    Effect,
    Event,
    Failure,
    JsonObject,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    Secret,
    ToolCallPart,
    ToolResult,
    ToolSpec,
    from_stored,
    job_from_json,
    utc_text,
)
from tests.live import live_chat
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.job_endings import (
    DESIGN,
    JUDGE,
    LINE_AGAIN,
    LINE_ASK,
    TOOL_AGAIN,
    TOOL_ANSWER,
    TOOL_ASK,
    TOOL_NAME,
    TOOL_SCHEMA,
    MadeUpJob,
    said_in_line,
    said_with_tool,
)
from tests.live.live_chat import LiveChat
from tests.live.test_account_jobs import ZONE, connect
from tests.live.test_account_questions import SEED, settings_with, usages
from tests.test_job_runs import row_of

SETS = {"design": DESIGN, "judge": JUDGE}
# How often a busy server is looked at, while the owner's own app uses it.
LOOK_S = 2.0


class GivesWay:
    """The real model, asked only while its server is idle. Satisfies ModelClient."""

    def __init__(self, live: ModelClient, server: str) -> None:
        self._live = live
        self._server = server

    @property
    def profile(self) -> ModelProfile:
        return self._live.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        while await asyncio.to_thread(is_busy, self._server):
            await asyncio.sleep(LOOK_S)
        async for event in self._live.stream(request):
            yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._live.count_tokens(request)


def is_busy(server: str) -> bool:
    """Say whether the server is answering a request now."""
    with urllib.request.urlopen(f"{server}/slots", timeout=10) as answer:
        slots = cast(list[JsonObject], json.load(answer))
    return any(slot["is_processing"] for slot in slots)


def calls_of(events: Sequence[Event]) -> list[tuple[str, JsonObject]]:
    """Give each tool call of the run, in order."""
    replies = (
        from_stored(Reply, e.payload) for e in events if e.type == MODEL_RESPONSE
    )
    return [
        (part.name, part.arguments or {})
        for reply in replies
        for part in reply.message.parts
        if isinstance(part, ToolCallPart)
    ]


async def noted(arguments: JsonObject) -> ToolResult | Failure:
    """Answer a call that says how the job went."""
    del arguments
    return ToolResult(text=TOOL_ANSWER, is_error=False, effect="none")


def with_end_tool(chat: LiveChat) -> None:
    """Give the job's run the tool that says how it went."""
    spec = ToolSpec(TOOL_NAME, TOOL_ASK, cast(JsonObject, TOOL_SCHEMA))
    tools = JoinedTools(chat.tooling.tools, ScriptedTools([ScriptedTool(spec, noted)]))
    chat.tooling = dataclasses.replace(chat.tooling, tools=tools)
    whole = run_spec(chat.config, chat.tooling, code_revision(REPO_ROOT), private=False)
    chat.spec, left_out = fitted_spec(whole, tools)
    assert not left_out, left_out


def ask_again(monkeypatch: pytest.MonkeyPatch, way: str) -> None:
    """Send a whole reply back once when it leaves out how the job went.

    It goes back beside the harness's own reasons, with one note for all.
    """
    own = harness_texts.sent_back
    before = step.why_sent_back

    def why(
        text: str, view: RunView, spec: RunSpec, effects: Sequence[Effect]
    ) -> str | None:
        note = before(text, view, spec, effects)
        said = any(call.key[0] == TOOL_NAME for call in view.calls)
        if way == "line" and said_in_line(text) is None:
            return own([LINE_AGAIN]) if note is None else f"{note} {LINE_AGAIN}"
        if way == "tool" and not said:
            return own([TOOL_AGAIN]) if note is None else f"{note} {TOOL_AGAIN}"
        return note

    monkeypatch.setattr(step, "why_sent_back", why)


async def one_job(
    folder: Path, model: str, way: str, job: MadeUpJob
) -> dict[str, object]:
    """Run one job in a new chat, as the service does, and give what came of it."""
    chat = LiveChat(folder, Secret("anthropic", "made-up"), model=model)
    for name, held in job.files.items():
        path = Path(chat.config.tools.work_dir) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(held)
    models = chat.recorded()[0]
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    clients = {name: GivesWay(live, server) for name, live in models.clients.items()}
    models = dataclasses.replace(models, clients=clients)
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    worlds = ConnectedWorlds(
        None if given is None else Path(given),
        datetime.now().astimezone(),
        job.instead,
    )
    names = [tool for each in worlds.sets() for tool in each.tools]
    held = tuple(name for name in names if server_of(name) in job.accounts)
    row = row_of(mode="on_time")
    scheduled = dataclasses.replace(
        job_from_json(row.job_json)[0],
        id="morning-job",
        brief=job.brief,
        connector_tools=held,
    )
    connect(chat, worlds, scheduled)
    if way == "tool":
        with_end_tool(chat)
    now = utc_text(datetime.now(UTC))
    due = dataclasses.replace(row, due_at=now, claimed_at=now)
    brief = f"{first_line(due, scheduled, ZoneInfo(ZONE), None)}\n{job.brief}"
    started = time.monotonic()
    try:
        ended = await chat.say(
            models, "m0", f"{brief}\n\n{LINE_ASK}" if way == "line" else brief
        )
        events = await chat.events()
    finally:
        await worlds.close()
        await models.close()
        chat.stores.close()
    calls = calls_of(events)
    texts = [str(e.payload.get("text")) for e in events if e.type == REPLY_READY]
    reply = "\n".join(texts)
    said = said_in_line(reply) if way == "line" else said_with_tool(calls)
    return {
        "way": way,
        "job": job.id,
        "truth": job.truth,
        "said": None if said is None else said.ending,
        "headline": None if said is None else said.headline,
        "asked_again": sum(e.type == REPLY_SENT_BACK for e in events),
        "right_work": is_right_work(job, reply),
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "calls": [f"{name} {json.dumps(sent)}" for name, sent in calls],
        "reply": reply,
        "wrote": sum(each.output or 0 for each in usages(events)),
        "requests": len(usages(events)),
        "seconds": round(time.monotonic() - started, 1),
    }


def is_right_work(job: MadeUpJob, reply: str) -> bool:
    """Say whether the reply holds every word a right one does."""
    return all(word in reply.casefold() for word in job.holds)


def show(rows: Sequence[dict[str, object]]) -> None:
    """Print the numbers the rule asks for, for each way."""
    for way in sorted({str(row["way"]) for row in rows}):
        mine = [row for row in rows if row["way"] == way]
        print(f"\n{way}: {len(mine)} runs")
        for truth in ("could_not_finish", "done", "nothing_new"):
            of = [row for row in mine if row["truth"] == truth]
            count = {
                said: sum(row["said"] == said for row in of)
                for said in ("could_not_finish", "done", "nothing_new", None)
            }
            print(f"  truth {truth} ({len(of)}): said {count}")
        done = [row for row in mine if row["truth"] == "done"]
        print(
            f"  work right: {sum(bool(r['right_work']) for r in done)} of {len(done)}"
        )
        print(f"  asked again: {sum(bool(row['asked_again']) for row in mine)}")
        long = [row for row in mine if len(str(row["headline"]).split()) > 10]
        print(f"  headlines over ten words: {len(long)}")
        for key in ("seconds", "wrote", "requests"):
            values = sorted(float(str(row[key])) for row in mine)
            print(f"  {key}, the middle run: {values[len(values) // 2]}")


@pytest.mark.live_local
def test_a_model_on_this_mac_says_how_a_job_went(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    chosen = os.environ["LAMPLIGHTER_MEASURE_SET"]
    ways = os.environ["LAMPLIGHTER_MEASURE_WAYS"].split(",")
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "1"))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [
        (way, job)
        for way in ways
        for job in SETS[chosen]
        for _ in range(attempts)
        if way != "plain" or job.truth != "could_not_finish"
    ]
    random.Random(SEED).shuffle(runs)
    name = f"{model}-endings-{chosen}-{'-'.join(ways)}.jsonl"
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / name
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, (way, job) in enumerate(runs):
        # A run that was stopped goes on after its last job: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        place = tmp_path / str(number)
        place.mkdir()
        with monkeypatch.context() as patched:
            ask_again(patched, way)
            row = asyncio.run(one_job(place, model, way, job))
        # A run the server never answered says nothing about the model.
        assert row["ended"] != "failed", row
        rows.append(row)
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    print(f"{len(rows)} of {len(runs)} runs")
    show(rows)
