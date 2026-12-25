"""Whether you have signed in to an account again since a call of it was refused."""

from datetime import datetime

from lamplighter.app.chat import Connectors
from lamplighter.core import SignInState
from lamplighter.ports import Failure


async def sign_in_state(connectors: Connectors, server: str, since: str) -> SignInState:
    """Say what became of the sign-in a call was refused for at `since`.

    A sign-in is a new one when it was made later. Whether the saved one still
    works is not asked: the server has just refused it, and only a new one
    helps. A sign-in that cannot be read now is still needed.
    """
    broker = connectors.broker
    if broker is None or server not in connectors.signed_in:
        return "gone"
    made_at = await broker.signed_in_at(server)
    if isinstance(made_at, Failure):
        return "needed"
    return "made" if made_at > datetime.fromisoformat(since) else "needed"


async def signed_in_at(
    connectors: Connectors, server: str
) -> datetime | None | Failure:
    """Give when the saved sign-in was made, None with none, or why it can't be read."""
    broker = connectors.broker
    if broker is None:
        return None
    made_at = await broker.signed_in_at(server)
    missing = isinstance(made_at, Failure) and made_at.kind == "needs_user"
    return None if missing else made_at
