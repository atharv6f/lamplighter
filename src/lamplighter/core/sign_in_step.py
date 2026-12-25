"""Saves a run's wait for your new sign-in, and that you have signed in."""

from lamplighter.core import harness_texts
from lamplighter.core.event_types import SIGN_IN_AWAITED, SIGNED_IN_AGAIN
from lamplighter.core.next_move import AwaitSignIn, SaveSignedIn
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_view import RunView
from lamplighter.core.sign_in_wait import AwaitingSignIn, SignInNeed, SignInState
from lamplighter.ports import Failure, JsonObject, utc_text


async def sign_ins_now(need: SignInNeed | None, deps: Deps) -> dict[str, SignInState]:
    """Say of each account the run needs whether you have signed in to it since."""
    accounts = () if need is None else need.accounts
    return {
        server: await deps.sign_in_state(server, since) for server, since in accounts
    }


async def await_sign_in(
    session_id: str, view: RunView, move: AwaitSignIn, deps: Deps
) -> AwaitingSignIn | Failure:
    """Save the wait as `sign_in_awaited`, once for the same accounts, and give it.

    A run that needs two saves its wait anew when you have signed in to the
    first, so what is shown never asks for that one again. The calls it waits
    for have their results already, each saying that nothing ran, so a kill
    here loses nothing.
    """
    if view.sign_in_need is None:
        raise ValueError("a run waits only for a sign-in its results ask for")
    waiting = AwaitingSignIn(
        session_id, move.accounts, move.until, view.portable_config_id
    )
    if view.sign_in_need.awaited != waiting.servers:
        payload: JsonObject = {"servers": list(waiting.servers)}
        event = in_run(view, utc_text(deps.clock.now()), SIGN_IN_AWAITED, payload)
        saved = await deps.log.append(session_id, (event,), view.last_seq)
        if isinstance(saved, Failure):
            return saved
    return waiting


async def save_signed_in(
    session_id: str, view: RunView, move: SaveSignedIn, deps: Deps
) -> Failure | None:
    """Save `signed_in_again` with the note that tells the model so.

    The model makes its call again, so the call is decided anew: a read
    runs, and one that asks for your yes asks for it as things are now.
    """
    payload: JsonObject = {
        "servers": list(move.servers),
        "note": harness_texts.signed_in_again(move.servers),
    }
    event = in_run(view, utc_text(deps.clock.now()), SIGNED_IN_AGAIN, payload)
    saved = await deps.log.append(session_id, (event,), view.last_seq)
    return saved if isinstance(saved, Failure) else None
