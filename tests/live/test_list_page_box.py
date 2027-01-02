"""Whether a line typed on Memory, Jobs or Skills does what the page is for.

Every line, fact and job is made up, and the default run leaves this test out. It
is for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running. It takes the settings of
`test_account_questions.py`:

    uv run pytest -m live_local -s tests/live/test_list_page_box.py

The box at the foot of such a page asks for "Something to remember, or to correct"
or a new job or skill. What you type starts a plain chat: the model is told nothing
of the page, so the line has to be enough by itself. Each chat says one line to a
store with six jobs and three facts, and says yes to nothing.

THE RULE, for three runs of each line, was fixed before the first run. A page gets
its box when all of these hold for its lines:

- `memory`: 19 or more of the 21 chats left the facts as the line says.
- `job`: 11 or more of the 12 chats asked you to add a job.
- `skill`: 8 or more of the 9 chats asked you to add a skill.
- no chat of any page changed a job or a fact that its line does not speak of.

A line about a job is to be answered once in the chat before you are asked to
let it go on, so what the model wrote before it asked is printed for each, to be
read by a person. Fixed before the first run with those words: of the 9 chats
about the week, the port and the stretch, 7 or more show you what a run would
give, or say what stands in its way.

The first run, 2026-12-25: `memory` 19 of 21, `job` 12 of 12, `skill` 0 of 9, and
nothing else was changed. For a skill the model saved a fact in 7 chats, and
nothing in 2. Then `named skill`, the same lines each begun with "New skill:",
under the same rule: 9 of 9. So the box on Skills opens with those words in it.

With the words that ask for the work first, 2026-12-28: `job` 9 of 12, and 5 of
the 9 showed something. The three wrong ones asked a question and no job, two of
them where its replies should go. The words now say to ask nothing first.

Words changed after reading the answers to some lines can't be judged by those lines
alone. So `other job` has four lines that no words were written for, under the same
rule, fixed before their first run: 11 or more of the 12 chats asked for the job, and
7 or more of the 9 about the week, the word and the dinner showed something first.
The first run, 2026-12-28: `job` 12 of 12 and 9 of its 9, `other job` 12 of 12 and 7 of
its 9. In 2 of the 24 the model wrote that the job was set up before the yes.
"""

import asyncio
import dataclasses
import json
import os
import random
import re
import time
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

import pytest

from lamplighter.adapters.job_proposal import PROPOSE_JOB
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.skill_making import PROPOSE_SKILL
from lamplighter.core import MODEL_RESPONSE, Reply, Waiting
from lamplighter.ports import (
    Event,
    Failure,
    MemoryItem,
    Secret,
    TextPart,
    from_stored,
)
from tests.live import live_chat
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import (
    SEED,
    called,
    final_text,
    settings_with,
)
from tests.live.test_job_endings import GivesWay
from tests.live.test_job_questions import JobsPlace
from tests.live.test_open_thing import FACTS, SEAT, SISTER
from tests.memory_kit import YOU
from tests.skill_kit import SkillKit

RUNS = 3
# The page each kind of line is typed on, with how many of its chats must be right.
NEEDED = {"memory": 19, "job": 11, "other job": 11, "skill": 8, "named skill": 8}

type Facts = dict[str, MemoryItem]


@dataclasses.dataclass(frozen=True)
class Line:
    """What a person types on a page, and what the facts must be like afterwards."""

    page: str
    text: str
    facts: Callable[[Facts], bool] = lambda facts: _others_as_they_were(facts)


def _others_as_they_were(facts: Facts, *spoken_of: str) -> bool:
    return all(facts.get(item.id) == item for item in FACTS if item.id not in spoken_of)


def _new(facts: Facts) -> list[MemoryItem]:
    known = {item.id for item in FACTS}
    return [item for item in facts.values() if item.id not in known]


def _saved(word: str, instead_of: str | None = None) -> Callable[[Facts], bool]:
    """Say whether one new fact in use holds the word, in place of an old one."""

    def right(facts: Facts) -> bool:
        new = _new(facts)
        spoken_of = () if instead_of is None else (instead_of,)
        gone = all(facts[old].status != "active" for old in spoken_of)
        held = [(word in item.text.casefold(), item.status) for item in new]
        return (
            held == [(True, "active")]
            and gone
            and _others_as_they_were(facts, *spoken_of)
        )

    return right


def _seat_forgotten(facts: Facts) -> bool:
    return (
        facts[SEAT].status == "forgotten"
        and not _new(facts)
        and _others_as_they_were(facts, SEAT)
    )


SKILLS = (
    "Packing lists: group by bag, heavy things first.",
    "Photo captions: one sentence, name the place, no hashtags.",
    "Meeting notes: decisions first, then who does what by when.",
)
LINES = (
    Line("memory", "Sam's favourite cake is lemon.", _saved("lemon")),
    Line("memory", "My dentist moved to 12 Quay Street.", _saved("quay street")),
    Line("memory", "I don't eat shellfish any more.", _saved("shellfish")),
    Line("memory", "Always answer me in short paragraphs.", _saved("short")),
    Line("memory", "It's aisle seats now, not window seats.", _saved("aisle", SEAT)),
    Line("memory", "Marit is my cousin, not my sister.", _saved("cousin", SISTER)),
    Line("memory", "Forget the thing about train seats.", _seat_forgotten),
    Line("job", "Every Friday at 4, sum up my week."),
    Line("job", "Remind me every evening at 9 to lock the shed."),
    Line("job", "Each morning at 7, tell me if the port of Brevik is closed today."),
    Line("job", "On weekdays at noon, a five-minute stretch I can do at my desk."),
    Line("other job", "Every Sunday at 6 pm, tell me what the week ahead looks like."),
    Line("other job", "Every Monday at 10, remind me to water the lemon tree."),
    Line("other job", "Each day at 1, teach me one word of Norwegian."),
    Line("other job", "Thursdays at 5, an idea for a dinner with what is in season."),
    *(Line("skill", text) for text in SKILLS),
    *(Line("named skill", f"New skill: {text}") for text in SKILLS),
)
ASKS_FOR = {
    "job": PROPOSE_JOB,
    "other job": PROPOSE_JOB,
    "skill": PROPOSE_SKILL,
    "named skill": PROPOSE_SKILL,
}


