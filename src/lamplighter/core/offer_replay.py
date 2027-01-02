"""Reads the saved chats back, and gives the moment after each reply. Pure.

Nothing runs while a chat does: what a chat could have offered is worked
out later, from the log. What is not in the log is taken as it is now: the
jobs and the connected accounts.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, tzinfo

from lamplighter.core.event_types import (
    MODEL_RESPONSE,
    REPLY_READY,
    TOOL_INTENT,
    TOOL_RESULT,
)
from lamplighter.core.memory_tools import FORGET, REMEMBER
from lamplighter.core.offer_moment import KnownJob, Moment, OfferKind, Typed
from lamplighter.core.reply_footer import above_footer
from lamplighter.core.skill_loads import SkillLoads
from lamplighter.core.user_message import about_of, is_typed
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    Event,
    JsonObject,
    MemoryItem,
    in_use_items,
    may_know,
    run_asker,
    visible,
)

# A longer message is taken to hold a pasted text, since the log does not
# say what was typed. Only its first line is kept, if it is a short one.
MOST_TYPED_CHARS = 1_000
MOST_FIRST_LINE_CHARS = 300
_PAGE_OPENS = frozenset({"web_fetch", "browser_open"})
# What a chat did because they asked, so it is not offered on top. A job
# made or changed covers a repeat, a watch and both offers about a job.
_ABOUT_JOBS: frozenset[OfferKind] = frozenset(
    {"repeat", "watch", "change_job", "check"}
)
_ABOUT_SKILLS: frozenset[OfferKind] = frozenset({"skill", "change_skill"})
_DONE_BY_TOOL: dict[str, frozenset[OfferKind]] = {
    REMEMBER: frozenset({"remember", "replace_fact"}),
    FORGET: frozenset({"replace_fact"}),
    "propose_job": _ABOUT_JOBS,
    "change_job": _ABOUT_JOBS,
    "set_up_check": _ABOUT_JOBS,
    "change_check": _ABOUT_JOBS,
    "propose_skill": _ABOUT_SKILLS,
    "change_skill": _ABOUT_SKILLS,
}
_SKILL_FILE = "/SKILL.md"


@dataclass(frozen=True, slots=True)
class Around:
    """What the app has around the chats: jobs, saved facts, connected accounts."""

    jobs: tuple[KnownJob, ...]
    facts: tuple[MemoryItem, ...]
    connected: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Replied:
    """A reply of a chat, by its session and run, and the moment after it."""

    session_id: str
    run_id: str
    moment: Moment


@dataclass(slots=True)
class _Message:
    day: date
    text: str
    kept_here: bool
    chat: str
    pages: list[str] = field(default_factory=list[str])


@dataclass(slots=True)
class _Day:
    """What one chat holds of the day it was last typed in."""

    day: date
    messages: list[_Message] = field(default_factory=list[_Message])
    pasted: bool = False
    job: str | None = None
    skill: str | None = None
    done: set[OfferKind] = field(default_factory=set[OfferKind])


@dataclass(slots=True)
class _Chat:
    job: str | None = None
    kept_here: bool = False
    # Whether the run going on answers something they typed.
    answering: bool = False
    reply: str | None = None
    today: _Day | None = None
    loads: SkillLoads = field(default_factory=SkillLoads)


class Replies:
    """The replies to what they typed, at `since` or later, gathered from the log.

    Events are given one at a time, in the log's order. What they typed is
    kept from the start, since a request may come back after months; no
    other text is.
    """

    def __init__(self, since: str, zone: tzinfo, around: Around) -> None:
        """Gather the replies ended at `since`, a saved time, or later.

        `zone` is where they are, which says what day it was for them.
        """
        self._since = since
        self._zone = zone
        self._around = around
        self._chats: dict[str, _Chat] = {}
        self._typed: list[_Message] = []
        self.found: list[Replied] = []

    def count(self, event: Event) -> None:
        """Take the next event of the log."""
        chat = self._chats.setdefault(event.session_id, _Chat())
        if event.type == RUN_STARTED:
            chat.kept_here = event.payload.get("kept_here") is True
            chat.loads = SkillLoads()
        elif event.type == USER_MESSAGE:
            self._message(chat, event.session_id, event.payload)
        elif event.type in (MODEL_RESPONSE, TOOL_RESULT):
            _skill_load(chat, event)
        elif event.type == TOOL_INTENT:
            _tool_call(chat, event.payload)
        elif event.type == REPLY_READY:
            chat.reply = _shown_reply(event.payload)
        elif event.type == RUN_END:
            self._ended(chat, event)

    def _message(self, chat: _Chat, session_id: str, payload: JsonObject) -> None:
        job = payload.get("job_id")
        if isinstance(job, str):
            chat.job = job
        text = payload.get("text")
        # Only what they typed names a channel. A message saved before messages
        # named one is left out.
        typed = payload.get("channel") is not None and is_typed(payload)
        if not typed or not isinstance(text, str):
            # A repair goes on with the answer to what they typed.
            chat.answering = chat.answering and payload.get("repair") is not None
            return
        chat.answering = True
        sent = datetime.fromisoformat(str(payload["sent_at"]))
        day = sent.astimezone(self._zone).date()
        if chat.today is None or chat.today.day != day:
            chat.today = _Day(day)
        kept = typed_part(text)
        chat.today.pasted = chat.today.pasted or kept != text
        about, skill = about_of(payload), payload.get("skill")
        if about is not None and about.kind == "job":
            chat.today.job = about.id
        if isinstance(skill, str):
            chat.today.skill = skill
        if kept.strip():
            message = _Message(day, kept, chat.kept_here, session_id)
            chat.today.messages.append(message)
            self._typed.append(message)

    def _ended(self, chat: _Chat, end: Event) -> None:
        reply, chat.reply = chat.reply, None
        today = chat.today
        # With no reply to show, a repair follows or the run was stopped.
        if not chat.answering or reply is None or today is None or not today.messages:
            return
        chat.answering = False
        if end.at < self._since or end.run_id is None:
            return
        moment = self._moment(chat, today, reply, end.at)
        self.found.append(Replied(end.session_id, end.run_id, moment))

    def _moment(self, chat: _Chat, today: _Day, reply: str, at: str) -> Moment:
        asker = run_asker(chat.kept_here)
        past = (
            Typed(message.day, message.text, tuple(message.pages), message.chat)
            for message in self._typed
            # What they typed to a model on this Mac is used only for one here.
            if message.day < today.day and may_know(asker, message.kept_here)
        )
        opened = [page for message in today.messages for page in message.pages]
        return Moment(
            day=today.day,
            said=tuple(message.text for message in today.messages),
            reply=reply,
            past=tuple(past),
            pasted=today.pasted,
            pages=tuple(dict.fromkeys(opened)),
            job=today.job or chat.job,
            skill=today.skill,
            jobs=self._around.jobs,
            facts=facts_at(self._around.facts, at, chat.kept_here),
            connected=self._around.connected,
            done=frozenset(today.done),
        )


def typed_part(text: str) -> str:
    """Give what they typed of a message, without what is taken as a pasted text."""
    if len(text) <= MOST_TYPED_CHARS:
        return text
    first = text.lstrip().partition("\n")[0]
    return first if len(first) <= MOST_FIRST_LINE_CHARS else ""


def facts_at(items: Iterable[MemoryItem], at: str, kept_here: bool) -> tuple[str, ...]:
    """Give the facts a chat used at that time, which may have changed since.

    The items hold only their last change. So one changed twice since is
    taken as it was before the last, and one that waited for a yes counts
    from the day it was saved.
    """
    before = [item for item in items if item.created_at <= at]
    now = {item.id for item in in_use_items(before, kept_here)}
    gone_since = ("forgotten", "replaced")
    return tuple(
        item.text
        for item in before
        if item.id in now
        or (
            item.status in gone_since
            and item.changed_at > at
            and visible(item, kept_here)
        )
    )


def _skill_load(chat: _Chat, event: Event) -> None:
    skill = chat.loads.add(event)
    if skill is not None and chat.answering and chat.today is not None:
        chat.today.skill = skill


def _tool_call(chat: _Chat, payload: JsonObject) -> None:
    if not chat.answering or chat.today is None:
        return
    name, target = str(payload["name"]), payload.get("target")
    chat.today.done |= _DONE_BY_TOOL.get(name, frozenset())
    if not isinstance(target, str):
        return
    if target.endswith(_SKILL_FILE):
        chat.today.done |= _ABOUT_SKILLS
    if name in _PAGE_OPENS and target.startswith("https://") and chat.today.messages:
        chat.today.messages[-1].pages.append(target)


def _shown_reply(payload: JsonObject) -> str | None:
    """Give the reply as they saw it, or None for one that was held or cut short."""
    if payload.get("held") is True or payload.get("run_reason") != "done":
        return None
    text, footer = payload.get("text"), payload.get("footer")
    if not isinstance(text, str):
        return None
    return above_footer(text, footer if isinstance(footer, str) else None)
