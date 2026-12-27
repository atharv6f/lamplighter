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
from lamplighter.ports import Failure, Inbound, Sender
from lamplighter.ports.inbox_check import check_accept
from lamplighter.ports.owner_link import Refusal, refusal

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
    "This session is private, so it only uses the model on this Mac, and that"
    " model is not answering. Your message is saved, and the run it starts ends"
    " at once with nothing sent off this Mac. Run it again once the model answers."
)
# The start of the name the service's watch gives each model on this Mac:
# "Local model", or "Local model <name>" when there is more than one.
LOCAL_MODEL_PROGRAM = "Local model"


def mac_message(
    request_id: str,
    session_id: str,
    private: bool,
    text: str,
    skill: str | None,
    now: str,
    attached: Attached = NOTHING_ATTACHED,
) -> Inbound:
    """Give your message to a session as its inbox row on `mac`.

    Its native id is the request's, so a repeat names the same row and
    the same message item. A message to a private session is private too.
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
        private=private,
        skill=skill,
        images=attached.images,
        files=attached.files,
        links=attached.links,
    )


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
    private: bool,
    own_model: str | None,
    starts_run: Callable[[], Awaitable[bool | Failure]],
) -> Refusal | None | Failure:
    """Give why the run a message goes to would end at once, or None.

    `private` is whether the run uses only the model on this Mac, as a
    private session's runs do. `own_model` is the model you set for the
    chat. A run that begins on a model on this Mac spends no dollars, so it
    is held to the runs cap only. The watch asks only the models every chat
    starts on, so whether `own_model` answers is found by the run.
    `starts_run` says whether the message starts a run rather than joining
    one. The watch's last answer is read, so the act lock never waits on a
    program that does not answer.
    """
    if private and own_model is None:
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
        free = await begins_free(context, private, own_model)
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
