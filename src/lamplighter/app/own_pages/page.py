"""What the tools for Lamplighter's own pages share: who asks, and what a page gives."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from lamplighter.app.link.chat_acts import ChatActs
from lamplighter.core import Thing, Things
from lamplighter.ports import (
    Failure,
    LeftOut,
    PageChange,
    PageLink,
    PageStep,
    PageYes,
    ThingKind,
    thing_name,
)
from lamplighter.ports.owner_link import Refusal

# An act's own request id is made only when it is done.
NO_REQUEST_YET = ""


@dataclass(frozen=True, slots=True)
class Asking:
    """Who asks, and through what.

    `chat` is the chat that asks. `knows_kept` says whether it may know of what is
    kept on this Mac: a run on a model elsewhere may not, and to it such a thing must
    look as if it weren't there.
    """

    acts: ChatActs
    chat: str
    knows_kept: bool


@dataclass(frozen=True, slots=True)
class Look:
    """What a page shows now: the text for the model, and the rows you see.

    `outside` says that some of it may be words from outside this Mac.
    """

    text: str
    links: tuple[PageLink, ...] = ()
    left_out: tuple[LeftOut, ...] = ()
    outside: bool = False


@dataclass(frozen=True, slots=True)
class Change:
    """One change worked out: the act that makes it, and how it is put back.

    `now` is what the thing is before it, as a text, and `made` what it is after, so
    a change that is there already is one whose two are the same. `step` makes the
    change, and `back` puts it back, or is None when nothing does. `takes` is the
    least yes it takes, whatever its page asks. `asks_after_outside` says that it
    never happens at once in a chat that has read text from outside.
    """

    call: str
    params: object
    shown: PageChange
    step: PageStep
    now: str
    made: str
    back: PageStep | None
    asks_after_outside: bool
    takes: PageYes = "none"


# Works a change out from what it is about and what it should be. A text is why it
# can't be made, for the model to read.
type Builder = Callable[
    [Asking, str, str | None], Awaitable[Change | str | Refusal | Failure]
]
# Gives what one page shows.
type Looker = Callable[[Asking], Awaitable[Look | Refusal | Failure]]


def why_not(found: str | Refusal) -> str:
    """Give why there is no change to make, for the model to read."""
    return found if isinstance(found, str) else found.message.text


async def known(
    asking: Asking, kind: ThingKind, thing_id: str
) -> Thing | None | Failure:
    """Give the thing if it is there and the asker may know of it."""
    found = await any_thing(asking, kind, thing_id)
    if not isinstance(found, Thing):
        return found
    return None if found.kept_here and not asking.knows_kept else found


async def any_thing(
    asking: Asking, kind: ThingKind, thing_id: str
) -> Thing | None | Failure:
    """Give the thing if it is there, also one that the asker may not know of."""
    name = thing_name(kind, thing_id)
    if name is None:
        return None
    found = await asking.acts.context.own.get(Things).look(name, "you")
    return found if isinstance(found, Thing | Failure) else None
