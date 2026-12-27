"""Whether a press on an answer to what a run asked you may still be sent."""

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
    choice: records.ChoiceItem | None,
) -> Refusal | Failure | None:
    """Give why the press is refused, or None. `choice` is the session's open one.

    The words are checked against the question's own answers, since they are
    read as the model's: what a client typed must never pass as pressed.
    """
    if choice is None or choice.id != params.answers:
        return refusal("not_open", ALREADY_CLOSED)
    pending = await context.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    if any(row.inbound.answers == choice.id and not row.taken_back for row in pending):
        return refusal("not_open", ALREADY_CLOSED)
    if params.text not in (SKIPPED, *(answer.text for answer in choice.answers)):
        return refusal("bad_request", NOT_AN_ANSWER)
    attached = params.images or params.files or params.links
    if attached or params.skill or params.replaces:
        return refusal("bad_request", NOTHING_WITH_IT)
    return None
