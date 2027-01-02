"""Whether a press may still be sent: on an answer to a question, or on an offer."""

from lamplighter.app.link.context import LinkContext
from lamplighter.core.asking import SKIPPED
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

ALREADY_CLOSED = "That question is closed, or your answer to it is on its way."
NOT_AN_ANSWER = "That is none of the question's answers. Type it as a message."
NOTHING_WITH_IT = "A pressed answer has nothing attached to it."


async def why_not_pressed(
    context: LinkContext,
    params: records.SessionSendParams,
    session: records.Session,
) -> Refusal | Failure | None:
    """Give why the press is refused, or None.

    The words are checked against the question's own answers, or the offer's
    one, since they are not read as yours: what a client typed must never pass
    as pressed.
    """
    fitting = _words_to_press(session, params.answers)
    if fitting is None:
        return refusal("not_open", ALREADY_CLOSED)
    pending = await context.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    if any(
        row.inbound.answers == params.answers and not row.taken_back for row in pending
    ):
        return refusal("not_open", ALREADY_CLOSED)
    if not _fits(session, params, fitting):
        return refusal("bad_request", NOT_AN_ANSWER)
    attached = params.images or params.files or params.links
    if attached or params.skill or params.replaces:
        return refusal("bad_request", NOTHING_WITH_IT)
    return None


def _fits(
    session: records.Session,
    params: records.SessionSendParams,
    fitting: tuple[str, ...],
) -> bool:
    picked = params.picked
    if not picked:
        return params.text in fitting
    # What is typed beside the answers is kept apart from them, as your own words.
    choice = session.choice
    several = choice is not None and choice.several is True
    ready = set(fitting) - {SKIPPED}
    return several and set(picked) <= ready and len(set(picked)) == len(picked)


def _words_to_press(
    session: records.Session, pressed: str | None
) -> tuple[str, ...] | None:
    # What may be sent for the thing pressed, or None once it is closed.
    choice, offer = session.choice, session.offer
    if choice is not None and choice.id == pressed:
        return (SKIPPED, *(answer.text for answer in choice.answers))
    if offer is not None and offer.id == pressed:
        return (offer.yes.text,)
    return None
