"""Your messages and stops from the owner link, as inbox rows on the channel `mac`.

Nothing after the inbox knows the link: the lanes take these rows as they
take a message typed at the terminal. Each row is saved in one
transaction with its request, so a repeat finds it and a kill never
leaves half of it.
"""

from collections.abc import Awaitable, Callable

from lamplighter.app.link.attached import NOTHING_ATTACHED, Attached
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.free_run import begins_free
from lamplighter.core.link import money_is_used_up, no_run_may_start
from lamplighter.ports import Failure, HowToAnswer, Inbound, Sender
from lamplighter.ports.inbox_check import check_accept
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import Session

# The channel of every message and press from the owner link.
MAC_CHANNEL = "mac"
# Who sends on it: you, at this Mac, as the terminal names you.
MAC_SENDER = Sender(id="local", verified=True)
_SOURCE = "sessions"

CAP_REACHED = (
    "Today's limit is reached. Your message is saved, and the run it starts ends"
    " at once with nothing done. Run it again once the limit allows."
)
LOCAL_MODEL_DOWN = (
    "The model on this Mac isn't answering, and nothing was sent to another one."
    " Your message is saved, and the run it starts ends at once. Run it again"
    " once the model answers."
)
# The start of the name the service's watch gives each model on this Mac:
# "Local model", or "Local model <name>" when there is more than one.
LOCAL_MODEL_PROGRAM = "Local model"


def mac_message(
    request_id: str,
    session_id: str,
    kept_here: bool,
    text: str,
    skill: str | None,
    now: str,
    how: HowToAnswer,
    attached: Attached = NOTHING_ATTACHED,
) -> Inbound:
    """Give your message to a session as its inbox row on `mac`.

    Its native id is the request's, so a repeat names the same row and
    the same message item. `kept_here` says that only a model on this Mac may read
    it. `how` is how it is answered.
    """
    return Inbound(
        channel=MAC_CHANNEL,
        native_id=request_id,
        conversation=session_id,
        sender=MAC_SENDER,
        kind="message",
        text=text,
        sent_at=now,
        received_at=now,
        kept_here=kept_here,
        skill=skill,
        how=how,
        images=attached.images,
        files=attached.files,
        links=attached.links,
    )


def as_set(session: Session) -> HowToAnswer:
    """Give how a message to the session is answered, as you set it for the chat."""
    return HowToAnswer(thinking=session.thinking, answers=session.answers)


def unfit(row: Inbound, max_record_bytes: int) -> Refusal | None:
    """Give the refusal for a row the inbox would not take, or None.

    It is checked by the inbox's own rule before the save, so nothing is
    dropped after the act is taken.
    """
    problem = check_accept(row, max_record_bytes, _SOURCE)
    if problem is None:
        return None
    if problem.kind == "too_large":
        return refusal("too_large", f"The message is over {max_record_bytes} bytes.")
    return refusal("bad_request", problem.message)


async def why_it_ends(
    context: LinkContext,
    kept_here: bool,
    own_model: str | None,
    starts_run: Callable[[], Awaitable[bool | Failure]],
) -> Refusal | None | Failure:
    """Give why the run a message goes to would end at once, or None.

    `kept_here` is whether the run is kept on this Mac, so only the models there
    may answer it. `own_model` is the model you set for the
    chat. A run that begins on a model on this Mac spends no dollars, so it
    is held to the runs cap only. The watch asks only the models every chat
    starts on, so whether `own_model` answers is found by the run.
    `starts_run` says whether the message starts a run rather than joining
    one. The watch's last answer is read, so the act lock never waits on a
    program that does not answer.
    """
    if kept_here and own_model is None:
        up = await _local_model_up(context)
        if isinstance(up, Failure):
            return up
        if not up:
            return refusal("local_model_down", LOCAL_MODEL_DOWN)
    day = context.own.get(ChatParts).day
    used = await day.used()
    if isinstance(used, Failure):
        return used
    if money_is_used_up(used, day.caps):
        free = await begins_free(context, kept_here, own_model)
        if isinstance(free, Failure):
            return free
        if not free:
            return refusal("cap_reached", CAP_REACHED)
    if not no_run_may_start(used, day.caps):
        return None
    # The runs cap ends the run only if the message starts one.
    opens = await starts_run()
    if isinstance(opens, Failure):
        return opens
    return refusal("cap_reached", CAP_REACHED) if opens else None


async def _local_model_up(context: LinkContext) -> bool | Failure:
    # Whether a model on this Mac answers, by the service's own watch of
    # the programs beside it, as the status shows you. With none set up,
    # none answers.
    status = await context.status()
    if isinstance(status, Failure):
        return status
    return any(
        program.name.startswith(LOCAL_MODEL_PROGRAM) and program.down_since is None
        for program in status.programs
    )
