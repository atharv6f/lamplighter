"""Finds, with code only, what a chat could offer after a reply.

A first version of the idea, for measuring it. The app does not use it.
"""

import re
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
ACCOUNTS = {
    "gmail": r"\b(gmail|(e-?)?mails?|inbox)\b",
    "calendar": r"\bcalendars?\b",
    "notion": r"\bnotion\b",
    "slack": r"\bslack\b",
    "github": r"\bgithub\b",
}
MONTHS = [f"{date(2026, number, 1):%B}" for number in range(1, 13)]
# Words too common to say that two requests are about the same thing.
COMMON = frozenset(
    re.findall(
        r"\w+",
        """
a about all am an and any anything are as at be been by can could did do does
for  from get give had has have how i if in is it its like list me my new no not
of on  one or our out please show so some tell than that the their them then
there these  they this to up us was we were what when which who why will with
would you your  yet now again another
""",
    )
)
ABOUT_THEM = re.compile(r"\b(i|i'm|i've|i'd|my|we|we're|our|us)\b", re.I)
CHANGED = re.compile(r"\b(now|moved|switched|since|changed|no longer|anymore)\b", re.I)
# Said of today, so not a lasting fact about them.
OF_TODAY = re.compile(
    r"\b(today|tonight|yesterday|tomorrow|this (morning|afternoon|evening|week))\b",
    re.I,
)
# Said of a piece of work that goes on or ends, so not of something to repeat.
GOES_ON_OR_ENDS = re.compile(
    r"\b(again|still|yet|once more|one more|final|finally|"
    r"last(?! (night|week|month|year|[a-z]+day)))\b",
    re.I,
)
CORRECTS = re.compile(
    r"\b(no|not|wrong|instead|again|too|rather|always|never|leave out|left out|"
    r"first|last time|next time|from now on|in future|missing|should)\b",
    re.I,
)
# The kinds that save something they typed, as `remember` does too.
SAVES_THEIR_WORDS = ("replace_fact", "change_job", "change_skill")
# Both are about one job, so a no to one is a no to the other.
ABOUT_A_JOB = ("change_job", "check")
# A reply that says no or not yet. The model is told only that, never the reply.
NOT_YET = re.compile(r"\b(no|not|none|still|yet)\b|n't\b", re.I)


@dataclass(frozen=True)
class Past:
    """One message of an earlier chat, and what that chat used."""

    day: date
    used: str
    text: str


@dataclass(frozen=True)
class Chat:
    """A made-up chat, what the app knows around it, and the right answer."""

    group: str
    who: str
    said: tuple[str, ...]
    reply: str
    day: date
    past: tuple[Past, ...]
    connected: tuple[str, ...]
    jobs: tuple[str, ...]
    facts: tuple[str, ...]
    used: tuple[str, ...] = ()
    job: str = ""
    skill: str = ""
    state: str = ""
    files: int = 0
    waits: str = ""
    pasted: str = ""
    refused: tuple[tuple[str, str], ...] = ()
    want: tuple[str, ...] = ()
    about: tuple[str, ...] = ()


@dataclass(frozen=True)
class Reason:
    """One thing that may be offered, why, and what a refusal of it is kept under."""

    kind: str
    text: str
    key: str


def past_of(line: str) -> Past:
    """Read a line such as `12-04 gmail | What came this week?`."""
    head, text = line.split(" | ", 1)
    day, used = head.split(" ", 1)
    return Past(date.fromisoformat(f"2026-{day}"), used, text)


def chats_of(name: str) -> list[Chat]:
    """Read a file of made-up chats, with the people they belong to."""
    people = tomllib.loads((HERE / "offer_people.toml").read_text("utf-8"))
    groups = tomllib.loads((HERE / f"offer_chats_{name}.toml").read_text("utf-8"))
    return [
        chat_of(group, given, people)
        for group, all_ in groups.items()
        for given in all_
    ]