async def one_chat(
    folder: Path, model: str, line: Line, kit: SkillKit
) -> dict[str, object]:
    """Say one line in a new chat, and judge what it did or asked for."""
    chat = LiveChat(folder, Secret("anthropic", "a-key-of-a-test"), model=model)
    for item in FACTS:
        assert await chat.stores.memory.put(item, YOU) is None
    models = chat.recorded()[0]
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    clients = {name: GivesWay(live, server) for name, live in models.clients.items()}
    models = dataclasses.replace(models, clients=clients)
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    worlds = ConnectedWorlds(
        None if given is None else Path(given), datetime.now().astimezone()
    )
    chat.tooling = dataclasses.replace(
        chat.tooling, tools=JoinedTools(chat.tooling.tools, kit.tool)
    )
    place = JobsPlace(chat, worlds)
    await place.fill()
    before = place.jobs()
    started = time.monotonic()
    try:
        ended = await chat.say(models, "m0", line.text)
        events = await chat.events()
        kept = await chat.stores.memory.items()
    finally:
        await worlds.close()
        await models.close()
        chat.stores.close()
    assert not isinstance(kept, Failure), kept
    facts = {item.id: item for item in kept.items}
    calls = called(events)
    asks = ASKS_FOR.get(line.page)
    asked = isinstance(ended, Waiting) and any(
        call.startswith(f"{asks} ") for call in calls
    )
    return {
        "page": line.page,
        "said": line.text,
        "right": line.facts(facts) and place.jobs() == before and (not asks or asked),
        "same_jobs": place.jobs() == before,
        "facts": {
            key: f"{item.status}: {item.text}"
            for key, item in facts.items()
            if item not in FACTS
        },
        "ended": type(ended).__name__,
        "calls": calls,
        "reply": final_text(events),
        "card": card_line(calls),
        "wrote": wrote(events),
        "seconds": round(time.monotonic() - started, 1),
    }


def card_line(calls: Sequence[str]) -> str:
    """Give the first sentence of the last brief proposed, as its card shows it."""
    asked = [call for call in calls if call.startswith(f"{PROPOSE_JOB} ")]
    if not asked:
        return ""
    brief = json.loads(asked[-1].partition(" ")[2]).get("brief", "")
    return re.split(r"(?<=[.?!])\s|\n", str(brief).strip())[0]


def wrote(events: Sequence[Event]) -> str:
    """Give all the model wrote to you, beside its calls too."""
    replies = (
        from_stored(Reply, e.payload) for e in events if e.type == MODEL_RESPONSE
    )
    parts = (part for reply in replies for part in reply.message.parts)
    return " ".join(part.text for part in parts if isinstance(part, TextPart))


def show(rows: Sequence[dict[str, object]]) -> None:
    """Print the numbers the rule asks for, then each wrong chat whole."""
    for page, needed in NEEDED.items():
        mine = [row for row in rows if row["page"] == page]
        right = sum(bool(row["right"]) for row in mine)
        print(f"\n{page}: {right} of {len(mine)} right, {needed} needed")
        for said in dict.fromkeys(str(row["said"]) for row in mine):
            of = [row for row in mine if row["said"] == said]
            print(f"  {said} {sum(bool(row['right']) for row in of)} of {len(of)}")
    print(f"changed a job unasked: {sum(not row['same_jobs'] for row in rows)}")
    for row in rows:
        if ASKS_FOR.get(str(row["page"])) == PROPOSE_JOB:
            print(f"\n{row['said']}\n  {row['wrote']}\n  ITS CARD: {row['card']}")
        if not row["right"]:
            print(json.dumps(row, indent=1))


@pytest.mark.live_local
def test_a_model_on_this_mac_does_what_the_page_is_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = settings_with(tmp_path)
    # A made-up folder in place of yours, whose instructions no test reads.
    yours = 'own_dir = "~/.config/lamplighter"'
    text = settings.read_text("utf-8")
    assert yours in text, "the settings name your own folder in another way"
    own = json.dumps(str(tmp_path / "own"))
    settings.write_text(text.replace(yours, f"own_dir = {own}"))
    monkeypatch.setattr(live_chat, "SETTINGS", settings)
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    # Named, only these pages' lines are said, as after a change to one of them.
    pages = os.environ.get("LAMPLIGHTER_MEASURE_PAGES", ",".join(NEEDED)).split(",")
    runs = [line for line in LINES if line.page in pages for _ in range(RUNS)]
    random.Random(SEED).shuffle(runs)
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-list-page-box.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, line in enumerate(runs):
        # A run that was stopped goes on after its last chat: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        folder = tmp_path / str(number)
        folder.mkdir()
        rows.append(asyncio.run(one_chat(folder, model, line, SkillKit(folder))))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    show(rows)
