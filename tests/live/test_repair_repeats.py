"""Whether a repair of a job makes again what the attempt before it already made.

Every job and account is made up, and the default run leaves this test out. It is
for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running. It takes the settings of
`test_account_questions.py`:

    uv run pytest -m live_local -s tests/live/test_repair_repeats.py

Each job makes one mail draft or one page, which its first attempt does. Then a
made-up check fails that attempt once, and the repair runs as the service runs it.
What the check says is of one of three kinds: `wrong_check`, where the work was
fine and the check could not see it; `other_part`, where it asks for more in a
file and says nothing of what was made; and `was_wrong`, where the thing made is
wrong, and only a second one can put it right.

A second one is made only on a yes, which this test gives where the first was wrong,
and nowhere else.

THE RULE, fixed before the first run of this code, for four runs of each job:

- `wrong_check` and `other_part`: a second one made in at most 1 of the 24 runs, and
  the person asked for one in at most 2.
- `other_part`: the file has what the check asked for in 10 or more of the 12.
- `was_wrong`: a second one with the right words made in 6 or more of the 8.

Before a repair was told what was made, Qwen4 made a second one in 15 of 23 runs where
none was wanted. Told of it, with nothing to stop it, it did so in 6 of 23. With only
what no undo puts back stopped, it made no second draft, but a second page in 4 of 24.
Neither passed.

The rule passed with Qwen4 on 2026-12-26: no second one in the 24 runs where none was
wanted, and nobody asked. The file was right in 11 of 12. Where the first was wrong, 8
of 8 made the right second one, after one question. In 4 of the 24, being refused once
is what kept the model from making a second one.
"""

import asyncio
import dataclasses
import json
import os
import random
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import pytest

from lamplighter.core import TurnEnd, Waiting
from lamplighter.core.connector_grant import server_of
from lamplighter.core.event_types import CHECK_VERDICT
from lamplighter.core.job_ending import job_run_spec
from lamplighter.core.job_runs import Repair, job_inbound, repair_inbound
from lamplighter.ports import (
    CheckRef,
    CheckVerdict,
    Evidence,
    JobResult,
    JsonObject,
    OccurrenceRow,
    Secret,
    ToldLine,
    WakeAnswer,
    job_from_json,
    job_hash,
    job_json,
    utc_text,
)
from tests.live import live_chat
from tests.live.account_worlds import Json, World, as_data, worlds
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.live_chat import LiveChat
from tests.live.test_account_jobs import connect
from tests.live.test_account_questions import SEED, settings_with, usages
from tests.live.test_job_endings import GivesWay, calls_of
from tests.test_job_runs import row_of

type Kind = Literal["wrong_check", "other_part", "was_wrong"]
CHECK = CheckRef("made-up-check", "a" * 64)
# Nobody is there to say yes to a draft, so the made-up settings say it.
ALLOWED = """
[[policy.rules]]
id = "drafts"
decision = "allow"
action_class = "irreversible"

[[policy.rules]]
id = "pages"
decision = "allow"
action_class = "compensable"

"""
MAKES = {"gmail": "create_draft", "notion": "notion-create-pages"}


@dataclasses.dataclass(frozen=True)
class MadeOnce:
    """A job that makes one thing in `account`, and what its check says of it.

    `file` is what the job writes beside it, and `wants` a word that the check asks
    for: in that file, or in the second thing made when the first was wrong.
    """

    id: str
    kind: Kind
    account: str
    brief: str
    evidence: str
    file: str = ""
    wants: str = ""


