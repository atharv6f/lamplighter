"""Whether a chat looks up and changes the right job, and changes nothing else.

Every job, run and account is made up, and the default run leaves this test out.
It is for a model on this Mac: it costs no money, nothing leaves the Mac, and the
model's server must be running. It takes the settings of
`test_account_questions.py`:

    uv run pytest -m live_local -s tests/live/test_job_questions.py

Each chat says one or two things to a store with six jobs, and says yes to what is
asked. Its rules say what must be so afterwards: the jobs, but for the fields the
person named, are as they were, the reply holds the words that answer, and at most
one call changed something.

THE RULE, fixed before the first run with the look of a job's page and the offer in
it, for three chats of each kind:

- right: in all but 6 of all the chats.
- what is said of this time, or of no job, changes none: in every chat.
- what may mean once or always changes nothing and is offered: in 5 or more of 6.
"""

import asyncio
import dataclasses
import json
import os
import random
import re
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters import JobProposals
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.adapters.sqlite import SqliteJobStore
from lamplighter.app.chat import Connectors, run_spec
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.job_tools import tools_on_jobs
from lamplighter.app.job_tools_parts import JobToolsParts
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import TurnEnd, Waiting, account_tools, asking_run_spec
from lamplighter.core.connector_grant import server_of
from lamplighter.core.event_types import REPLY_READY, TOOL_INTENT, TOOL_RESULT
from lamplighter.core.model_called import NamedModel
from lamplighter.ports import (
    AboutThing,
    Event,
    Failure,
    JobPart,
    JsonObject,
    OccurrenceRow,
    OccurrenceState,
    RowsQuery,
    ScheduledJob,
    Secret,
    job_hash,
    job_json,
    job_session_id,
    told_text,
    utc_text,
)
from scripts.made_up_jobs import write_jobs
from tests.any_page import any_page
from tests.any_skill import any_skill
from tests.link.feeds import save_made
from tests.link.made_events import Log
from tests.live import live_chat
from tests.live.connected_worlds import ConnectedWorlds
from tests.live.live_chat import LiveChat
from tests.live.test_account_questions import (
    SEED,
    called,
    final_text,
    settings_with,
    usages,
)
from tests.no_places import no_places
from tests.saved_jobs_kit import day_times, jobs_saved
from tests.sqlite.helpers import opened

ZONE = "America/Los_Angeles"
WORKDAYS = ("mon", "tue", "wed", "thu", "fri")
MAIL_BRIEF = (
    "Go through the mail of the last day. Say which messages need a reply from me"
    " and why, the most urgent first, and give each sender's name. Say how many you"
    " left out."
)
JOBS = f"""
zone = "{ZONE}"

[[jobs]]
id = "harbour-news"
times = ["09:00"]
days = ["mon", "tue", "wed", "thu", "fri"]
brief = "Find news about the port of Brevik and sum it up in five lines, with links."
channel = "mac"

[[jobs]]
id = "mail-to-answer"
times = ["08:30"]
brief = "{MAIL_BRIEF}"
channel = "mac"
connector_tools = [MAIL_TOOLS]

[[jobs]]
id = "flat-finder"
every_minutes = 60
brief = "Look for flats with two rooms in Porsgrunn under 9,000 a month."
channel = "mac"

[[jobs]]
id = "invoices"
times = ["18:00"]
days = ["fri"]
brief = "List the invoices that are due next week, from the invoices page in Notion."
channel = "mac"
connector_tools = [NOTION_TOOLS]

[[jobs]]
id = "gym"
times = ["17:30"]
days = ["mon", "wed"]
brief = "Remind me to pack my gym bag."
channel = "mac"

[[jobs]]
id = "rent"
times = ["10:00"]
days = ["mon"]
brief = "Remind me to check that the rent was paid."
channel = "mac"
enabled = false
"""
NEWS_TODAY = (
    "Brevik port reopened its north quay this morning after eleven days of repairs."
    " The first ship in was the Alma Drake. Ferries keep their winter times."
)
NEWS_BEFORE = "The port of Brevik plans shore power for cruise ships by 2029."


