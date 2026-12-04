"""The service's side of `lamplighter undo`: the plan, then the undo at your yes.

Each of the service's two workers carries one session on at a time, so
the plan is worked out, saved and carried out between turns of both: no
run starts or works while the folder is read or put back. Your yes is
waited for outside them, so the workers go on while you read the plan.
"""

import logging
from functools import partial

from lamplighter.adapters.socket_terminal import TerminalConnection, UndoAsk
from lamplighter.app.undo import MOST_PATHS_SHOWN, scope_of, will_undo
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.core import (
    UndoDeps,
    UndoPlan,
    UndoScope,
    cut_off_finished,
    plan_hash,
    plan_text,
    undo_offered,
    undone_at_yes,
)
from lamplighter.ports import Failure, is_id

BAD_ID = "The session id {session_id!r} breaks the id rule."
NOT_SHOWN = "That yes is for a plan this undo did not show. Nothing was undone."
_log = logging.getLogger(__name__)


async def answer_undo(
    connection: TerminalConnection, ask: UndoAsk, workers: WorkerLanes, deps: UndoDeps
) -> None:
    """Answer one `undo_plan`, from its plan to how the undo ended.

    Each refusal is said to the chat, which then closes. One from the
    undo's own steps, a `Failure`, is logged with its kind too. The
    service goes on: a store that has failed ends it at a worker's next
    turn that needs that store, and an undo a failure cut off is finished
    by the next undo or chat of the session, as the line says.
    """
    session_id = ask.session
    if not is_id(session_id):
        await connection.refuse(BAD_ID.format(session_id=session_id))
        return
    scope = scope_of(ask.run, ask.and_later, ask.effect)
    if isinstance(scope, str):
        await connection.refuse(scope)
        return
    most_paths = None if ask.all else MOST_PATHS_SHOWN
    answer = await workers.between_turns(
        partial(_first_answer, session_id, scope, deps)
    )
    while True:
        if isinstance(answer, Failure):
            _log.warning(
                "An undo of session %s failed: %s", session_id[:8], answer.kind
            )
            await connection.refuse(answer.message)
            return
        if isinstance(answer, str):
            await connection.end_undo(answer)
            return
        shown = answer
        text = plan_text(shown, most_paths)
        if not will_undo(shown):
            # Nothing to say yes to: the plan is all there is to show.
            await connection.end_undo(text)
            return
        if not await connection.show_undo(text, plan_hash(shown)):
            return
        go = await connection.read_undo_go()
        if go is None:
            # You said anything but yes, or the chat went: nothing is undone.
            return
        if go != plan_hash(shown):
            await connection.refuse(NOT_SHOWN)
            return
        answer = await workers.between_turns(
            partial(undone_at_yes, session_id, shown, deps)
        )


async def _first_answer(
    session_id: str, scope: UndoScope, deps: UndoDeps
) -> str | UndoPlan | Failure:
    # An undo a kill cut off is finished before any new plan, as the
    # command does with the store's lock.
    cut_off = await cut_off_finished(session_id, deps)
    if cut_off is not None:
        return cut_off
    return await undo_offered(session_id, scope, deps)