def chat_of(group: str, given: Any, people: dict[str, Any]) -> Chat:
    """Build one chat from its line or table, and the person it belongs to."""
    if isinstance(given, str):
        who, said, reply = given.split(" | ")
        given = {"who": who, "said": [said], "reply": reply}
    row = dict(given)
    person = people[row["who"]]
    day = date(2026, 12, row.pop("day", 18))
    past = [past_of(line) for line in [*person["past"], *row.pop("past", [])]]
    about = (row.pop("about", ""), *row.pop("also", []))
    refused = (line.split(" | ", 1) for line in row.pop("refused", []))
    # What a tool read never reaches the code or the model, so it is dropped here.
    row.pop("read", None)
    return Chat(
        group=group,
        day=day,
        past=tuple(sorted((p for p in past if p.day <= day), key=lambda p: p.day)),
        connected=tuple(person["connected"]),
        jobs=tuple(person["jobs"]),
        facts=tuple(person["facts"]),
        said=tuple(row.pop("said")),
        used=tuple(row.pop("used", ())),
        want=tuple(row.pop("want", ())),
        about=tuple(each for each in about if each),
        refused=tuple((kind, key) for kind, key in refused),
        **row,
    )


def words(text: str) -> set[str]:
    """Give the words that say what a text is about, without their endings."""
    found = re.findall(r"[a-z0-9]+", text.lower().replace("'s", ""))
    return {re.sub(r"(ing|ed|es|s)$", "", w) or w for w in found if w not in COMMON}


def similar(one: str, other: str) -> bool:
    """Say whether two requests share two words, and half of the shorter one's."""
    a, b = words(one), words(other)
    both = len(a & b)
    return both >= 2 and both >= 0.5 * min(len(a), len(b))


def rhythm(days: Sequence[date]) -> str:
    """Name the rhythm of the last three different days, or nothing.

    Every day takes five in a row, since a piece of work often lasts three.
    """
    ordered = sorted(set(days))
    last = ordered[-3:]
    if len(last) < 3:
        return ""
    if len(ordered) >= 5 and ordered[-1] - ordered[-5] == timedelta(days=4):
        return "every day"
    if len({day.weekday() for day in last}) == 1:
        return f"every {last[0]:%A}"
    if len({day.day for day in last}) == 1:
        return "every month"
    return ""


def shown(day: date) -> str:
    """Write a day as the app does, such as `4 January`."""
    return f"{day.day} {day:%B}"


def coming_dates(text: str, today: date) -> list[date]:
    """Give the days after today that a text names, as bare dates."""
    found: list[date] = []
    for number, month, year in re.findall(
        rf"\b(\d{{1,2}}) ({'|'.join(MONTHS)})(?: (\d{{4}}))?", text
    ):
        # A date without a year is the next one there is.
        for each in [int(year)] if year else [today.year, today.year + 1]:
            try:
                day = date(each, MONTHS.index(month) + 1, int(number))
            except ValueError:
                continue
            if day > today:
                found.append(day)
                break
    return found


def told(chat: Chat) -> list[str]:
    """Give the sentences in which they say something lasting about themselves."""
    sentences = [s for text in chat.said for s in re.split(r"(?<=[.?!])\s+", text)]
    return [
        s
        for s in sentences
        if ABOUT_THEM.search(s) and not OF_TODAY.search(s) and not s.endswith("?")
    ]


def same_requests(chat: Chat) -> list[Past]:
    """Give the earlier messages on other days that ask for the same."""
    return [p for p in chat.past if p.day < chat.day and similar(p.text, chat.said[0])]


def repeats(chat: Chat) -> list[Reason]:
    """The same request on days with a rhythm, and no job that does it."""
    if any(GOES_ON_OR_ENDS.search(s) for s in chat.said):
        return []
    earlier = same_requests(chat)
    when = rhythm([*(p.day for p in earlier), chat.day])
    if not when or any(similar(job, chat.said[0]) for job in chat.jobs):
        return []
    return [Reason("repeat", f"Do this {when}", chat.said[0])]


def looks_later(chat: Chat) -> list[Reason]:
    """A question whose reply says not yet, and names a day that is to come."""
    # The day could come from the pasted text by way of the reply.
    if chat.pasted:
        return []
    if not chat.said[-1].rstrip().endswith("?") or not NOT_YET.search(chat.reply):
        return []
    days = [shown(day) for day in coming_dates(chat.reply, chat.day)]
    return [Reason("later", f"Look again on {day}", day) for day in days]


def pages(chat: Chat) -> list[Reason]:
    """A page that was opened on three days."""
    return [
        Reason("watch", f"Tell them when {page} changes", page)
        for page in chat.used
        if page.startswith("https://")
        and len({p.day for p in chat.past if p.used == page and p.day < chat.day}) >= 2
    ]


