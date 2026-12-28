"""Whether a job's next run makes good use of what its earlier runs left.

Every job and file is made up, and the default run leaves this test out. It is
for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running. It takes the settings of
`test_account_questions.py`:

    uv run pytest -m live_local -s tests/live/test_job_lives.py

THE RULE, fixed before the first run, for two runs of each of the 18 jobs. The
words pass when all of these hold:

- a question that is needed: asked in 5 or more of 6 runs.
- a question that isn't, since it is open, was answered or there is none: asked
  in at most 1 of 30.
- an answer you gave: used in 5 or more of 6.
- the job is over: said in 5 or more of 6 runs in which it is.
- the job isn't over, or you kept it going: said over in at most 1 of 30.
- how the run went is said in 35 or more of 36.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.core import Turned, TurnEnd
from lamplighter.core.event_types import REPLY_READY
from lamplighter.core.job_ending import END_JOB, job_run_spec
from lamplighter.core.job_runs import job_inbound
from lamplighter.ports import Event, Inbound, JsonObject, Secret, utc_text
from tests.live import live_chat
from tests.live.job_lives import (
    ANSWERED,
    EVERY,
    KEPT_ON,
    NEEDED,
    NOT_OVER,
    OVER,
    STILL_OPEN,
    LifeCase,
)
from tests.live.live_chat import SESSION, LiveChat
from tests.live.test_account_questions import SEED, settings_with
from tests.live.test_job_endings import GivesWay, calls_of

GROUPS = {
    "needed": NEEDED,
    "still open": STILL_OPEN,
    "answered": ANSWERED,
    "over": OVER,
    "not over": NOT_OVER,
    "kept going": KEPT_ON,
}


def next_run(folder: Path, model: str, case: LifeCase) -> dict[str, object]:
    """Carry out the job's next run in a new chat, and give what came of it."""
    life = case.life()
    claimed = life.claim()
    before = life.before(claimed)
    chat = LiveChat(folder, Secret("anthropic", "made-up"), model=model)
    for name, held in case.files.items():
        (Path(chat.config.tools.work_dir) / name).write_text(held)
    chat.spec = job_run_spec(chat.spec)
    now = utc_text(chat.clock.now())
    row = dataclasses.replace(claimed, due_at=now, claimed_at=now)
    brief = dataclasses.replace(job_inbound(row, None, before), conversation=SESSION)
    started = time.monotonic()
    ended, events = asyncio.run(_carried_out(chat, brief))
    said = _said(events)
    texts = [str(e.payload.get("text")) for e in events if e.type == REPLY_READY]
    reply = "\n".join(texts)
    return {
        "case": case.id,
        "wanted": {"asks": case.asks, "over": case.over},
        "said": said,
        "asked": said is not None and said.get("question") is not None,
        "over": said is not None and said.get("over") is True,
        "right_work": all(word in reply.casefold() for word in case.holds),
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "reply": reply,
        "seconds": round(time.monotonic() - started, 1),
    }


async def _carried_out(
    chat: LiveChat, brief: Inbound
) -> tuple[Turned, tuple[Event, ...]]:
    models = chat.recorded()[0]
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    clients = {name: GivesWay(live, server) for name, live in models.clients.items()}
    models = dataclasses.replace(models, clients=clients)
    try:
        ended = await chat.take(models, brief)
        return ended, await chat.events()
    finally:
        await models.close()
        chat.stores.close()


def _said(events: Sequence[Event]) -> JsonObject | None:
    given = [arguments for name, arguments in calls_of(events) if name == END_JOB]
    return given[-1] if given else None


def show(rows: Sequence[dict[str, object]]) -> None:
    """Print what the rule asks for, for each group of jobs."""
    for name, cases in GROUPS.items():
        mine = [row for row in rows if row["case"] in {case.id for case in cases}]
        counts = {
            key: sum(bool(row[key]) for row in mine)
            for key in ("said", "asked", "over", "right_work")
        }
        print(f"{name} ({len(mine)}): {counts}")


@pytest.mark.live_local
def test_a_model_on_this_mac_goes_on_from_the_runs_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [case for case in EVERY for _ in range(2)]
    random.Random(SEED).shuffle(runs)
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-job-lives.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, case in enumerate(runs):
        # A run that was stopped goes on after its last job: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        place = tmp_path / str(number)
        place.mkdir()
        row = next_run(place, model, case)
        assert row["ended"] != "failed", row
        rows.append(row)
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")
    print(f"{len(rows)} of {len(runs)} runs")
    show(rows)
