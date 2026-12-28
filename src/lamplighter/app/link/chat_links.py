"""The capability `links`: what you can link in a message, and what a chat links."""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import cast

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.session_list import LISTED_KINDS
from lamplighter.app.link.session_now import session_now
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.core import Thing, Things
from lamplighter.core.chat_turns import turns_of
from lamplighter.core.link.link_uses import linked_in, told_of
from lamplighter.core.link.project_session import title_of
from lamplighter.core.live_path import live_path
from lamplighter.ports import (
    ArtifactLibrary,
    Asker,
    Failure,
    JobStore,
    LinkedKind,
    LinkStore,
    MemoryStore,
    ThingName,
    may_know,
    read_thing_link,
    run_asker,
    thing_link,
    thing_name,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import PAGE, Refusal, refusal

# As many as the list over the message box shows.
_CHOICES = 8
_BETWEEN_WORDS = re.compile(r"\W+")
_NO_SESSION = "No session has that id."
# How much of a name a list shows. A fact is named by all it says.
_TITLE_CHARS = 80


@dataclass(frozen=True)
class ChatLinkParts:
    """Where links are read from, and what can be linked beside chats."""

    links: LinkStore
    facts: MemoryStore
    artifacts: ArtifactLibrary
    jobs: JobStore


async def link_find(
    context: LinkContext, params: records.LinkFindParams
) -> records.LinkFindReturns | Refusal | Failure:
    """Give the things whose name has every word typed, newest first.

    A link typed in place of words gives the one thing it names.
    """
    limit = _CHOICES if params.limit is None else params.limit
    if not 1 <= limit <= PAGE:
        return refusal("bad_request", f"The limit is from 1 to {PAGE}.")
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    may_be_private = True
    if params.session is not None:
        session = await _session(context, params.session)
        if not isinstance(session, records.Session):
            return session
        may_be_private = session.private
    linkable = await _linkable(context)
    if isinstance(linkable, Failure):
        return linkable
    fits = _fitting(params.words)
    fitting = [
        choice
        for choice in linkable
        if may_know(run_asker(may_be_private), choice.private)
        and choice.id != params.session
        and fits(choice)
    ]
    fitting.sort(key=lambda choice: (choice.at, choice.id), reverse=True)
    # Cut only now, so a word further on in a long fact finds it too.
    shown = (
        replace(choice, title=on_one_line(choice.title)) for choice in fitting[:limit]
    )
    return records.LinkFindReturns(choices=tuple(shown), at_pos=head)


async def link_list(
    context: LinkContext, params: records.LinkListParams
) -> records.LinkListReturns | Refusal | Failure:
    """Give what the session links and which sessions link it, each as it is now."""
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    session = await _session(context, params.session)
    if not isinstance(session, records.Session):
        return session
    events = await context.log.read(session.id, 0)
    if isinstance(events, Failure):
        return events
    uses: list[records.LinkInUse] = []
    told = told_of(live_path(events))
    for (kind, thing_id), at in linked_in(events).items():
        newest = told.get(thing_id, 0)
        used = await _used(context, session, (kind, thing_id), at, newest)
        if isinstance(used, Failure):
            return used
        uses.append(used)
    used_in = await _used_in(context, session)
    if isinstance(used_in, Failure):
        return used_in
    return records.LinkListReturns(
        uses=_newest(uses), used_in=_newest(used_in), at_pos=head
    )


async def _session(
    context: LinkContext, session_id: str
) -> records.Session | Refusal | Failure:
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, session_id, head)
    if isinstance(found, Failure):
        return found
    return refusal("no_such", _NO_SESSION) if found is None else found.session


async def _chats(context: LinkContext) -> list[records.LinkChoice] | Failure:
    infos = await context.log.sessions(None)
    if isinstance(infos, Failure):
        return infos
    parts = context.feed.parts
    folds = await context.own.get(SessionShelf).folds(parts.log, parts.outside, infos)
    if isinstance(folds, Failure):
        return folds
    return [
        _choice(
            "chat",
            fold.session.id,
            title_of(fold.session),
            fold.session.last_at,
            fold.session.private or fold.once_private,
        )
        for fold in folds
        if fold.session is not None and fold.session.session_kind in LISTED_KINDS
    ]


async def _linkable(context: LinkContext) -> list[records.LinkChoice] | Failure:
    """Give everything that can be linked, the private things too."""
    choices: list[records.LinkChoice] = []
    for read in (_chats, _facts, _jobs, _artifacts):
        found = await read(context)
        if isinstance(found, Failure):
            return found
        choices += found
    return choices


async def _facts(context: LinkContext) -> list[records.LinkChoice] | Failure:
    # A held fact is left out: you haven't said yet that it is right.
    saved = await context.own.get(ChatLinkParts).facts.items()
    if isinstance(saved, Failure):
        return saved
    return [
        _choice(
            "fact",
            item.id,
            item.text,
            item.changed_at,
            item.private,
        )
        for item in saved.items
        if item.status == "active"
    ]


