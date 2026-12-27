"""Your GitHub accounts together: the repositories they reach, and which one reaches it.

A copy is made and pushed with one account's sign-in and never another's, so
which one is worked out before the copy is made and kept with it. Of two
accounts that reach a repository the first is used: the main one, or else the
one you added first.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.ports import Failure, HostedRepo, RepoHost, Secret, repos_in

_SOURCE = "GitHubAccounts"


@dataclass(frozen=True)
class GitHubAccounts:
    """The accounts of GitHub itself that any chat may use. Satisfies RepoHost.

    `ids()` gives them as they are now, the first to use first. `host` gives
    what lists the repositories of one, and `token` its sign-in.
    """

    ids: Callable[[], Sequence[str]]
    host: Callable[[str], RepoHost]
    token: Callable[[str], Awaitable[Secret | Failure]]

    async def repos(self) -> tuple[HostedRepo, ...] | Failure:
        """Give the repositories every account reaches, the one changed last first.

        An account that cannot be read leaves out only its own. When none can
        be, the first one's reason is given.
        """
        listed = await self._listed(self.ids())
        if not listed:
            return _none_connected()
        read = [repos for repos in listed.values() if not isinstance(repos, Failure)]
        if not read:
            return next(iter(listed.values()))
        found: dict[str, HostedRepo] = {}
        for repo in (repo for repos in read for repo in repos):
            found.setdefault(repo.name, repo)
        return tuple(sorted(found.values(), key=lambda repo: repo.pushed, reverse=True))

    async def accounts_for(self, name: str) -> Mapping[str, str] | Failure:
        """Give the account to reach each repository of a copy's name with.

        With one account, it is that one, and GitHub is not asked. A repository
        in no account's list may be public, or past the list's end, so the first
        account tries it. But one whose list could not be read may be the account
        it is in, so then that is said: another's sign-in could be the wrong
        person's. With no account connected there is none to give.
        """
        ids = self.ids()
        if not ids:
            return {}
        repos = repos_in(name)
        if len(ids) == 1:
            return dict.fromkeys(repos, ids[0])
        listed = await self._listed(ids)
        reached = {
            account: {repo.name for repo in found}
            for account, found in listed.items()
            if not isinstance(found, Failure)
        }
        unread = [each for each in listed.values() if isinstance(each, Failure)]
        accounts: dict[str, str] = {}
        for repo in repos:
            holding = [one for one, names in reached.items() if repo in names]
            if not holding and unread:
                return _account_unknown(repo, unread[0])
            accounts[repo] = holding[0] if holding else ids[0]
        return accounts

    async def token_for(self, account: str | None) -> Secret | Failure:
        """Give the sign-in of the account a repository is reached with.

        One you disconnected has none, and no other account stands in for it:
        what is pushed would then come from somebody else.
        """
        ids = self.ids()
        if account is None:
            return await self.token(ids[0]) if ids else _none_connected()
        if account not in ids:
            message = (
                "The GitHub account this repository came from is no longer connected."
            )
            return Failure("needs_user", "none", message, _SOURCE)
        return await self.token(account)

    async def _listed(
        self, ids: Sequence[str]
    ) -> Mapping[str, tuple[HostedRepo, ...] | Failure]:
        found = await asyncio.gather(*(self.host(each).repos() for each in ids))
        return dict(zip(ids, found, strict=True))


def _account_unknown(repo: str, why: Failure) -> Failure:
    message = f"Which GitHub account reaches {repo} isn't known. {why.message}"
    return replace(why, message=message)


def _none_connected() -> Failure:
    message = "Connect GitHub on the Connections page first."
    return Failure("needs_user", "none", message, _SOURCE)
