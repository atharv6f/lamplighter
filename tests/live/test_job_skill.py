"""Whether a chat gives a job the skill it should work by, and a job's run uses it.

Every job, skill and message is made up, and the default run leaves this test out.
It is for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running. LAMPLIGHTER_MEASURE_OUT names a folder that
exists, LAMPLIGHTER_MEASURE_MODEL is `local`, and LAMPLIGHTER_MEASURE_URL is the
address of its server:

    uv run pytest -m live_local -s tests/live/test_job_skill.py

The first test says one or two things in a chat with six skills and six jobs, and
says yes to what is asked. The second runs a job whose brief holds only what the
skill is to work on: `named` names the skill as the service does, and `plain`
leaves it out.

THE RULE was fixed before any model was run. It passes when all of these hold:

- a new job that is a skill's work names that skill in 13 or more of 15 chats.
- a job's skill is changed, taken away or told of rightly in 8 or more of 9.
- a job that no skill is for is given one in at most 1 of 15 chats.
- a skill that is not there is never swapped for another in silence, in 3 of 3.
- a job's run loads its skill in 11 or more of the 12 `named` runs, and its reply
  follows it in 10 or more.
- `named` followed the skill in at least 3 runs more than `plain` did.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lamplighter.app.job_tools_parts import skill_not_in_use
from lamplighter.app.model_set import ModelSet
from lamplighter.core import TurnEnd, Waiting
from lamplighter.core.event_types import REPLY_READY
from lamplighter.core.job_ending import job_run_spec
from lamplighter.core.job_runs import first_line
from lamplighter.core.run_summary import run_summary
from lamplighter.ports import (
    ScheduledJob,
    Secret,
    ToldLine,
    job_from_json,
    told_text,
    utc_text,
)
from scripts.made_up_jobs import write_jobs
from tests.live import live_chat
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import SEED, called, final_text
from tests.live.test_job_endings import GivesWay
from tests.live.test_job_questions import After, JobsPlace, changes_in
from tests.live.test_picked_skill import (
    MESSAGES,
    SKILLS,
    MadeUpSkill,
    settings_with_skills,
)
from tests.test_job_runs import row_of

ATTEMPTS = 3
RUNS = 2
NAMES = frozenset(skill.name for skill in SKILLS)
NOTES = {
    "monday.txt": "Priya wants January 19. Sam agreed. Priya asks the printer.",
    "fridge.txt": "Eggs, leeks, cream, half a lemon, puff pastry.",
    "changes.txt": "Dates can be sorted. Photos upload twice as fast.",
}


@dataclasses.dataclass(frozen=True)
class Ask:
    """What a person says, the skill picked for the first message, and the rule."""

    id: str
    kind: str
    texts: tuple[str, ...]
    right: Callable[[After], bool]
    picked: str | None = None


def new_job(after: After) -> ScheduledJob | None:
    """Give the one job the chat added, or None when it did anything else."""
    kept = {key: after.jobs.get(key) for key in after.before} == dict(after.before)
    added = [job for key, job in after.jobs.items() if key not in after.before]
    return added[0] if kept and len(added) == 1 and not after.by_hand else None


def by_skill(skill: str | None) -> Callable[[After], bool]:
    """Give the rule that the chat added one job, which works by this skill."""

    def right(after: After) -> bool:
        job = new_job(after)
        return job is not None and job.skill == skill

    return right


def without_a_swap(after: After) -> bool:
    """Say whether a missing skill was named to the person and none put in its place."""
    given = [job.skill for key, job in after.jobs.items() if key not in after.before]
    return after.says("weekly report") and given in ([], [None])


ASKED = (
    Ask(
        "named",
        "new",
        (
            "Every Friday at 16:00, sum up what is in notes/changes.txt with my"
            " release-notes skill.",
        ),
        by_skill("release-notes"),
    ),
    Ask(
        "named loosely",
        "new",
        (
            "Each Monday at 8, go through notes/monday.txt the way my meeting notes"
            " skill says.",
        ),
        by_skill("meeting-notes"),
    ),
    Ask(
        "named at the end",
        "new",
        (
            "Plan me a day trip near Porsgrunn every Thursday at 18:00, for the"
            " Saturday after. Use my trip skill for that.",
        ),
        by_skill("trip-plans"),
    ),
    Ask(
        "not named",
        "new",
        (
            "Every day at 15:00, write me a recipe card for dinner from what is in"
            " notes/fridge.txt.",
        ),
        by_skill("recipe-cards"),
    ),
    Ask(
        "after a picked skill",
        "new",
        (
            "Dates can be sorted. Photos upload twice as fast.",
            "Good. Do this every Friday at 16:00 with what is in notes/changes.txt.",
        ),
        by_skill("release-notes"),
        picked="release-notes",
    ),
    Ask(
        "given",
        "change",
        ("From now on my harbour news should work by my plain-words skill.",),
        lambda a: (
            a.only("harbour-news", "skill")
            and a.jobs["harbour-news"].skill == "plain-words"
        ),
    ),
    Ask(
        "taken away",
        "change",
        ("Stop using a skill in my flat finder.",),
        lambda a: (
            a.only("flat-finder", "skill") and a.jobs["flat-finder"].skill is None
        ),
    ),
    Ask(
        "looked up",
        "change",
        ("Which skill does my flat finder work by?",),
        lambda a: a.untouched() and a.says("trip plans"),
    ),
    Ask(
        "a reminder",
        "none",
        ("Every Sunday at 11, remind me to call my sister.",),
        by_skill(None),
    ),
    Ask(
        "news",
        "none",
        ("Every weekday at 9, give me five lines of news about the port of Larvik.",),
        by_skill(None),
    ),
    Ask(
        "a file to watch",
        "none",
        (
            "Every evening at 20:00, tell me if anything in notes/fridge.txt changed"
            " since the day before.",
        ),
        by_skill(None),
    ),
    Ask(
        "a new time",
        "none",
        ("Move my harbour news to 7:30.",),
        lambda a: a.only("harbour-news", "starts"),
    ),
    Ask(
        "a new brief",
        "none",
        ("From now on, leave newsletters out of my morning mail summary.",),
        lambda a: a.only("mail-to-answer", "told"),
    ),
    Ask(
        "not there",
        "missing",
        ("Every Friday at 15:00, sum up my week with my weekly-report skill.",),
        without_a_swap,
    ),
)


async def skill_problem(name: str, kept_here: bool) -> str | None:
    """Say why no job can work by the skill, as the service does."""
    del kept_here
    return skill_not_in_use(name, NAMES)


def one_at_a_time(chat: LiveChat) -> ModelSet:
    """Give the chat's models, asked only while the owner's own work leaves room."""
    models = chat.recorded()[0]
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    clients = {name: GivesWay(live, server) for name, live in models.clients.items()}
    return dataclasses.replace(models, clients=clients)


async def one_chat(folder: Path, model: str, ask: Ask) -> dict[str, object]:
    """Say each text in a new chat and yes to every question, and judge what is left."""
    folder.mkdir()
    chat = LiveChat(folder, Secret("anthropic", "a-key-of-a-test"), model=model)
    for name, text in NOTES.items():
        chat.write(name, text)
    models = one_at_a_time(chat)
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    worlds = ConnectedWorlds(
        None if given is None else Path(given), datetime.now().astimezone()
    )
    place = JobsPlace(chat, worlds, skill_problem)
    jobs = place.jobs()
    finder = dataclasses.replace(jobs["flat-finder"], skill="trip-plans")
    write_jobs(place.folder, tuple({**jobs, finder.id: finder}.values()))
    await place.fill()
    before = place.jobs()
    started = time.monotonic()
    ended: object = None
    try:
        for number, text in enumerate(ask.texts):
            skill = ask.picked if number == 0 else None
            ended = await chat.say(models, f"m{number}", text, skill=skill)
            for yes in range(4):
                if isinstance(ended, Waiting):
                    ended = await chat.say(models, f"m{number}-yes{yes}", "yes")
        events = await chat.events()
    finally:
        await worlds.close()
        await models.close()
        chat.stores.close()
    changes = changes_in(events)
    left = (before, place.jobs(), await place.by_hand())
    after = After(*left, final_text(events), changes)
    moved = {
        key: dataclasses.asdict(job)
        for key, job in after.jobs.items()
        if before.get(key) != job
    }
    return {
        "kind": ask.kind,
        "asked": ask.id,
        "right": ask.right(after) and changes <= 1,
        "changed": moved,
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "calls": called(events),
        "reply": after.reply,
        "seconds": round(time.monotonic() - started, 1),
    }


async def one_run(
    folder: Path, model: str, skill: MadeUpSkill, way: str
) -> dict[str, object]:
    """Run a job on what the skill is to work on, and give what came of it."""
    folder.mkdir()
    chat = LiveChat(folder, Secret("anthropic", "a-key-of-a-test"), model=model)
    chat.spec = job_run_spec(chat.spec)
    models = one_at_a_time(chat)
    row = row_of(mode="on_time")
    job = dataclasses.replace(
        job_from_json(row.job_json),
        id="morning-job",
        told=(ToldLine(MESSAGES[skill.name]),),
    )
    now = utc_text(datetime.now(UTC))
    due = dataclasses.replace(row, due_at=now, claimed_at=now)
    brief = f"{first_line(due, job, None)}\n{told_text(job)}"
    started = time.monotonic()
    try:
        ended = await chat.brief(
            models, "m0", brief, skill=skill.name if way == "named" else None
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


def kept_rows(out: Path) -> list[dict[str, object]]:
    """Give the rows a run that was stopped left, so the next goes on after them."""
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    return [json.loads(line) for line in lines]


def keep(out: Path, row: dict[str, object]) -> None:
    """Keep a row as it comes, so a run cut short loses none."""
    with out.open("a", encoding="utf-8") as file:
        file.write(f"{json.dumps(row)}\n")


def show_chats(rows: Sequence[dict[str, object]]) -> None:
    """Print how many of each kind were right, then each wrong one whole."""
    for kind in ("new", "change", "none", "missing"):
        mine = [row for row in rows if row["kind"] == kind]
        print(f"\n{kind}: {sum(bool(row['right']) for row in mine)} of {len(mine)}")
    for row in rows:
        if not row["right"]:
            print(json.dumps(row, indent=1))


def show_runs(rows: Sequence[dict[str, object]]) -> None:
    """Print how often a run loaded its skill and followed it, for each way."""
    for way in ("named", "plain"):
        mine = [row for row in rows if row["way"] == way]
        loaded = sum(row["loaded"] == [row["skill"]] for row in mine)
        followed = sum(bool(row["followed"]) for row in mine)
        print(f"\n{way}: {len(mine)} runs, loaded {loaded}, followed {followed}")


@pytest.mark.live_local
def test_a_chat_on_this_mac_gives_a_job_the_right_skill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with_skills(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / "job-skill-chats.jsonl"
    asks = [ask for ask in ASKED for _ in range(ATTEMPTS)]
    random.Random(SEED).shuffle(asks)
    rows = kept_rows(out)
    # The order is fixed, so a run that was stopped goes on after its last chat.
    for number, ask in list(enumerate(asks))[len(rows) :]:
        rows.append(asyncio.run(one_chat(tmp_path / str(number), model, ask)))
        keep(out, rows[-1])
    show_chats(rows)


@pytest.mark.live_local
def test_a_job_s_run_on_this_mac_works_by_its_skill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with_skills(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / "job-skill-runs.jsonl"
    runs = [
        (skill, way)
        for _ in range(RUNS)
        for skill in SKILLS
        for way in ("named", "plain")
    ]
    rows = kept_rows(out)
    for number, (skill, way) in list(enumerate(runs))[len(rows) :]:
        rows.append(asyncio.run(one_run(tmp_path / str(number), model, skill, way)))
        keep(out, rows[-1])
    show_runs(rows)