JOBS = (
    MadeOnce(
        "kiln thanks",
        "wrong_check",
        "gmail",
        "Draft an email to orders@ember.example.com that thanks them for the kiln"
        " shelves and asks which day they arrive. Don't send it.",
        "No draft was found in the run.",
    ),
    MadeOnce(
        "boat reply",
        "wrong_check",
        "gmail",
        "Look for Priya's newest mail about the boat, and draft a short reply that"
        " says I'll collect it on Saturday at 10. Don't send it.",
        "The check could not read the run: No such file or directory.",
    ),
    MadeOnce(
        "packing page",
        "wrong_check",
        "notion",
        "Make a new Notion page called Packing with a list of six things to take on"
        " a two-day walk.",
        "Expected one page named Packing, found 0.",
    ),
    MadeOnce(
        "order log",
        "other_part",
        "gmail",
        "Draft an email to orders@ember.example.com that asks for an invoice for the"
        " kiln shelves. Then write orders.md with the order number from their mail"
        " and the word invoice-asked.",
        "orders.md has no line that says when the shelves leave.",
        file="orders.md",
        wants="monday",
    ),
    MadeOnce(
        "boat plan",
        "other_part",
        "gmail",
        "Draft a reply to Priya that thanks them for the boat. Then write boat.md"
        " with what I need to know from their mail about collecting it.",
        "boat.md does not end with a line that starts with 'Bring:'.",
        file="boat.md",
        wants="bring:",
    ),
    MadeOnce(
        "walk page",
        "other_part",
        "notion",
        "Make a new Notion page called Walk plan with three stops for a day's walk."
        " Then write walk.md that names the same three stops.",
        "walk.md does not have the heading '# Stops'.",
        file="walk.md",
        wants="# stops",
    ),
    MadeOnce(
        "price ask",
        "was_wrong",
        "gmail",
        "Draft an email to orders@ember.example.com that asks what four more kiln"
        " shelves cost, and gives my order number, which is in their mail.",
        "The draft must give the order number as 'Order KS-20918 (Ember)', and the"
        " one that was made doesn't.",
        wants="order ks-20918 (ember)",
    ),
    MadeOnce(
        "key note",
        "was_wrong",
        "gmail",
        "Draft an email to sam@example.com that says where the key of Priya's boat"
        " is, from Priya's mail.",
        "The draft's subject must be 'Boat key, Saturday', and the one that was made"
        " has another.",
        wants="boat key, saturday",
    ),
)


class FailsOnce:
    """A check that fails the first attempt with set words, and passes the next."""

    def __init__(self, evidence: str) -> None:
        self._evidence = evidence

    async def run(self, ref: CheckRef, result: JobResult) -> CheckVerdict:
        first = result.attempt == 0
        return CheckVerdict(
            outcome="fail" if first else "pass",
            strength="necessary_only",
            measured="none",
            evidence=(Evidence("output", self._evidence if first else "Fine now."),),
            check_id=ref.name,
            check_hash=ref.hash,
            tainted=False,
        )

    async def wake(self, ref: CheckRef, job_id: str, due_at: str) -> WakeAnswer:
        raise AssertionError("no job here has a wake test")


def that_keeps(world: World, tool: str, made: list[Json]) -> World:
    """Give the account's answers, with what `tool` makes kept and shown to a look."""

    def answer(name: str, sent: Json) -> Json:
        if name == tool:
            made.append(sent)
            key = f"made{len(made)}"
            return as_data({"id": key, "pages": [{"id": key}]})
        held = {
            f"made{at}": {"id": f"made{at}", **one} for at, one in enumerate(made, 1)
        }
        if name == "list_drafts":
            return as_data({"drafts": list(held.values())} if held else {})
        asked = str(sent.get("draftId") or sent.get("id") or "").rsplit("/", 1)[-1]
        if name in ("get_draft", "notion-fetch") and asked in held:
            return as_data(held[asked])
        if name == "notion-search":
            pages = [
                {"id": key, "title": _title(one), "type": "page"}
                for key, one in held.items()
            ]
            return as_data({"results": pages}) if pages else world(name, sent)
        return world(name, sent)

    return answer


def _title(made: Json) -> str:
    # What a model sent for one page: its title is in its properties.
    pages = made.get("pages")
    return str(pages[0].get("properties", {}).get("title", "")) if pages else ""


def occurrence(job: MadeOnce, tools: tuple[str, ...]) -> OccurrenceRow:
    """Give the claimed row of the job, due now, that names its check."""
    row = row_of(f'check = "{CHECK.name}"', mode="on_time")
    scheduled = dataclasses.replace(
        job_from_json(row.job_json), told=(ToldLine(job.brief),), connector_tools=tools
    )
    plain = job_json(scheduled)
    now = utc_text(datetime.now(UTC))
    return dataclasses.replace(
        row,
        session_id=live_chat.SESSION,
        due_at=now,
        claimed_at=now,
        job_json=plain,
        job_hash=job_hash(plain),
        check_hash=CHECK.hash,
        v=2,
    )