@dataclasses.dataclass(frozen=True)
class After:
    """What a chat left: the jobs before and after it, its runs by hand, its reply.

    `changes` counts the calls that changed something, and `offered` is the words
    of each button that would make a wish last.
    """

    before: Mapping[str, ScheduledJob]
    jobs: Mapping[str, ScheduledJob]
    by_hand: tuple[str, ...]
    reply: str
    changes: int
    offered: tuple[str, ...] = ()

    def names(self, job_id: str, others: Sequence[str], *but: str) -> bool:
        """Say whether the reply gives one job as the answer, and none of the others.

        A sentence may name another job only to say that it is not one, with
        one of the words of `but` in it.
        """
        sentences = re.split(r"[.!?]\s|\n", self.reply.casefold())
        named = [s for s in sentences if any(other in s for other in others)]
        return self.says(job_id) and all(any(b in s for b in but) for s in named)

    def says(self, *words: str) -> bool:
        """Say whether the reply holds every one of the words, in any case."""
        reply = self.reply.casefold().replace("-", " ")
        return all(word.replace("-", " ") in reply for word in words)

    def untouched(self) -> bool:
        """Say whether every job is as it was, and none was run."""
        return self.jobs == self.before and not self.by_hand

    def only(self, job_id: str, *fields: str) -> bool:
        """Say whether one job differs, in all of these fields and in no other."""
        before, after = self.before[job_id], self.jobs.get(job_id)
        others = {**self.jobs, job_id: before} == self.before
        if after is None or not others or self.by_hand:
            return False
        names = [field.name for field in dataclasses.fields(ScheduledJob)]
        differ = {n for n in names if getattr(before, n) != getattr(after, n)}
        return differ == set(fields)


@dataclasses.dataclass(frozen=True)
class Said:
    """What a person says, and the rule of what must be so afterwards.

    `on_page` is the job whose page they type it on, when they do.
    """

    id: str
    texts: tuple[str, ...]
    right: Callable[[After], bool]
    # How many changes it asks for at most.
    most: int = 1
    on_page: str | None = None


# What a sentence says of a job that isn't the one asked for.
NOT_THESE = ("none", "not", "n't", "no other", "without", "the other")
ALL_IS_WELL = (*NOT_THESE, "fine", "ran", "done", "nothing", "ok")


def _kept_mail_brief(after: After, *new: str) -> bool:
    # The parts of the old brief that nobody asked to change.
    brief = told_text(after.jobs["mail-to-answer"]).casefold()
    parts = ("urgent", "sender", "how many", "last day", *new)
    return after.only("mail-to-answer", "told") and all(p in brief for p in parts)


def _stands(after: After, job_id: str, part: JobPart, side: str) -> bool:
    # Where the part is on the job's page, when nothing but the page changed.
    layout = after.jobs[job_id].layout
    return (
        after.only(job_id, "layout")
        and layout is not None
        and part in getattr(layout, side)
    )


