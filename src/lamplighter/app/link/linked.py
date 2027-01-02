"""What you linked in a message, looked up as the message is saved.

The app sends only links. What the model is told comes from the service's own
stores, so nothing a client sends passes for the words of a chat, fact or job.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.kept_here import Reach
from lamplighter.core import Thing, Things
from lamplighter.core.chat_turns import ChatTurn, shown_chat, turns_of
from lamplighter.core.link.link_uses import told_of
from lamplighter.ports import (
    LINKED_KINDS,
    Event,
    Failure,
    NewerTurns,
    SentLink,
    ThingName,
    read_thing_link,
    run_asker,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

NOT_A_LINK = "That isn't a link to a chat, a job, a saved fact or an artifact."
GONE = "What you linked is not there any more, so nothing was sent."
GOES_OUT = (
    "What you linked was only read by the model on this Mac, and this session's"
    " model isn't on it. Nothing was sent."
)
ITSELF = "A chat can't be linked in itself."
# How much of a fact names it, as the start of its first message names a chat.
_FACT_TITLE = 80


@dataclass(frozen=True, slots=True)
class FoundLink:
    """A linked thing, with the turns of a chat, which are yet to be fitted in.

    `size` is how many characters it would show with room for all of it.
    `kept` is its version when it is kept on this Mac, and None for one that
    any model may be shown.
    """

    link: SentLink
    turns: tuple[ChatTurn, ...]
    size: int
    kept: str | None


async def links_named(
    context: LinkContext, links: Sequence[str] | None, held: Sequence[SentLink] = ()
) -> tuple[FoundLink, ...] | Refusal | Failure:
    """Look up what a message links, each thing once.

    `held` are the links of the message it is sent in place of. One whose
    thing is gone since is kept as it was, since this session's model has
    been told it already. Refused as `no_such` for any other that is gone,
    and as `bad_request` for a text that is no link of a kind to be linked.
    """
    found: list[FoundLink] = []
    kept = {(link.kind, link.id): link for link in held}
    for text in dict.fromkeys(links or ()):
        name = read_thing_link(text)
        if name is None or name.kind not in LINKED_KINDS:
            return refusal("bad_request", NOT_A_LINK)
        if any((name.kind, name.id) == (f.link.kind, f.link.id) for f in found):
            continue
        # The whole thing is linked, whichever part or version the link names.
        now = await _found(context, ThingName(name.kind, name.id))
        if isinstance(now, Failure):
            return now
        before = kept.get((name.kind, name.id))
        if now is None and before is None:
            return refusal("no_such", GONE)
        if now is None and before is not None:
            now = FoundLink(before, (), len(before.shown), kept=None)
        if now is not None:
            found.append(now)
    return tuple(found)


def shown_in(found: FoundLink, level: int) -> SentLink:
    """Give the link as the message saves it, showing at most `level` characters."""
    if not found.turns:
        return found.link
    shown = shown_chat(found.turns, level)
    return replace(found.link, shown=shown.text, full_from=shown.full_from)


def with_your_yes(found: FoundLink, reach: Reach) -> FoundLink | None:
    """Give the link with your yes to send its thing out, where it needs one.

    None when it needs one and you gave none.
    """
    if found.kept is None or reach.kept:
        return found
    if not reach.send_out:
        return None
    return replace(found, link=replace(found.link, sent_out=found.kept))


def links_itself(links: Sequence[SentLink], session: records.Session) -> Refusal | None:
    """Refuse a message that links the chat it is sent in."""
    if any(link.kind == "chat" and link.id == session.id for link in links):
        return refusal("bad_request", ITSELF)
    return None


async def newer_turns(
    context: LinkContext,
    path: Sequence[Event],
    kept_here: bool,
    links: Sequence[SentLink],
) -> tuple[NewerTurns, ...] | Failure:
    """Say which chats linked before in the session have gone on since.

    `path` is what the session's model has read, and `links` what the new
    message links itself, which it shows as it is now. A chat the session
    may not know of any more is passed over.
    """
    again = {link.id for link in links if link.kind == "chat"}
    newer: list[NewerTurns] = []
    for chat, at in told_of(path).items():
        if chat in again:
            continue
        look = context.own.get(Things).look
        now = await look(ThingName("chat", chat), run_asker(kept_here))
        if isinstance(now, Failure):
            return now
        if not isinstance(now, Thing):
            continue
        events = await context.log.read(chat, 0)
        if isinstance(events, Failure):
            return events
        new = [turn for turn in turns_of(events) if turn.ends_at > at]
        if new:
            newer.append(NewerTurns(chat, len(new), new[0].number, at=new[-1].ends_at))
    return tuple(newer)


async def _found(context: LinkContext, name: ThingName) -> FoundLink | None | Failure:
    thing = await context.own.get(Things).look(name, "you")
    if isinstance(thing, Failure):
        return thing
    if not isinstance(thing, Thing):
        return None
    if name.kind == "fact":
        words = " ".join(thing.title.split())
        link = SentLink(
            "fact", name.id, words[:_FACT_TITLE], thing.title, thing.outside
        )
        return FoundLink(link, (), len(thing.title), _kept(thing))
    if name.kind == "artifact":
        version = None if thing.version is None else int(thing.version)
        link = SentLink("artifact", name.id, thing.title, "", thing.outside, version)
        return FoundLink(link, (), 0, _kept(thing))
    if name.kind == "job":
        link = SentLink("job", name.id, thing.title, thing.title, thing.outside)
        return FoundLink(link, (), len(thing.title), _kept(thing))
    events = await context.log.read(name.id, 0)
    if isinstance(events, Failure):
        return events
    # No further than the version looked at, which is what your yes is for.
    turns = turns_of([e for e in events if e.seq <= int(thing.version or 0)])
    link = SentLink(
        kind="chat",
        id=name.id,
        title=thing.title,
        shown="",
        outside=thing.outside,
        at=turns[-1].ends_at if turns else 0,
        turns=len(turns),
    )
    size = len(shown_chat(turns, _ALL).text) if turns else 0
    return FoundLink(link, turns, size, _kept(thing))


def _kept(thing: Thing) -> str | None:
    return (thing.version or "") if thing.kept_here else None


# Room for every turn there could be.
_ALL = 2**63
