"""Lists the repositories of your GitHub account over GitHub's REST API."""

from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from lamplighter.adapters.wire_json import Unreadable, as_object, text_in
from lamplighter.ports import (
    Failure,
    FailureKind,
    HostedRepo,
    Secret,
    is_branch_name,
    is_github_name,
)

_SOURCE = "GitHubRepos"
_URL = "https://api.github.com/user/repos"
_A_PAGE = 100
# Past this many, the ones changed longest ago are left out of the list.
_MOST_PAGES = 5
_SECONDS = 10.0
_OK = 200
_HEADERS = {
    # GitHub refuses a request that names no client.
    "User-Agent": "lamplighter",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}


class GitHubRepos:
    """The repositories your GitHub account's token reaches. Satisfies RepoHost.

    `token` is asked at each call, so a new sign-in is used at once. No
    proxy from the environment and no redirect ever sees the token.
    """

    def __init__(
        self,
        token: Callable[[], Awaitable[Secret | Failure]],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Sign in with what `token` gives; a test gives its own `transport`."""
        self._token = token
        self._transport = transport

    async def repos(self) -> tuple[HostedRepo, ...] | Failure:
        """Give the repositories the token reaches, page by page."""
        token = await self._token()
        if isinstance(token, Failure):
            return token
        found: dict[str, HostedRepo] = {}
        async with httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            timeout=_SECONDS,
            headers={**_HEADERS, "Authorization": f"Bearer {token.reveal()}"},
            transport=self._transport,
        ) as http:
            for page in range(1, _MOST_PAGES + 1):
                listed = await _page(http, page)
                if isinstance(listed, Failure):
                    return listed
                # A repository pushed to between two pages is on both.
                for repo in listed:
                    found.setdefault(repo.name, repo)
                if len(listed) < _A_PAGE:
                    break
        return tuple(found.values())


async def _page(http: httpx.AsyncClient, page: int) -> list[HostedRepo] | Failure:
    asked = {"per_page": _A_PAGE, "sort": "pushed", "page": page}
    try:
        answer = await http.get(_URL, params=asked)
    except httpx.HTTPError:
        # Its own words may name the request, so they are not passed on.
        return _failed("unavailable", "GitHub could not be reached.")
    if answer.status_code != _OK:
        return _refused(answer)
    try:
        return [_repo(as_object(each)) for each in answer.json()]
    except (ValueError, TypeError, Unreadable):
        return _failed("unavailable", "GitHub's list of repositories did not read.")


def _repo(plain: dict[str, Any]) -> HostedRepo:
    name, branch = text_in(plain, "full_name"), text_in(plain, "default_branch")
    # Both go on git's command line later, so neither is taken on trust.
    if not is_github_name(name) or not is_branch_name(branch):
        raise Unreadable("a repository's name or branch is not one git takes")
    # An empty repository was never pushed to.
    pushed = "" if plain.get("pushed_at") is None else text_in(plain, "pushed_at")
    return HostedRepo(name, branch, plain.get("private") is not False, pushed)


def _refused(answer: httpx.Response) -> Failure:
    # GitHub answers 403 both for a token that may not and for one that has
    # asked too often, and only the second has no calls left.
    spent = answer.headers.get("x-ratelimit-remaining") == "0"
    if answer.status_code == 429 or (answer.status_code == 403 and spent):
        return _failed("throttled", "GitHub asked for a slower pace.")
    if answer.status_code in (401, 403):
        return _failed(
            "denied",
            "GitHub turned down the sign-in. Disconnect it, then connect again.",
        )
    return _failed("unavailable", f"GitHub answered {answer.status_code}.")


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)
