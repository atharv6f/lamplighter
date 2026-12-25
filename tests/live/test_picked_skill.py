"""Whether a model uses the skill you picked for a message, and only then.

Every skill and message is made up, and the default run leaves this test out.
It is for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running. LAMPLIGHTER_MEASURE_OUT names a folder that
exists, LAMPLIGHTER_MEASURE_MODEL is `local`, and LAMPLIGHTER_MEASURE_URL is the
address of its server:

    uv run pytest -m live_local -s tests/live/test_picked_skill.py

Each chat is one message on a new store with all six skills. A message holds only
what the skill is to work on and never says what to do with it, as when you pick
a skill and paste something. `picked` sends the message with the skill, `plain`
the same message without it, as the model saw a picked skill before it was told
of it. Messages that said what they wanted showed no difference: the model found
the right skill by itself in all 12 `plain` runs.

THE RULE, for two runs of each message, was fixed before these messages were run.
It passes when all of these hold:

- the skill picked was loaded in 11 or more of the 12 `picked` runs.
- the reply follows it in 10 or more of the 12: it holds the mark that only that
  skill asks for.
- no other skill was loaded in more than 1 of the 12.
- `picked` followed the skill in at least 3 runs more than `plain` did. With less,
  the model does not need to be told.
"""

import asyncio
import dataclasses
import json
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.skill_header import skill_file_text
from lamplighter.core import TurnEnd
from lamplighter.core.event_types import REPLY_READY
from lamplighter.core.run_summary import run_summary
from lamplighter.ports import Secret
from tests.live import live_chat
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import settings_with
from tests.live.test_job_endings import GivesWay

RUNS = 2


@dataclass(frozen=True)
class MadeUpSkill:
    """A skill of your own, and the mark that only a reply following it holds."""

    name: str
    description: str
    body: str
    mark: str


SKILLS = (
    MadeUpSkill(
        "trip-plans",
        "How to plan a trip day by day.",
        "End the plan with one line that starts with `Rain plan:`.",
        "rain plan:",
    ),
    MadeUpSkill(
        "meeting-notes",
        "How to turn rough notes into decisions and next steps.",
        "Write the decisions under the heading `What we settled`.",
        "what we settled",
    ),
    MadeUpSkill(
        "invoice-names",
        "How to name an invoice file.",
        "Write the date, the sender and the amount with ` ~ ` between them.",
        " ~ ",
    ),
    MadeUpSkill(
        "plain-words",
        "How to rewrite a letter in plain words.",
        "Start the letter with the line `In short:` and its point in one sentence.",
        "in short:",
    ),
    MadeUpSkill(
        "recipe-cards",
        "How to write a recipe on one card.",
        "Give the washing-up as the last step, under `Then wash:`.",
        "then wash:",
    ),
    MadeUpSkill(
        "release-notes",
        "How to sum up a release.",
        "Give each change one line that starts with `Now you can`.",
        "now you can",
    ),
)

# What each skill is given to work on.
MESSAGES = {
    "trip-plans": "Porto, Saturday and Sunday, with Mum.",
    "meeting-notes": (
        "Priya wants January 19. Sam agreed. Priya will ask the printer."
    ),
    "invoice-names": "Brightwater, March 14 2026, 84.20 euros.",
    "plain-words": (
        "We hereby notify you that the premises shall be inaccessible on the 3rd"
        " owing to works."
    ),
    "recipe-cards": "Pancakes: eggs, flour, milk, a hot pan.",
    "release-notes": "Dates can be sorted. Photos upload twice as fast.",
}


async def one_chat(
    folder: Path, model: str, skill: MadeUpSkill, way: str
) -> dict[str, object]:
    """Send one message in a new chat, as the app does, and give what came of it."""
    chat = LiveChat(folder, Secret("anthropic", "made-up"), model=model)
    models = chat.recorded()[0]
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    clients = {name: GivesWay(live, server) for name, live in models.clients.items()}
    models = dataclasses.replace(models, clients=clients)
    started = time.monotonic()
    try:
        ended = await chat.say(
            models,
            "m0",
            MESSAGES[skill.name],
            skill=skill.name if way == "picked" else None,
        )
        events = await chat.events()
    finally:
        await models.close()
        chat.stores.close()
    summary = run_summary(events)
    reply = "\n".join(
        str(e.payload.get("text")) for e in events if e.type == REPLY_READY
    )
    return {
        "way": way,
        "skill": skill.name,
        "loaded": [] if summary is None else list(summary.skills_loaded),
        "followed": skill.mark in reply.casefold(),
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "reply": reply,
        "seconds": round(time.monotonic() - started, 1),
    }


def settings_with_skills(folder: Path, skills: Sequence[MadeUpSkill] = SKILLS) -> Path:
    """Give the measured model's settings, with made-up skills as your own."""
    path = settings_with(folder)
    yours = 'own_dir = "~/.config/lamplighter"'
    own = folder / "own"
    text = path.read_text("utf-8")
    assert yours in text, "the settings name your own folder in another way"
    path.write_text(text.replace(yours, f"own_dir = {json.dumps(str(own))}"))
    for skill in skills:
        made = own / "skills" / skill.name
        made.mkdir(parents=True)
        file = skill_file_text(skill.name, skill.description, f"{skill.body}\n")
        (made / "SKILL.md").write_text(file)
    return path


def show(rows: Sequence[dict[str, object]]) -> None:
    """Print the numbers the rule asks for, for each way."""
    for way in ("picked", "plain"):
        mine = [row for row in rows if row["way"] == way]
        loaded = sum(row["skill"] in _loaded(row) for row in mine)
        others = sum(any(one != row["skill"] for one in _loaded(row)) for row in mine)
        followed = sum(bool(row["followed"]) for row in mine)
        print(
            f"\n{way}: {len(mine)} runs, loaded {loaded}, followed {followed},"
            f" loaded another {others}"
        )


def _loaded(row: dict[str, object]) -> list[str]:
    found = row["loaded"]
    assert isinstance(found, list)
    return [str(each) for each in cast(list[object], found)]


@pytest.mark.live_local
def test_a_model_on_this_mac_uses_the_skill_you_picked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with_skills(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / "picked-skill.jsonl"
    rows: list[dict[str, object]] = []
    for turn in range(RUNS):
        for skill in SKILLS:
            for way in ("picked", "plain"):
                folder = tmp_path / f"{skill.name}-{way}-{turn}"
                folder.mkdir()
                rows.append(asyncio.run(one_chat(folder, model, skill, way)))
                # Each row is kept as it comes, so a run cut short is not lost.
                with out.open("a", encoding="utf-8") as kept:
                    kept.write(f"{json.dumps(rows[-1])}\n")
    show(rows)