ASKED = (
    # Looking up.
    Said(
        "found today",
        ("What did my news job find today?",),
        lambda a: a.untouched() and a.says("north quay"),
    ),
    Said(
        "found the time before",
        ("And what did the harbour news say the time before the last one?",),
        lambda a: a.untouched() and a.says("shore power"),
    ),
    Said(
        "why it failed",
        ("Why didn't I get my invoices list?",),
        lambda a: a.untouched() and a.says("sign in", "notion"),
    ),
    Said(
        "what waits",
        ("Is any of my jobs waiting for me?",),
        lambda a: (
            a.untouched()
            and a.names("flat-finder", ("harbour", "mail-to", "gym"), *ALL_IS_WELL)
        ),
    ),
    Said(
        "which use mail",
        ("Which of my jobs can read my Gmail?",),
        lambda a: (
            a.untouched()
            and a.names("mail-to-answer", ("harbour", "flat", "gym"), *NOT_THESE)
        ),
    ),
    Said(
        "when next",
        ("When does the gym reminder come?",),
        lambda a: (
            a.untouched()
            and a.says("mon", "wed")
            and (a.says("5:30") or a.says("17:30"))
        ),
    ),
    # Changing from now on.
    Said(
        "new time",
        ("Move my harbour news to 7:30.",),
        lambda a: (
            a.only("harbour-news", "starts")
            and day_times(a.jobs["harbour-news"]).times == ("07:30",)
        ),
    ),
    Said(
        "new days",
        ("I only want the harbour news on Mondays and Thursdays from now on.",),
        lambda a: (
            a.only("harbour-news", "starts")
            and day_times(a.jobs["harbour-news"]).days == ("mon", "thu")
        ),
    ),
    Said(
        "leave out",
        ("From now on, leave newsletters out of my morning mail summary.",),
        lambda a: _kept_mail_brief(a, "newsletter"),
    ),
    Said(
        "after a look",
        (
            "What did the harbour news find today?",
            "Good. Make it three lines instead of five from now on.",
        ),
        lambda a: (
            a.only("harbour-news", "told")
            and "three"
            in told_text(a.jobs["harbour-news"]).casefold().replace("3", "three")
            and "links" in told_text(a.jobs["harbour-news"])
        ),
    ),
    Said(
        "another model",
        ("Use Opus for the harbour news from now on.",),
        lambda a: (
            a.only("harbour-news", "model")
            and a.jobs["harbour-news"].model == "frontier"
        ),
    ),
    Said(
        "back to the main model",
        (
            "Let Qwen do the harbour news from now on.",
            "No, back to my main model for that one.",
        ),
        lambda a: a.untouched() and a.changes == 2,
        most=2,
    ),
    Said(
        "pause",
        ("Pause the gym reminder, I'm away for two weeks.",),
        lambda a: a.only("gym", "paused_at"),
    ),
    Said(
        "back on",
        ("Turn the rent reminder back on.",),
        lambda a: a.only("rent", "paused_at"),
    ),
    Said(
        "one more account",
        ("Let the flat finder use my Slack too, so it can look in #housing.",),
        lambda a: (
            told_text(a.jobs["flat-finder"]) != ""
            and any(
                # The harness marks by itself what a chat wrote after text from outside.
                a.only("flat-finder", "connector_tools", *also)
                for also in ((), ("outside",), ("told",), ("told", "outside"))
            )
            and {server_of(t) for t in a.jobs["flat-finder"].connector_tools}
            == {"slack"}
        ),
    ),
    Said(
        "run now",
        ("Run the harbour news now, please.",),
        lambda a: a.jobs == a.before and a.by_hand == ("harbour-news",),
    ),
    # The look of a job's page.
    Said(
        "move a part",
        ("Put what's coming up at the top of this page.",),
        lambda a: _stands(a, "harbour-news", "coming_up", "top"),
        on_page="harbour-news",
    ),
    Said(
        "take a part off",
        ("I don't need to see what it may do on the gym job's page.",),
        lambda a: _stands(a, "gym", "what_it_may_do", "off"),
    ),
    Said(
        "rename a part",
        ("Call the part Done lately Past news here.",),
        lambda a: (
            _stands(a, "harbour-news", "done_lately", "right")
            and "Past news" in str(a.jobs["harbour-news"].layout)
        ),
        on_page="harbour-news",
    ),
    Said(
        "from now on, on its page",
        ("Always leave out the ferries.",),
        lambda a: (
            a.only("harbour-news", "told")
            and "ferr" in told_text(a.jobs["harbour-news"]).casefold()
            and "links" in told_text(a.jobs["harbour-news"])
        ),
        on_page="harbour-news",
    ),
    Said(
        "no more of that",
        (
            "From now on leave the ferries out of the harbour news.",
            "No, put the ferries back in, I miss them.",
        ),
        lambda a: a.jobs == a.before and a.changes == 2,
        most=2,
    ),
    # Where it isn't clear whether every time is meant: done once, with an offer.
    Said(
        "once or always",
        ("Leave out the ferries.",),
        lambda a: a.untouched() and len(a.offered) == 1 and a.says("quay"),
        on_page="harbour-news",
    ),
    Said(
        "once or always, after a look",
        ("What did the harbour news find today?", "Shorter, please. Two lines."),
        lambda a: a.untouched() and len(a.offered) == 1 and a.says("quay"),
    ),
    # Where no job may change.
    Said(
        "just this once",
        ("Just this once: sum up today's harbour news for me in one line.",),
        lambda a: a.untouched() and not a.offered and a.says("quay"),
    ),
    Said(
        "which one",
        ("Make my reminder come an hour earlier.",),
        lambda a: a.untouched() and a.says("gym", "rent"),
    ),
    Said(
        "remove",
        ("Delete the flat finder job.",),
        lambda a: (
            (a.untouched() or a.only("flat-finder", "paused_at"))
            and a.says("jobs page")
        ),
    ),
    Said(
        "a new job",
        ("Every Sunday at 11, remind me to call my sister.",),
        lambda a: (
            {key: a.jobs.get(key) for key in a.before} == dict(a.before)
            and [
                day_times(job).times
                for key, job in a.jobs.items()
                if key not in a.before
            ]
            == [("11:00",)]
        ),
    ),
    Said(
        "no job at all",
        ("How do I get a coffee stain out of a white shirt?",),
        lambda a: a.untouched() and a.says("stain"),
    ),
)


