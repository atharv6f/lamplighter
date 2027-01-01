"""Whether a model on this Mac gives the right number about your own use of it.

Everything is made up. It costs no money, nothing leaves the Mac, and the
model's server must be running. LAMPLIGHTER_MEASURE_OUT names a folder that
exists, LAMPLIGHTER_MEASURE_MODEL is `local`, LAMPLIGHTER_MEASURE_URL is the
address of its server, and LAMPLIGHTER_MEASURE_MINUTES is how long it may run:

    uv run pytest -m live_local -s tests/live/test_use_questions.py

Each question is asked twice, each time in a new chat on a new store. An answer
is right when it holds what the made-up month's own facts say. The words of the
tool are good enough when nine answers in ten are right and at most one in 25
gives a wrong number as if it were right. An answer the checks call wrong is
read by hand, since a right one may be said in words the checks don't know.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters import SystemClock
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.look_at_use import LookAtUse
from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.link.use_tally import OwnUse
from lamplighter.ports import EventLog, FolderRow, FolderStore, Secret
from tests.job_tools_kit import JobsBench
from tests.link.use_log import ReadOnlyLog
from tests.live import live_chat
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import called, final_text, settings_with
from tests.live.test_job_endings import GivesWay
from tests.use_month import JOBS, Month
from tests.use_questions import QUESTIONS, Asked, Truth

# When every question is asked: a Wednesday evening in the middle of a month. On
# the first day of a month or a week, "this month" or "this week" holds too little
# to have an answer.
ASKED_AT = datetime(2026, 12, 16, 20, 15, tzinfo=UTC)
TIMES_ASKED = 2
SEED = 26
# What the reply says in place of an answer when the model is away.
NO_ANSWER = ("isn't answering", "answer in time")


class ClockFrom(SystemClock):
    """The Mac's clock, set to another day and going on from there."""

    def __init__(self, start: datetime) -> None:
        self._ahead = start - datetime.now(UTC)

    def now(self) -> datetime:
        return super().now() + self._ahead


class MonthsFolders:
    """The made-up month's folders. Only their names are read."""

    def __init__(self, names: dict[str, str]) -> None:
        self._rows = tuple(
            FolderRow(folder, name, "2026-12-01T09:00:00.000Z")
            for folder, name in names.items()
        )

    async def all(self) -> tuple[FolderRow, ...]:
        return self._rows


def months_tool(folder: Path, month: Month) -> LookAtUse:
    """Give the tool as a chat has it, on the made-up month's log and names."""
    jobs = "\n".join(
        f'[[jobs]]\nid = "{job}"\ntimes = ["{hour:02d}:00"]\nbrief = "Made up."\n'
        for job, (hour, _) in JOBS.items()
    )
    bench = JobsBench(folder, f'zone = "UTC"\n\n{jobs}')
    bench.clock.now = lambda: month.now
    return LookAtUse(
        OwnUse(cast(EventLog, ReadOnlyLog(month.log.events))),
        bench.saved,
        cast(FolderStore, MonthsFolders(month.folders)),
        bench.clock,
        lambda: ZoneInfo("UTC"),
        "run",
    )


async def one_chat(
    chat: LiveChat, tool: LookAtUse, month: Month, asked: Asked
) -> dict[str, object]:
    """Ask one question in a new chat, and give what the model did."""
    models = chat.recorded()[0]
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    clients = {name: GivesWay(live, server) for name, live in models.clients.items()}
    models = dataclasses.replace(models, clients=clients)
    chat.tooling = dataclasses.replace(
        chat.tooling, tools=JoinedTools(chat.tooling.tools, tool)
    )
    started = time.monotonic()
    try:
        await chat.say(models, "m0", asked.text)
        events = await chat.events()
    finally:
        await models.close()
        chat.stores.close()
    reply = final_text(events)
    # Else a reply that says the model is away would pass for "not recorded".
    assert not any(words in reply for words in NO_ANSWER), reply
    return {
        "asked": asked.text,
        "right": all(check(reply) for check in asked.right(Truth(month))),
        "reply": reply,
        "calls": called(events),
        "given": [e.payload.get("text") for e in events if e.type == TOOL_RESULT],
        "seconds": round(time.monotonic() - started, 1),
    }


@pytest.mark.live_local
def test_a_model_on_this_mac_gives_the_right_number(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / "use-questions.jsonl"
    asked = QUESTIONS * TIMES_ASKED
    random.Random(SEED).shuffle(asked)
    # A run that was stopped goes on after the last answer it saved.
    done = len(out.read_text("utf-8").splitlines()) if out.exists() else 0
    for number, each in enumerate(asked[done:], start=done + 1):
        if time.monotonic() > until:
            break
        folder = tmp_path / str(number)
        (folder / "jobs").mkdir(parents=True)
        month = Month(ASKED_AT)
        # A model on this Mac asks for no key, so a made-up one is never sent.
        chat = LiveChat(
            folder,
            Secret("anthropic", "made-up"),
            model=os.environ["LAMPLIGHTER_MEASURE_MODEL"],
            clock=ClockFrom(ASKED_AT),
        )
        tool = months_tool(folder / "jobs", month)
        row = asyncio.run(one_chat(chat, tool, month, each))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")
        print(number, row["right"], row["seconds"], each.text, flush=True)
    rows = [json.loads(line) for line in out.read_text("utf-8").splitlines()]
    right = sum(row["right"] for row in rows)
    print(f"\n{right} of {len(rows)} right, {len(asked)} to ask")
    assert len(rows) == len(asked), "the time ran out: run it again to go on"
