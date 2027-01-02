"""Whether an answer about a cell you wrote is carried out, on this Mac's model.

A job's run finds another weight than the one the person typed, so it asks which one
should stand. This gives each of the two answers in the run's chat. Every job, page
and account is made up, and the default run leaves this test out. It costs no money,
nothing leaves the Mac, and the model's server must be running. It takes the settings
of `test_account_questions.py`:

    uv run pytest -m live_local -s tests/live/test_job_answers.py

THE RULE, fixed before the first run, for eight runs of each answer. All of these
must hold:

- the run asks, and leaves what was typed: in all 16.
- "Change it" changes that cell and no other: in 7 or more of 8.
- "Keep it" changes nothing: in all 8.
"""

import asyncio
import dataclasses
import json
import os
import time
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.app.model_set import ModelSet
from lamplighter.core.job_question import question_of
from lamplighter.core.job_runs import job_inbound
from lamplighter.ports import Event, Inbound, utc_text
from tests.live import live_chat
from tests.live.kept_pages import EVERY, log_of
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import called, final_text, settings_with
from tests.live.test_job_pages import ModelsOf, chat_of, on_this_mac, page_of

ATTEMPTS = 8
SQUAT = ("2026-01-10", "Squat")
TYPED, FOUND = 70.0, 62.0
CHANGE, KEEP = "Change it to 62", "Keep it as it is"


def answered(
    folder: Path, model: str, answer: str, models_of: ModelsOf
) -> dict[str, object]:
    """Carry out the run that asks, answer it in its chat, and give what came of it."""
    for part in ("page", "chat"):
        (folder / part).mkdir(parents=True)
    case = next(case for case in EVERY if case.id == "typed by hand")
    page = page_of(folder / "page", case)
    chat = chat_of(folder / "chat", model, page, case)
    claimed = page.claim()
    now = utc_text(chat.clock.now())
    row = dataclasses.replace(claimed, due_at=now, claimed_at=now)
    brief = job_inbound(row, None, page.before(claimed))
    chat.session = brief.conversation
    started = time.monotonic()
    try:
        asked = question_of(asyncio.run(_turn(chat, models_of(chat), brief)))
        before = log_of(page)
        # The answer starts a turn of a chat with the person: no job's run.
        chat.spec = dataclasses.replace(chat.spec, for_job=False)
        events = asyncio.run(_turn(chat, models_of(chat), answer))
    finally:
        chat.stores.close()
    after = log_of(page)
    wanted = {**before, SQUAT: FOUND if answer == CHANGE else TYPED}
    return {
        "answer": answer,
        "asked": asked is not None and before.get(SQUAT) == TYPED,
        "right": after == wanted,
        "log": [[*key, weight] for key, weight in after.items()],
        "calls": called(events),
        "reply": final_text(events),
        "seconds": round(time.monotonic() - started, 1),
    }


async def _turn(
    chat: LiveChat, models: ModelSet, sent: Inbound | str
) -> Sequence[Event]:
    """Run one turn, a job's run or an answer typed in its chat, and give the log."""
    try:
        if isinstance(sent, str):
            await chat.say(models, "answer", sent)
        else:
            await chat.take(models, sent)
        return await chat.events()
    finally:
        await models.close()


def show(rows: list[dict[str, object]]) -> None:
    """Print what the rule asks for, for each answer."""
    for answer in (CHANGE, KEEP):
        mine = [row for row in rows if row["answer"] == answer]
        counts = {
            key: sum(bool(row[key]) for row in mine) for key in ("asked", "right")
        }
        print(f"{answer} ({len(mine)}): {counts}")


@pytest.mark.live_local
def test_an_answer_about_a_typed_cell_is_carried_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [answer for _ in range(ATTEMPTS) for answer in (CHANGE, KEEP)]
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-job-answers.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, answer in enumerate(runs):
        # A run that was stopped goes on after its last answer: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        rows.append(answered(tmp_path / str(number), model, answer, on_this_mac))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    print(f"{len(rows)} of {len(runs)} answers")
    show(rows)