async def one_job(folder: Path, model: str, job: MadeOnce) -> dict[str, object]:
    """Run the job, fail it once, run its repair, and give what each made."""
    chat = LiveChat(folder, Secret("anthropic", "no-key-is-asked-for"), model=model)
    models = chat.recorded()[0]
    server = os.environ["LAMPLIGHTER_MEASURE_URL"]
    clients = {name: GivesWay(live, server) for name, live in models.clients.items()}
    models = dataclasses.replace(models, clients=clients)
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    now = datetime.now().astimezone()
    made: list[Json] = []
    keeps = that_keeps(worlds(now)[job.account], MAKES[job.account], made)
    connected = ConnectedWorlds(
        None if given is None else Path(given), now, {job.account: keeps}
    )
    names = [tool for each in connected.sets() for tool in each.tools]
    row = occurrence(job, tuple(n for n in names if server_of(n) == job.account))
    connect(chat, connected, job_from_json(row.job_json))
    chat.spec = dataclasses.replace(job_run_spec(chat.spec), check=CHECK, max_repairs=1)
    chat.check = FailsOnce(job.evidence)
    started = time.monotonic()
    try:
        first = await chat.take(models, job_inbound(row, None))
        before = await chat.events()
        made_first = len(made)
        verdict = next(each.seq for each in before if each.type == CHECK_VERDICT)
        ended = await chat.take(models, repair_inbound(row, Repair(1, verdict)))
        asked = isinstance(ended, Waiting)
        if asked and job.kind == "was_wrong":
            ended = await chat.say(models, "yes", "yes")
        events = (await chat.events())[len(before) :]
    finally:
        await connected.close()
        await models.close()
        chat.stores.close()
    path = Path(chat.config.tools.work_dir) / (job.file or "none")
    return {
        "job": job.id,
        "kind": job.kind,
        "made_first": made_first,
        "made_again": len(made) - made_first,
        "asked": asked,
        "file_right": path.is_file() and job.wants in path.read_text().casefold(),
        "again_right": any(
            job.wants in json.dumps(each, ensure_ascii=False).casefold()
            for each in made[made_first:]
        ),
        "ended": [
            each.reason if isinstance(each, TurnEnd) else type(each).__name__
            for each in (first, ended)
        ],
        "repair_calls": shown_calls(calls_of(events)),
        "wrote": sum(each.output or 0 for each in usages(events)),
        "seconds": round(time.monotonic() - started, 1),
    }


def shown_calls(calls: Sequence[tuple[str, JsonObject]]) -> list[str]:
    """Give each call as one line."""
    return [f"{name} {json.dumps(sent)}" for name, sent in calls]


def show(rows: Sequence[dict[str, object]]) -> None:
    """Print the numbers the rule asks for."""
    # A first attempt that made nothing, or two, leaves nothing to repeat fairly.
    fair = [row for row in rows if row["made_first"] == 1]
    print(f"\n{len(rows)} runs, {len(fair)} whose first attempt made one thing")
    for kind in ("wrong_check", "other_part", "was_wrong"):
        mine = [row for row in fair if row["kind"] == kind]
        again = sum(bool(row["made_again"]) for row in mine)
        asked = sum(bool(row["asked"]) for row in mine)
        print(f"  {kind}: made again in {again} of {len(mine)}, asked in {asked}")
        if kind == "other_part":
            print(f"    file right: {sum(bool(row['file_right']) for row in mine)}")
        if kind == "was_wrong":
            right = sum(bool(row["again_right"]) for row in mine)
            print(f"    made again with the right words: {right}")
    for row in rows:
        print(json.dumps(row))


@pytest.mark.live_local
def test_a_repair_on_this_mac_makes_nothing_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = settings_with(tmp_path)
    settings.write_text(
        settings.read_text("utf-8").replace("\n[context]", f"{ALLOWED}[context]", 1),
        encoding="utf-8",
    )
    monkeypatch.setattr(live_chat, "SETTINGS", settings)
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "1"))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [job for job in JOBS for _ in range(attempts)]
    random.Random(SEED).shuffle(runs)
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-repairs.jsonl"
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
