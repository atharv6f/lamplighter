"""What was open where you typed a message, looked up as the message is saved.

The app sends only a kind and an id. What the model is told comes from the
service's own stores, so nothing a client sends passes for a fact's words.
"""

from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.core import Thing, Things
from lamplighter.ports import AboutThing, Failure, thing_name
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import OpenThing

_GONE = {
    "job": "This job is not there any more, so the chat did not start.",
    "fact": "This fact is not kept any more, so the chat did not start.",
}


@dataclass(frozen=True, slots=True)
class Opened:
    """What a message is about, and whether that is private.

    `thing` is None when nothing was open.
    """

    thing: AboutThing | None = None
    private: bool = False


async def opened(
    context: LinkContext, about: OpenThing | None
) -> Opened | Refusal | Failure:
    """Look up what a message is about, or refuse when it is gone."""
    if about is None:
        return Opened()
    name = thing_name(about.about_kind, about.id)
    found = None if name is None else await context.own.get(Things).look(name, "you")
    if isinstance(found, Failure):
        return found
    if not isinstance(found, Thing):
        return refusal("no_such", _GONE[about.about_kind])
    return Opened(_about(about, found), found.private)


def _about(about: OpenThing, found: Thing) -> AboutThing:
    # The model reads a fact's words, and only the id of a job, which it can
    # look up.
    if about.about_kind == "job":
        return AboutThing("job", about.id)
    return AboutThing("fact", about.id, words=found.title, outside=found.outside)