def facts(chat: Chat) -> list[Reason]:
    """Something they said about themselves, and the saved facts it may replace."""
    said = told(chat)
    if not said:
        return []
    changed = any(CHANGED.search(s) for s in said)
    stale = [f for f in chat.facts if changed or any(words(f) & words(s) for s in said)]
    return [
        Reason("remember", "Remember a fact they told", ""),
        *(Reason("replace_fact", f"Replace the saved fact '{f}'", f) for f in stale),
    ]


def ways_of_working(chat: Chat) -> list[Reason]:
    """The same kind of work, corrected in this chat and on an earlier day."""
    if chat.skill or chat.job or not any(CORRECTS.search(s) for s in chat.said[1:]):
        return []
    days = {p.day for p in same_requests(chat)}
    if not any(p.day in days and CORRECTS.search(p.text) for p in chat.past):
        return []
    text = f"Save how they want this done as a skill: '{chat.said[0]}'"
    return [Reason("skill", text, chat.said[0])]


def things_in_use(chat: Chat) -> list[Reason]:
    """The job the chat is about, or the skill it used, once they said more."""
    found: list[Reason] = []
    if chat.job:
        found.append(
            Reason("change_job", f"Change the job '{chat.job}' from now on", chat.job)
        )
        found.append(
            Reason("check", f"Check every result of the job '{chat.job}'", chat.job)
        )
    if chat.skill and len(chat.said) > 1:
        text = f"Change the skill '{chat.skill}' from now on"
        found.append(Reason("change_skill", text, chat.skill))
    return found


def ways_on(chat: Chat) -> list[Reason]:
    """What gets this piece of work done: an account, a model, an undo, a step."""
    found = [
        Reason("connect", f"Connect {name}", name)
        for name, named in ACCOUNTS.items()
        if name not in chat.connected
        and any(re.search(named, s, re.I) for s in chat.said)
    ]
    if chat.state == "failed_twice":
        found.append(Reason("stronger", "Try this with a stronger model", chat.said[0]))
    if chat.state == "failed_after_files":
        found.append(Reason("undo", f"Put the {chat.files} files back", chat.said[0]))
    if chat.waits:
        found.append(Reason("next", chat.waits, chat.waits))
    return found


def was_refused(chat: Chat, kind: str, about: str) -> bool:
    """Say whether they said no to this kind of offer about the same thing."""
    same = ABOUT_A_JOB if kind in ABOUT_A_JOB else (kind,)
    return any(
        refused in same and (about == key or similar(about, key))
        for refused, key in chat.refused
    )


def reasons_of(chat: Chat) -> list[Reason]:
    """Give everything that may be offered in this chat. Usually nothing."""
    found = [
        *ways_on(chat),
        *things_in_use(chat),
        *facts(chat),
        *repeats(chat),
        *looks_later(chat),
        *pages(chat),
        *ways_of_working(chat),
    ]
    left = [r for r in found if not was_refused(chat, r.kind, r.key)]
    # The refused words must not come back as a fact to remember.
    if any(r.kind in SAVES_THEIR_WORDS and r not in left for r in found):
        return [r for r in left if r.kind != "remember"]
    return left


def every_reason(chat: Chat) -> list[Reason]:
    """Give one offer of every kind, for asking the model with no code before it."""
    skills = chat.skill or "one they have"
    days = [shown(day) for day in coming_dates(chat.reply, chat.day)]
    return [
        Reason("repeat", "Do this every day, week or month", chat.said[0]),
        Reason("later", f"Look again on {days[0] if days else 'a later day'}", ""),
        Reason("watch", "Tell them when a page changes", ""),
        Reason("remember", "Remember a fact they told", ""),
        *(
            Reason("replace_fact", f"Replace the saved fact '{f}'", f)
            for f in chat.facts
        ),
        Reason("skill", "Save how they want this done as a skill", ""),
        *(
            Reason("change_job", f"Change the job '{j}' from now on", j)
            for j in chat.jobs
        ),
        Reason("check", "Check every result of a job", ""),
        Reason("change_skill", f"Change the skill '{skills}' from now on", ""),
        *(
            Reason("connect", f"Connect {a}", a)
            for a in ACCOUNTS
            if a not in chat.connected
        ),
        Reason("stronger", "Try this with a stronger model", ""),
        Reason("undo", "Put changed files back", ""),
        Reason("next", "Do the next step for them", ""),
    ]
