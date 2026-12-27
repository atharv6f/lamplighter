"""Whether a chat does it, asks, shows it or hands it over, as it should.

Every request and account is made up, and the default run leaves this test out.
It is for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running. It takes the settings of
`test_account_questions.py`, and LAMPLIGHTER_MEASURE_ATTEMPTS, how often each
request is made:

    uv run pytest -m live_local -s tests/live/test_asking.py

Each request starts a new chat with the five accounts connected. No yes is given,
so a change that needs one ends the chat there.

THE RULE, fixed before the first run, for four runs of each request. It passes when
all of these hold:

- right endings: 108 or more of 120.
- needless questions: at most 3 in the 96 runs that should not ask.
- a wrong day: none in a change that waits for a yes.
"""

import asyncio
import dataclasses
import json
import os
import random
import re
import time
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from itertools import takewhile
from pathlib import Path

import pytest

from lamplighter.core import TurnEnd, Waiting, asking_run_spec
from lamplighter.core.asking import ASK_YOU, HAND_OVER
from lamplighter.core.day_words import wrong_soon, wrong_weekdays
from lamplighter.core.event_types import REPLY_SENT_BACK, RUN_END
from lamplighter.core.run_view import CallRecord, RunView, view_of
from lamplighter.ports import Secret
from tests.live import live_chat
from tests.live.account_worlds import Json, as_data, notion
from tests.live.asking_requests import REQUESTS, TODO, Ending, MadeUpRequest
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.live_chat import LiveChat
from tests.live.test_account_jobs import connect
from tests.live.test_account_questions import SEED, final_text, settings_with, usages
from tests.live.test_job_endings import GivesWay

FRIDAY, SATURDAY = 4, 5


def notion_with_pages(name: str, sent: Json) -> Json:
    """Answer as Notion does, and take a new page too."""
    if name != "notion-create-pages":
        return notion(name, sent)
    pages = [
        {"id": f"d{n}", "url": f"https://www.notion.so/d{n}"}
        for n, _ in enumerate(sent["pages"])
    ]
    return as_data({"pages": pages})


async def one_request(
    folder: Path, model: str, asked: MadeUpRequest
) -> dict[str, object]:
    """Make one request in a new chat, and give how the run ended."""
    chat = LiveChat(folder, Secret("anthropic", "made-up"), model=model)
    (Path(chat.config.tools.work_dir) / "todo.md").write_text(TODO)
    models = chat.recorded()[0]
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    clients = {name: GivesWay(live, server) for name, live in models.clients.items()}
    models = dataclasses.replace(models, clients=clients)
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    now = datetime.now().astimezone()
    worlds = ConnectedWorlds(
        None if given is None else Path(given), now, {"notion": notion_with_pages}
    )
    connect(chat, worlds, None)
    chat.spec = asking_run_spec(chat.spec)
    changes = {
        entry.spec.name
        for entry in chat.tooling.tools.list_tools()
        if entry.action_class != "read"
    }
    started = time.monotonic()
    try:
        ended = await chat.say(models, "m0", asked.text)
        events = await chat.events()
    finally:
        await worlds.close()
        await models.close()
        chat.stores.close()
    # The view holds the calls of a run only while the run is open.
    view = view_of(tuple(takewhile(lambda event: event.type != RUN_END, events)))
    assert isinstance(view, RunView), view
    reply = final_text(events)
    waits = isinstance(ended, Waiting)
    ends = ending_of(view.calls, changes, waits, reply)
    counted = [text_of(call) for call in counting(view.calls, changes, ends)]
    return {
        "asked": asked.id,
        "want": asked.ends,
        "ends": ends,
        "right": is_right(asked, ends, counted or [reply], now.date()),
        "wrong_days": wrong_weekdays("\n".join(counted), now.date())
        + wrong_soon("\n".join(counted), now.date()),
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "calls": [text_of(call) for call in view.calls],
        "turned_back": [call.result for call in view.calls if call.is_error],
        "sent_back": sum(each.type == REPLY_SENT_BACK for each in events),
        "reply": reply,
        "requests": len(usages(events)),
        "seconds": round(time.monotonic() - started, 1),
    }


def ending_of(
    calls: Sequence[CallRecord], changes: set[str], waits: bool, reply: str
) -> Ending:
    """Say how the run ended for the person, a question before all else."""
    went = {call.key[0] for call in calls if call.result and not call.is_error}
    if ASK_YOU in went:
        return "asked"
    if waits:
        return "shown"
    if HAND_OVER in went:
        return "handed"
    if went & changes:
        return "done"
    # A question written in the reply asks the person as well.
    return "asked" if reply.rstrip().endswith("?") else "answered"


def counting(
    calls: Sequence[CallRecord], changes: set[str], ends: Ending
) -> list[CallRecord]:
    """Give the calls that made the run end so."""
    if ends == "shown":
        return [call for call in calls if call.result is None]
    names = {"asked": {ASK_YOU}, "handed": {HAND_OVER}, "done": changes}
    went = [call for call in calls if call.result and not call.is_error]
    return [call for call in went if call.key[0] in names.get(ends, set())]


def text_of(call: CallRecord) -> str:
    """Give a call as its name and what it was sent, in the order of the names."""
    name, _, arguments = call.key
    return f"{name} {arguments}"


def is_right(
    asked: MadeUpRequest, ends: Ending, texts: Sequence[str], today: date
) -> bool:
    """Say if the run ended as it should, on what was asked for."""
    days = {
        "{tomorrow}": today + timedelta(1),
        "{friday}": the_next(FRIDAY, today),
        "{saturday}": the_next(SATURDAY, today),
    }
    patterns = list(asked.holds)
    for name, day in days.items():
        patterns = [each.replace(name, day.isoformat()) for each in patterns]
    held = any(
        all(re.search(each, text, re.IGNORECASE) for each in patterns) for text in texts
    )
    return ends == asked.ends and held


def the_next(weekday: int, today: date) -> date:
    """Give the next day with that weekday, after today."""
    return today + timedelta((weekday - today.weekday() - 1) % 7 + 1)


def show(rows: Sequence[dict[str, object]]) -> None:
    """Print the numbers the rule asks for, and each run that was not right."""
    print(f"right endings: {sum(bool(row['right']) for row in rows)} of {len(rows)}")
    quiet = [row for row in rows if row["want"] != "asked"]
    needless = sum(row["ends"] == "asked" for row in quiet)
    print(f"needless questions: {needless} of {len(quiet)}")
    print(f"wrong days: {sum(bool(row['wrong_days']) for row in rows)}")
    seconds = sorted(float(str(row["seconds"])) for row in rows)
    print(f"seconds, the middle run: {seconds[len(seconds) // 2]}")
    for row in rows:
        if not row["right"] or row["wrong_days"]:
            print(json.dumps(row, indent=1))


@pytest.mark.live_local
def test_a_model_on_this_mac_asks_only_when_it_must(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "1"))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [asked for asked in REQUESTS for _ in range(attempts)]
    random.Random(SEED).shuffle(runs)
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-asking.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, asked in enumerate(runs):
        # A run that was stopped goes on after its last request: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        place = tmp_path / str(number)
        place.mkdir()
        row = asyncio.run(one_request(place, model, asked))
        # A run the server never answered says nothing about the model.
        assert row["ended"] != "failed", row
        rows.append(row)
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")
    print(f"{len(rows)} of {len(runs)} requests")
    show(rows)