async def _artifacts(context: LinkContext) -> list[records.LinkChoice] | Failure:
    heads = await context.own.get(ChatLinkParts).artifacts.all(private=True)
    if isinstance(heads, Failure):
        return heads
    return [
        _choice("artifact", head.artifact_id, head.title, head.changed_at, head.private)
        for head in heads
    ]


async def _jobs(context: LinkContext) -> list[records.LinkChoice] | Failure:
    saved = await context.own.get(ChatLinkParts).jobs.all()
    if isinstance(saved, Failure):
        return saved
    return [
        _choice(
            "job",
            each.job.id,
            each.job.name,
            each.made_at,
            each.job.private,
        )
        for each in saved
    ]


def _choice(
    kind: LinkedKind, thing_id: str, title: str, at: str, private: bool
) -> records.LinkChoice:
    return records.LinkChoice(
        thing_kind=kind,
        id=thing_id,
        link=thing_link(ThingName(kind, thing_id)),
        title=title,
        at=at,
        private=private,
    )


def _fitting(typed: str) -> Callable[[records.LinkChoice], bool]:
    named = read_thing_link(typed.strip())
    if named is not None:
        return lambda choice: (choice.thing_kind, choice.id) == (named.kind, named.id)
    words = _words(typed)
    return lambda choice: _has_words(choice.title, words)


def _words(typed: str) -> list[str]:
    return [word for word in _BETWEEN_WORDS.split(typed.casefold()) if word]


def _has_words(title: str, words: Iterable[str]) -> bool:
    held = _words(title)
    return all(any(part.startswith(word) for part in held) for word in words)


async def _used(
    context: LinkContext,
    session: records.Session,
    linked: tuple[LinkedKind, str],
    at: str,
    told: int,
) -> records.LinkInUse | Failure:
    # `told` is the last event of a chat that this session's model has read.
    kind, thing_id = linked
    name = ThingName(kind, thing_id)
    thing = await context.own.get(Things).look(name, "you")
    if isinstance(thing, Failure):
        return thing
    if not isinstance(thing, Thing):
        return records.LinkInUse(
            thing_kind=kind, id=name.id, state="deleted", at=at, newer_turns=0
        )
    if not may_know(run_asker(session.private), thing.private):
        return records.LinkInUse(
            thing_kind=kind, id=name.id, state="hidden", at=at, newer_turns=0
        )
    newer = 0
    if kind == "chat":
        events = await context.log.read(name.id, 0)
        if isinstance(events, Failure):
            return events
        newer = sum(turn.ends_at > told for turn in turns_of(events))
    return records.LinkInUse(
        thing_kind=kind,
        id=name.id,
        state="there",
        title=on_one_line(thing.title),
        at=at,
        newer_turns=newer,
    )


async def _used_in(
    context: LinkContext, session: records.Session
) -> list[records.LinkInUse] | Failure:
    name = thing_name("chat", session.id)
    if name is None:
        return []
    chats = await chats_that_link(context, name, run_asker(session.private))
    if isinstance(chats, Failure):
        return chats
    return [
        records.LinkInUse(
            thing_kind="chat",
            id=chat.name.id,
            state="there",
            title=on_one_line(chat.title),
            at=at,
            newer_turns=0,
        )
        for chat, at in chats
    ]


async def chats_that_link(
    context: LinkContext, name: ThingName, asker: Asker
) -> list[tuple[Thing, str]] | Failure:
    """Give each chat whose messages link the thing, and when it did so last.

    One the asker may not know of is left out, and so is one whose message was
    changed since and links the thing no more.
    """
    links = await context.own.get(ChatLinkParts).links.linked_to(name)
    if isinstance(links, Failure):
        return links
    found: list[tuple[Thing, str]] = []
    for user in dict.fromkeys(link.source.id for link in links if link.how == "used"):
        chat = await context.own.get(Things).look(ThingName("chat", user), asker)
        if isinstance(chat, Failure):
            return chat
        if not isinstance(chat, Thing):
            continue
        events = await context.log.read(user, 0)
        if isinstance(events, Failure):
            return events
        at = linked_in(events).get((cast(LinkedKind, name.kind), name.id))
        if at is not None:
            found.append((chat, at))
    return found


def _newest(found: Iterable[records.LinkInUse]) -> tuple[records.LinkInUse, ...]:
    return tuple(sorted(found, key=lambda each: (each.at, each.id), reverse=True))


def on_one_line(text: str) -> str:
    """Give the start of a name, for a line of a list."""
    words = " ".join(text.split())
    return words[:_TITLE_CHARS]


READS = {"link.find": link_find, "link.list": link_list}
