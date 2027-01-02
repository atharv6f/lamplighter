"""`session.start`: a new chat, saved with its first message so it is never empty."""

from collections.abc import Callable
from dataclasses import dataclass, replace

from lamplighter.app.link.about_open import opened
from lamplighter.app.link.act_runner import Plan, Saved, SavedRefusal
from lamplighter.app.link.attached import attached
from lamplighter.app.link.chat_answering import answering_set
from lamplighter.app.link.chat_model import chat_sent_out, model_set, refused_model
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folders import folder_row
from lamplighter.app.link.kept_here import reach_of_new
from lamplighter.app.link.mac_rows import (
    MAC_CHANNEL,
    mac_message,
    no_model_chosen,
    unfit,
    why_it_ends,
)
from lamplighter.core import mode_changed
from lamplighter.core.event_types import READ_VERSION, SESSION_NAMED
from lamplighter.core.link import (
    Outside,
    StateFacts,
    new_fold,
    session_state,
    waiting_session,
)
from lamplighter.ports import (
    ActChange,
    Failure,
    HowToAnswer,
    Inbound,
    NewEvent,
    SideLogEvents,
    inbound_event_id,
    session_id_for,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal


async def session_start(
    context: LinkContext, params: records.SessionStartParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a new chat: its first message's inbox row, its mode and folder beside it.

    The session's id is made from the request's, as a phone's session is
    made from its message, so a repeat names the same session. Its mode,
    yours or else your default now, is saved beside the row, and the lane
    starts the session in it. Refused as `session.send` is for a message
    the inbox would not take, and as `session.set_model` is for a model
    the chat could not start on. At the cap, or with the chat's model on
    this Mac down, the chat is saved and the answer says so. A chat filed
    in a folder that is not there is `no_such`, and so is one about a job or
    a fact that is gone, or that links one. A chat whose model isn't on this
    Mac, about something kept here or that links it, needs your yes.
    """
    if params.folder is not None:
        # Looked up under the act lock, which keeps the folder there until
        # the save.
        folder = await folder_row(context, params.folder)
        if isinstance(folder, Refusal | Failure):
            return folder
    unusable = await refused_model(context, params.model)
    if unusable is not None:
        return unusable
    session_id = session_id_for(MAC_CHANNEL, params.request_id)
    reach = await reach_of_new(context, params.model, params.send_out)
    if isinstance(reach, Failure):
        return reach
    added = await attached(context, params.images, params.files, params.links, reach)
    if isinstance(added, Refusal | Failure):
        return added
    about = await opened(context, params.about, reach)
    if isinstance(about, Refusal | Failure):
        return about
    how = how_to_start(context, params.thinking, params.answers)
    row = mac_message(
        params.request_id,
        session_id,
        reach.kept,
        params.text,
        params.skill,
        utc_text(context.clock.now()),
        how,
        added,
    )
    row = replace(row, about=about)

    def answer(session: records.Session, kept: bool) -> records.SessionStartReturns:
        message = inbound_event_id(MAC_CHANNEL, params.request_id)
        return records.SessionStartReturns(
            session=session, message=message, kept=kept, at_pos=0
        )

    mode = params.mode or context.default_mode()
    beside = Beside(params.folder, params.model)
    return await new_session_plan(context, row, mode, beside, client, answer)


def how_to_start(
    context: LinkContext,
    thinking: records.Thinking | None,
    answers: records.AnswerStyle | None,
) -> HowToAnswer:
    """Give how a new chat answers: as given, and else as you set for new chats."""
    own = context.settings.held.get()
    return HowToAnswer(
        thinking=thinking or own.default_thinking,
        answers=answers or own.default_answers,
    )


@dataclass(frozen=True, slots=True)
class Beside:
    """What else you chose for a new session: its folder, and its own model.

    `sent_out` is your yes to send what it works on, and is kept on this Mac, to
    another model.
    """

    folder: str | None = None
    model: str | None = None
    sent_out: bool = False


async def new_session_plan(
    context: LinkContext,
    row: Inbound,
    mode: records.PermissionMode,
    beside: Beside,
    client: str,
    answer: Callable[[records.Session, bool], object],
) -> Plan | Refusal | Failure:
    """Plan a new session's first row, its mode and what is beside it, saved as one.

    `row` is the first message's inbox row, which names the session and says how
    its messages are answered.
    `answer(session, kept)` gives the act's result from the new session as
    the list shows it, and whether its message is only kept, as in safe
    mode. Refused as `session.send` is for a message the inbox would not
    take, and before a first model is chosen. At the cap, or kept on this Mac
    with its model down, the session is saved and the answer says why its run
    ends.
    """
    unanswerable = await no_model_chosen(context, beside.model)
    if unanswerable is not None:
        return unanswerable
    session_id = row.conversation
    problem = unfit(row, context.own.get(ChatParts).max_record_bytes)
    if problem is not None:
        return problem
    service = await context.feed.parts.service_now()
    if isinstance(service, Failure):
        return service
    how = row.how or HowToAnswer()
    side = replace(
        new_fold(session_id, Outside()),
        changed_mode=mode,
        filed=beside.folder,
        chosen_model=beside.model,
        chosen_thinking=how.thinking,
        chosen_answers=how.answers,
    )
    facts = StateFacts(
        safe=service.safe, waiting=True, carried=False, asking=False, working=False
    )
    session = replace(waiting_session(row, side, mode), state=session_state(facts))
    side_events = [mode_changed(session_id, None, mode, client, row.received_at)]
    if beside.folder is not None:
        side_events.append(_filed(session_id, beside.folder, row.received_at))
    if beside.model is not None:
        chosen = model_set(session_id, beside.model, client, row.received_at)
        side_events.append(chosen)
    # Saved with the chat, so a later change of what new chats start with
    # changes no chat that is there.
    side_events.append(answering_set(session_id, how, client, row.received_at))
    if beside.sent_out:
        side_events.append(chat_sent_out(session_id, client, row.received_at))
    change = ActChange(
        side_logs=(SideLogEvents(session_id, tuple(side_events)),), accept=(row,)
    )

    async def starts_run() -> bool:
        return True

    why = (
        None
        if service.safe
        else await why_it_ends(context, row.kept_here, beside.model, starts_run)
    )
    if isinstance(why, Failure):
        return why
    result = answer(session, service.safe)
    way = Saved(change, result) if why is None else SavedRefusal(change, why)
    return Plan(way, state="", session_id=session_id)


def _filed(session_id: str, folder: str, at: str) -> NewEvent:
    # The new session's folder. Its name is left out, as it was not touched.
    payload: JsonObject = {"session": session_id, "folder": folder}
    return NewEvent(SESSION_NAMED, READ_VERSION[SESSION_NAMED], payload, at)
