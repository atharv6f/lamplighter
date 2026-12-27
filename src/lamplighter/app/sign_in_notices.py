"""One notice for each ended sign-in that work waits on, however much work waits."""

from collections import defaultdict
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
        signed_in_at: Callable[[str], Awaitable[datetime | None | Failure]],
        sign_in_seen: Callable[[], None],
        named: Callable[[str], str],
    ) -> None:
        """Tell with `teller`.

        `signed_in_at` gives when the saved sign-in was made, None when
        there is none, or why it can't be read now. `sign_in_seen` has the runs that
        wait look for a new sign-in, since one made with the command line
        is told to nobody. `named` gives what you call an account.
        """
        self._teller = teller
        self._signed_in_at = signed_in_at
        self._sign_in_seen = sign_in_seen
        self._named = named
        # The episode last told of each account, so a tick that finds the
        # same work waiting reads no notice again.
        self._told: dict[str, str] = {}

    async def look(self, awaited: Iterable[tuple[str, str]]) -> Failure | None:
        """Tell of each account in `awaited` whose ended sign-in is not told yet.

        Each comes with the time a call of it was refused, or now for one
        found ended just now. You may have signed in since that time, and
        what waits has not looked yet: that is not told. Of a sign-in that
        can't be read now nothing is known, so nothing is told.
        """
        refused: defaultdict[str, list[str]] = defaultdict(list)
        for server, at in awaited:
            refused[server].append(at)
        # One that nothing waits for may end once more, which is told anew.
        self._told = {s: told for s, told in self._told.items() if s in refused}
        for server, times in sorted(refused.items()):
            made_at = await self._signed_in_at(server)
            if isinstance(made_at, Failure):
                continue
            if made_at is not None and any(_before(at, made_at) for at in times):
                self._sign_in_seen()
            if made_at is not None and all(_before(at, made_at) for at in times):
                continue
            failed = await self._tell_once(server, made_at, min(times))
            if failed is not None:
                return failed
        return None

    async def _tell_once(
        self, server: str, made_at: datetime | None, first_refused: str
    ) -> Failure | None:
        told = self._told.get(server)
        if made_at is not None:
            episode = f"sign-in of {utc_text(made_at)}"
        else:
            # With no sign-in there is no time to name it by. The first call
            # refused stands for it, as the run that made it still waits.
            episode = told or f"no sign-in since {first_refused}"
        if told == episode:
            return None
        failed = await self._teller.tell(_notice(server, self._named(server), episode))
        if failed is None:
            self._told[server] = episode
        return failed


def _before(refused_at: str, made_at: datetime) -> bool:
    return datetime.fromisoformat(refused_at) < made_at


def _notice(server: str, name: str, episode: str) -> Told:
    text = (
        f"{name} needs you to sign in again {where_to_sign_in(server)}."
        " The work that needs it waits, and goes on after that."
    )
    return Told("connector", text, True, {"connector": server}, episode)
