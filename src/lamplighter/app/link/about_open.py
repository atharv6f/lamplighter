"""What was open where you typed a message, looked up as the message is saved.

The app sends only a kind and an id. What the model is told comes from the
service's own stores, so nothing a client sends passes for a fact's words.
"""

from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.ports import AboutThing, Failure, MemoryStatus, job_with_id
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import OpenThing

_GONE = {
    "job": "This job is not there any more, so the chat did not start.",
    "fact": "This fact is not kept any more, so the chat did not start.",
}

# A held fact waits for your yes, and you may ask about it before you give
# it. One you forgot, refused or replaced is not shown to the model again.
_KEPT: frozenset[MemoryStatus] = frozenset({"active", "quarantined"})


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
    match about.about_kind:
        case "job":
            found = await _job(context, about.id)
        case "fact":
            found = await _fact(context, about.id)
    if found is None:
        return refusal("no_such", _GONE[about.about_kind])
    return found


async def _job(context: LinkContext, job_id: str) -> Opened | Failure | None:
    jobs = await set_up_jobs(context.own.get(JobsParts).saved)
    if isinstance(jobs, Failure):
        return jobs
    job = job_with_id(jobs, job_id)
    return None if job is None else Opened(AboutThing("job", job_id), job.private)


async def _fact(context: LinkContext, fact_id: str) -> Opened | Failure | None:
    item = await context.own.get(MemoryParts).store.get(fact_id)
    if isinstance(item, Failure):
        # The store says `invalid_input` for an id that names no fact.
        return None if item.kind == "invalid_input" else item
    if item.status not in _KEPT:
        return None
    thing = AboutThing("fact", fact_id, words=item.text, outside=item.tainted)
    return Opened(thing, item.private)