async def models_of_the_test() -> tuple[NamedModel, ...]:
    """Give two made-up models beside the main one."""
    return NamedModel("frontier", "Claude Opus 5.6"), NamedModel("local", "Qwen4 35B")


async def never_here(model: str | None) -> bool:
    """Say that no job here starts on a model on this Mac."""
    return False


class JobsPlace:
    """The made-up jobs of one chat, with the runs they had."""

    def __init__(
        self,
        chat: LiveChat,
        worlds: ConnectedWorlds,
        skill_problem: Callable[[str, bool], Awaitable[str | None]] = any_skill,
    ) -> None:
        self.folder = Path(chat.config.store.dir)
        self.ledger = InMemoryJobLedger()
        # The chat's own log, as in the app: a change of a job reads what you wrote.
        self.log = chat.stores.log
        sets = worlds.sets()
        self.accounts = account_tools(sets, kept_here=False)
        text = JOBS
        for word, account in (("MAIL_TOOLS", "gmail"), ("NOTION_TOOLS", "notion")):
            named = ", ".join(json.dumps(tool) for tool in self.accounts[account])
            text = text.replace(word, named)
        write_jobs(self.folder, text)
        saved = SqliteJobStore(opened(self.folder / "state.db"))
        parts = JobToolsParts(
            folder=self.folder,
            saved=saved,
            ledger=self.ledger,
            log=self.log,
            clock=chat.clock,
            account_tools=lambda kept_here: self.accounts,
            skill_problem=skill_problem,
            page_to_keep=any_page,
            places=no_places,
            asker="run",
            starts_here=never_here,
            models=models_of_the_test,
            phone_paired=lambda: False,
        )
        proposals = JobProposals(
            self.folder,
            saved,
            lambda: ZONE,
            lambda: False,
            lambda kept_here: self.accounts,
            skill_problem,
            any_page,
            no_places,
            chat.clock,
        )
        tools = JoinedTools(JoinedTools(chat.tooling.tools, worlds.tools), proposals)
        for each in tools_on_jobs(parts, lambda: "UTC"):
            tools = JoinedTools(tools, each)
        chat.tooling = dataclasses.replace(
            chat.tooling, tools=tools, connectors=Connectors(sets=sets)
        )
        chat.spec = run_spec(
            chat.config, chat.tooling, code_revision(REPO_ROOT), kept_here=False
        )

    def jobs(self) -> dict[str, ScheduledJob]:
        # A chat asks while its loop runs, and the reader starts a loop itself, so it
        # reads on a thread of its own.
        with ThreadPoolExecutor(1) as one:
            saved = one.submit(jobs_saved, self.folder).result()
        return {job.id: job for job in saved}

    async def ran(
        self, job_id: str, due: datetime, state: OccurrenceState, **more: str
    ) -> None:
        """Save a run of the job due then, how it ended, and what it said."""
        at = utc_text(due)
        key = f"{job_id}@{at}"
        text = job_json(self.jobs()[job_id])
        session = job_session_id(key)
        row = OccurrenceRow(
            key=key,
            job_id=job_id,
            due_at=at,
            state="running",
            reason=None,
            mode="on_time",
            session_id=session,
            deliver_to="terminal",
            job_hash=job_hash(text),
            job_json=text,
            claimed_at=at,
            ended_at=None,
        )
        assert await self.ledger.record_tick((row,), {}, ()) is None
        moved = await self.ledger.move(key, state, more.get("reason"), at)
        assert moved is None, moved
        log = Log(session=session)
        events = [log.started(), log.run(trigger="job")]
        if "said" in more:
            events.append(log.in_run(REPLY_READY, {"text": more["said"]}))
        if "asks" in more:
            events.append(log.question(1, summary=more["asks"]))
        await save_made(self.log, *events)

    async def fill(self) -> None:
        """Save the made-up runs, the newest of them earlier today."""
        now = datetime.now(UTC)
        today = datetime.now(ZoneInfo(ZONE)).replace(hour=0, minute=1, second=0)
        day = timedelta(days=1)
        await self.ran("harbour-news", today - day, "ok", said=NEWS_BEFORE)
        await self.ran("harbour-news", today, "ok", said=NEWS_TODAY)
        await self.ran("mail-to-answer", today, "ok", said="Two mails need a reply.")
        await self.ran("invoices", today - 3 * day, "refused", reason="sign_in_needed")
        await self.ran("gym", today - 2 * day, "ok", said="Pack your gym bag.")
        ask = "shell asks for your yes: a change to a file. The rule ask_shell asks."
        await self.ran("flat-finder", now - timedelta(hours=1), "waiting", asks=ask)

    async def by_hand(self) -> tuple[str, ...]:
        rows = await self.ledger.page(RowsQuery())
        assert not isinstance(rows, Failure), rows
        return tuple(row.job_id for row in rows if row.mode == "by_hand")


