"""The made-up chats of the test of offers, read into the moments the code looks at."""

import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from lamplighter.core.offer_look import Chosen
from lamplighter.core.offer_moment import KnownJob, Moment, Typed

HERE = Path(__file__).parent
CHATS = HERE / "offer_chats.toml"


@dataclass(frozen=True)
class MadeUpChat:
    """A made-up chat, the kind of offer it deserves, if any, and what that is about."""

    group: str
    moment: Moment
    want: tuple[str, ...]
    about: tuple[str, ...]


def chats_of(path: Path) -> list[MadeUpChat]:
    """Read a file of made-up chats, with the people they belong to."""
    people = tomllib.loads((HERE / "offer_people.toml").read_text("utf-8"))
    groups = tomllib.loads(path.read_text("utf-8"))
    return [
        chat_of(group, given, people)
        for group, chats in groups.items()
        for given in chats
    ]


def chat_of(group: str, given: Any, people: dict[str, Any]) -> MadeUpChat:
    """Build one chat from its line or table, and the person it belongs to."""
    if isinstance(given, str):
        who, said, reply = given.split(" | ")
        given = {"who": who, "said": [said], "reply": reply}
    person = people[given["who"]]
    day = date(2026, 12, given.get("day", 18))
    past = [typed_on(line) for line in [*person["past"], *given.get("past", [])]]
    jobs = (job.split(": ", 1) for job in person["jobs"])
    moment = Moment(
        day=day,
        said=tuple(given["said"]),
        reply=given["reply"],
        past=tuple(sorted((t for t in past if t.day < day), key=lambda t: t.day)),
        pasted="pasted" in given,
        pages=pages_in(given.get("used", [])),
        job=given.get("job"),
        skill=given.get("skill"),
        jobs=tuple(KnownJob(name, brief) for name, brief in jobs),
        facts=tuple(person["facts"]),
        connected=tuple(person["connected"]),
    )
    about = tuple(each for each in (given.get("about"), *given.get("also", [])) if each)
    return MadeUpChat(group, moment, tuple(given.get("want", [])), about)


def typed_on(line: str) -> Typed:
    """Read a line such as `12-04 gmail | What came this week?`."""
    head, text = line.split(" | ", 1)
    day, used = head.split(" ", 1)
    return Typed(date.fromisoformat(f"2026-{day}"), text, pages_in([used]))


def pages_in(used: list[str]) -> tuple[str, ...]:
    """Give the pages among what a chat used, which may be accounts and skills too."""
    return tuple(each for each in used if each.startswith("https://"))


def is_right(chat: MadeUpChat, chosen: Chosen) -> bool:
    """Say whether an offer is the one the chat deserves, about the right thing."""
    if chosen.reason.kind not in chat.want:
        return False
    seen = f"{chosen.reason.text} {chosen.line.text}".lower()
    # Only a fact and a changed fact can be the right kind about the wrong thing. For
    # every other kind there is one thing in the chat that the offer can be about.
    named = {"remember", "replace_fact"}
    return chosen.reason.kind not in named or any(a.lower() in seen for a in chat.about)
