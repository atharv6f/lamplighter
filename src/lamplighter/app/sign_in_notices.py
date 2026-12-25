"""One notice for each ended sign-in that work waits on, however much work waits."""

from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime

from lamplighter.app.link.tell import Telling, Told
from lamplighter.ports import Failure, utc_text, where_to_sign_in


class SignInNotices:
    """Tells you once that work waits for you to sign in to an account again.

    The sign-in that stopped working is what the notice is about, so its
    own time names the episode: two chats and a job that wait for the same
    one give one notice, a restart gives no second, and only a new sign-in
    that does not help either is told again.
    """

    def __init__(
        self,
        teller: Telling,
        signed_in_at: Callable[[str], Awaitable[datetime | None]],
        sign_in_seen: Callable[[], None],
    ) -> None:
        """Tell with `teller`.

        `signed_in_at` gives when the saved sign-in was made, or None when
        there is none that can be read. `sign_in_seen` has the work that
        waits look for a new one.
        """
        self._teller = teller
        self._signed_in_at = signed_in_at
        self._sign_in_seen = sign_in_seen
        # The episode last told of each account, so a tick that finds the
        # same work waiting reads no notice again.
        self._told: dict[str, str] = {}
        # The episode of each new sign-in the waiting work was told to try.
        self._tried: dict[str, str] = {}

    async def look(self, awaited: Iterable[str]) -> Failure | None:
        """Tell of each account in `awaited` whose ended sign-in is not told yet."""
        for server in sorted(set(awaited)):
            made_at = await self._signed_in_at(server)
            made = "none" if made_at is None else utc_text(made_at)
            episode = f"sign-in of {made}"
            told = self._told.get(server)
            if told == episode:
                continue
            if told is not None and self._tried.get(server) != episode:
                # You signed in since it was told, such as in the terminal,
                # and what waits has not looked yet. It is told again only
                # when it still waits at the next look.
                self._tried[server] = episode
                self._sign_in_seen()
                continue
            failed = await self._teller.tell(_notice(server, episode))
            if failed is not None:
                return failed
            self._told[server] = episode
        return None


def _notice(server: str, episode: str) -> Told:
    text = (
        f"{server} needs you to sign in again {where_to_sign_in(server)}."
        " The work that needs it waits, and goes on after that."
    )
    return Told("connector", text, True, {"connector": server}, episode)
