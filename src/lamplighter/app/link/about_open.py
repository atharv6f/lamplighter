"""What was open where you typed a message, looked up as the message is saved.

The app sends only a kind and an id. What the model is told comes from the
service's own stores, so nothing a client sends passes for a fact's words.
"""

from dataclasses import replace

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.kept_here import Reach
from lamplighter.core import Thing, Things, harness_texts
from lamplighter.ports import AboutThing, Failure, thing_name
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import OpenThing

GOES_OUT = (
    "This was only read by the model on this Mac, and the chat's model isn't on"
    " it. The chat did not start."
)
_GONE = {
    "job": "This job is not there any more, so the chat did not start.",
    "fact": "This fact is not kept any more, so the chat did not start.",
}


async def opened(
    context: LinkContext, about: OpenThing | None, reach: Reach
) -> AboutThing | None | Refusal | Failure:
    """Look up what a message is about, or refuse when it is gone.

    `reach` is where the message's words go. A thing that is kept on this Mac
    and would go further is refused as `goes_out` without your yes.
    """
    if about is None:
        return None
    if about.about_kind == "page":
        # A page's name is all the app gives, so an unknown one is its mistake.
        if about.id not in harness_texts.BOX_PAGES:
            return refusal("bad_request", "about: no page has that name.")
        return AboutThing("page", about.id)
    name = thing_name(about.about_kind, about.id)
    found = None if name is None else await context.own.get(Things).look(name, "you")
    if isinstance(found, Failure):
        return found
    if not isinstance(found, Thing):
        return refusal("no_such", _GONE[about.about_kind])
    thing = _about(about, found)
    if not found.kept_here or reach.kept:
        return thing
    if not reach.send_out:
        return refusal("goes_out", GOES_OUT)
    return replace(thing, sent_out=found.version or "")


def _about(about: OpenThing, found: Thing) -> AboutThing:
    # The model reads a fact's words, and only the id of a job, which it can
    # look up.
    if about.about_kind == "job":
        return AboutThing("job", about.id)
    return AboutThing("fact", about.id, words=found.title, outside=found.outside)