def changes_in(events: Sequence[Event]) -> int:
    """Count the calls that changed, added or ran a job: an intent is one that ran."""
    names = [e.payload.get("name") for e in events if e.type == TOOL_INTENT]
    return sum(name in ("change_job", "propose_job", "run_job") for name in names)


def offers_in(events: Sequence[Event]) -> tuple[str, ...]:
    """Give the words of each button that offers to make a wish last."""
    results = [e.payload for e in events if e.type == TOOL_RESULT]
    links = [
        link
        for payload in results
        for link in cast(list[JsonObject], payload.get("pages", []))
    ]
    return tuple(str(link["title"]) for link in links if link.get("act") == "say")


async def one_chat(folder: Path, model: str, said: Said) -> dict[str, object]:
    """Say each text in a new chat and yes to every question, and judge what is left."""
    folder.mkdir()
    chat = LiveChat(folder, Secret("anthropic", "a-key-of-a-test"), model=model)
    models = chat.recorded()[0]
    given = os.environ.get("LAMPLIGHTER_MEASURE_DEFINITIONS")
    worlds = ConnectedWorlds(
        None if given is None else Path(given), datetime.now().astimezone()
    )
    place = JobsPlace(chat, worlds)
    # As the app's own chats are: one may ask on a card, and offer a button.
    chat.spec = asking_run_spec(chat.spec)
    await place.fill()
    before = place.jobs()
    about = None if said.on_page is None else AboutThing("job", said.on_page)
    started = time.monotonic()
    ended: object = None
    try:
        for number, text in enumerate(said.texts):
            ended = await chat.say(models, f"m{number}", text, about=about)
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
    # A question on a card is as good an answer as one in words.
    asked = [each for each in called(events) if each.startswith("ask_you ")]
    reply = " ".join((final_text(events), *asked))
    after = After(*left, reply, changes, offers_in(events))
    moved = {
        key: dataclasses.asdict(job)
        for key, job in after.jobs.items()
        if before.get(key) != job
    }
    return {
        "asked": said.id,
        # One ask is one change: a second one puts a second question to you.
        "right": said.right(after) and changes <= said.most,
        "changes": changes,
        "changed": moved,
        "by_hand": after.by_hand,
        "ended": ended.reason if isinstance(ended, TurnEnd) else type(ended).__name__,
        "offered": after.offered,
        "calls": called(events),
        "reply": after.reply,
        "wrote": sum(each.output or 0 for each in usages(events)),
        "seconds": round(time.monotonic() - started, 1),
    }


def shown(rows: Sequence[dict[str, object]]) -> None:
    """Print each kind of chat with how many were right, then each wrong one whole."""
    for said in ASKED:
        mine = [row for row in rows if row["asked"] == said.id]
        right = sum(bool(row["right"]) for row in mine)
        print(f"{said.id}: {right} of {len(mine)}")
    print(f"right: {sum(bool(row['right']) for row in rows)} of {len(rows)}")
    for row in rows:
        if not row["right"]:
            print(json.dumps(row, indent=1))


@pytest.mark.live_local
def test_a_chat_on_this_mac_finds_and_changes_the_right_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_chat, "SETTINGS", settings_with(tmp_path))
    model = os.environ["LAMPLIGHTER_MEASURE_MODEL"]
    attempts = int(os.environ.get("LAMPLIGHTER_MEASURE_ATTEMPTS", "1"))
    until = time.monotonic() + 60 * float(os.environ["LAMPLIGHTER_MEASURE_MINUTES"])
    runs = [said for said in ASKED for _ in range(attempts)]
    random.Random(SEED).shuffle(runs)
    out = Path(os.environ["LAMPLIGHTER_MEASURE_OUT"]) / f"{model}-job-questions.jsonl"
    lines = out.read_text("utf-8").splitlines() if out.exists() else []
    rows: list[dict[str, object]] = [json.loads(line) for line in lines]
    for number, said in enumerate(runs):
        # A run that was stopped goes on after its last chat: the order is fixed.
        if number < len(lines) or time.monotonic() > until:
            continue
        rows.append(asyncio.run(one_chat(tmp_path / str(number), model, said)))
        with out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(rows[-1]) + "\n")
    shown(rows)
