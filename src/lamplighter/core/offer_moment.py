"""What the app knows right after a reply, for working out what a chat could offer."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

# A thing a chat could offer by itself: do a request again and again, tell
# them when a page changes, remember a fact or replace one, save a way of
# working as a skill, change a job, check its results, change a skill, or
# connect an account.
type OfferKind = Literal[
    "repeat",
    "watch",
    "remember",
    "replace_fact",
    "skill",
    "change_job",
    "check",
    "change_skill",
    "connect",
]


@dataclass(frozen=True, slots=True)
class Typed:
    """One message they typed on an earlier day, and the pages opened to answer it.

    `chat` is the session it was typed in.
    """

    day: date
    text: str
    pages: tuple[str, ...] = ()
    chat: str = ""


@dataclass(frozen=True, slots=True)
class KnownJob:
    """A job of theirs: its name, and what it does."""

    name: str
    brief: str


@dataclass(frozen=True, slots=True)
class Moment:
    """A chat right after a reply, and what the app knows around it.

    `said` holds what they typed in the chat that day, oldest first, never
    empty. `pasted` says a text they pasted was left out of it. `pages` are
    the pages opened for them in the chat that day. `past` holds what they
    typed in any chat on earlier days, oldest first. `job` is the name of
    the job the chat is about and `skill` the skill it used, each None when
    there is none. `connected` are the accounts. `done` holds the kinds of
    thing the chat did that day because they asked, so none is offered.
    """

    day: date
    said: tuple[str, ...]
    reply: str
    past: tuple[Typed, ...] = ()
    pasted: bool = False
    pages: tuple[str, ...] = ()
    job: str | None = None
    skill: str | None = None
    jobs: tuple[KnownJob, ...] = ()
    facts: tuple[str, ...] = ()
    connected: tuple[str, ...] = ()
    done: frozenset[OfferKind] = frozenset()


@dataclass(frozen=True, slots=True)
class Reason:
    """One thing a chat could offer: its kind, how it is put, and what it is about.

    `about` is the request, the page, the fact, the job, the skill or the
    account the offer is about, and empty for a new fact.
    """

    kind: OfferKind
    text: str
    about: str = ""
