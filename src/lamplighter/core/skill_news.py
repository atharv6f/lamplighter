"""What a chat that is going is told of the skills added or taken out since. Pure.

A chat's front keeps the list of skills its first run was given. The front
is the start of every request, so a list that changed there would make a
model read the whole chat again. What is new comes with your next message.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import MEMORY_SNAPSHOT
from lamplighter.core.prompt_front import SkillEntry
from lamplighter.ports import (
    USER_MESSAGE,
    Event,
    JsonObject,
    JsonValue,
    from_stored,
    to_plain,
)


@dataclass(frozen=True, slots=True)
class SkillNews:
    """What changed since a chat was last told: `now` holds each skill that is
    new or described anew, and `gone` the names of those taken out."""

    now: tuple[SkillEntry, ...]
    gone: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SkillsTold:
    """What a chat was told of the skills, with the seq of the event that told it.

    `at_start` is the list in its front, by whether the run is a kept one,
    as its memory index is. `news` is what its messages told since, oldest
    first, each counted from all that came before it.
    """

    at_start: Mapping[bool, tuple[int, tuple[SkillEntry, ...]]]
    news: tuple[tuple[int, SkillNews], ...] = ()


def skills_told(events: Sequence[Event]) -> SkillsTold:
    """Read what the session's events say it was told."""
    at_start: dict[bool, tuple[int, tuple[SkillEntry, ...]]] = {}
    for event in events:
        if event.type == MEMORY_SNAPSHOT and "skills" in event.payload:
            kept_here = event.payload.get("kept_here") is True
            listed = (event.seq, _listed(event.payload["skills"]))
            at_start.setdefault(kept_here, listed)
    told = (
        (event.seq, news_in(event.payload))
        for event in events
        if event.type == USER_MESSAGE
    )
    return SkillsTold(at_start, tuple((at, news) for at, news in told if news))


def news_for(
    told: SkillsTold, skills: Sequence[SkillEntry], kept_here: bool, before: int
) -> SkillNews | None:
    """Give what the next message tells the chat, or None when it knows it all.

    Only what it was told `before` that seq counts. A message that replaces an
    earlier one takes that one out of the chat, and the news it brought.
    """
    known = skills_known(told, kept_here, before)
    if known is None:
        return None
    names = {skill.name for skill in skills}
    news = SkillNews(
        now=tuple(skill for skill in skills if skill not in known),
        gone=tuple(skill.name for skill in known if skill.name not in names),
    )
    return news if news.now or news.gone else None


def listed_skills(skills: Sequence[SkillEntry]) -> JsonValue:
    """Give the list as a session's `memory_snapshot` holds it."""
    return [to_plain(skill) for skill in skills]


def news_in(payload: JsonObject) -> SkillNews | None:
    """Give the news a saved message holds, or None."""
    news = payload.get("skill_news")
    return None if news is None else from_stored(SkillNews, news)


def skills_known(
    told: SkillsTold, kept_here: bool, before: int
) -> tuple[SkillEntry, ...] | None:
    """Give the skills a chat knew of `before` that seq, or None if it saved no list."""
    start = told.at_start.get(kept_here)
    if start is None:
        return None
    since, skills = start
    for at, news in told.news:
        if since < at < before:
            skills = tuple(_after(skills, news))
    return skills


def _after(skills: Iterable[SkillEntry], news: SkillNews) -> Iterable[SkillEntry]:
    changed = {skill.name for skill in news.now} | set(news.gone)
    yield from (skill for skill in skills if skill.name not in changed)
    yield from news.now


def _listed(saved: JsonValue) -> tuple[SkillEntry, ...]:
    if not isinstance(saved, list):
        raise ValueError("a memory_snapshot's skills are a list")
    return tuple(from_stored(SkillEntry, skill) for skill in saved)
