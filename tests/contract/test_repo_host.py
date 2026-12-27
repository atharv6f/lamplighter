"""Each repository host lists what its account reaches, and says why it cannot."""

import asyncio
from collections.abc import Callable, Mapping
from functools import partial

import httpx
import pytest

from lamplighter.adapters.github_repos import GitHubRepos
from lamplighter.adapters.in_memory import InMemoryRepoHost
from lamplighter.ports import Failure, FailureKind, HostedRepo, RepoHost
from tests.github_sign_in import NOT_CONNECTED, signed_in, signed_out

TOKEN = "made-up-token"
SHOP = HostedRepo("made-up/shop", "main", private=False)
NOTES = HostedRepo("made-up/notes.app", "trunk", private=True)

# What the account's host does: it lists, or it refuses in one way.
type HostMaker = Callable[[tuple[HostedRepo, ...] | FailureKind], RepoHost]


def _in_memory(does: tuple[HostedRepo, ...] | FailureKind) -> RepoHost:
    if isinstance(does, tuple):
        return InMemoryRepoHost(does)
    return InMemoryRepoHost(Failure(does, "none", "Made up.", "test"))


# How GitHub answers for each failure, but for a sign-in that is not there.
_REFUSALS: Mapping[FailureKind, httpx.Response] = {
    "denied": httpx.Response(401, json={"message": "Bad credentials"}),
    "unavailable": httpx.Response(502, text="made-up gateway"),
    "throttled": httpx.Response(429, json={"message": "Slow down"}),
}


def _github(does: tuple[HostedRepo, ...] | FailureKind) -> RepoHost:
    def answer(request: httpx.Request) -> httpx.Response:
        del request
        if not isinstance(does, tuple):
            return _REFUSALS[does]
        return httpx.Response(200, json=[listed(repo) for repo in does])

    token = signed_out if does == "needs_user" else signed_in(TOKEN)
    return GitHubRepos(partial(token, ""), httpx.MockTransport(answer))


def listed(repo: HostedRepo) -> dict[str, object]:
    """Give a repository as GitHub's list gives it, with a field of the many more."""
    return {
        "full_name": repo.name,
        "default_branch": repo.default_branch,
        "private": repo.private,
        "description": "Made up.",
    }


@pytest.fixture(params=[_in_memory, _github], ids=["in_memory", "github"])
def make(request: pytest.FixtureRequest) -> HostMaker:
    return request.param


def test_the_repositories_come_in_the_host_s_order(make: HostMaker) -> None:
    host = make((NOTES, SHOP))
    assert asyncio.run(host.repos()) == (NOTES, SHOP)
    # Asked again, it lists again.
    assert asyncio.run(host.repos()) == (NOTES, SHOP)


def test_an_account_with_none_lists_none(make: HostMaker) -> None:
    assert asyncio.run(make(()).repos()) == ()


@pytest.mark.parametrize("kind", ["needs_user", "denied", "unavailable", "throttled"])
def test_a_list_that_cannot_be_had_says_which_way(
    make: HostMaker, kind: FailureKind
) -> None:
    found = asyncio.run(make(kind).repos())
    assert isinstance(found, Failure)
    assert (found.kind, found.effect) == (kind, "none")


def _asked(
    answer: Callable[[httpx.Request], httpx.Response],
) -> tuple[tuple[HostedRepo, ...] | Failure, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def noted(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return answer(request)

    host = GitHubRepos(partial(signed_in(TOKEN), ""), httpx.MockTransport(noted))
    return asyncio.run(host.repos()), requests


def test_github_is_asked_with_the_token_in_its_header_alone() -> None:
    _, [request] = _asked(lambda _: httpx.Response(200, json=[]))
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert request.url.scheme == "https" and request.url.host == "api.github.com"
    assert TOKEN not in str(request.url)


def test_a_long_list_is_read_page_by_page_and_cut_at_its_end() -> None:
    def many(page: int) -> list[HostedRepo]:
        return [HostedRepo(f"made-up/r{page}-{n}", "main", True) for n in range(100)]

    def page(request: httpx.Request) -> httpx.Response:
        number = int(request.url.params["page"])
        # The last of a page is on the next one too, as after a push between.
        again = [] if number == 1 else [many(number - 1)[-1]]
        return httpx.Response(200, json=[listed(r) for r in again + many(number)])

    found, requests = _asked(page)
    assert isinstance(found, tuple)
    assert [request.url.params["page"] for request in requests] == list("12345")
    assert found == tuple(repo for number in range(1, 6) for repo in many(number))


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(200, text="not a list"),
        httpx.Response(200, json={"message": "made up"}),
        httpx.Response(200, json=[{"full_name": "made-up/shop"}]),
        httpx.Response(200, json=[{**listed(SHOP), "full_name": "--upload-pack=x"}]),
        httpx.Response(200, json=[{**listed(SHOP), "default_branch": "a..b"}]),
        httpx.Response(302, headers={"location": "https://example.com/"}),
    ],
)
def test_an_answer_that_is_no_list_of_repositories_is_unavailable(
    answer: httpx.Response,
) -> None:
    found, requests = _asked(lambda _: answer)
    assert isinstance(found, Failure) and found.kind == "unavailable"
    assert len(requests) == 1


def test_a_403_is_a_slower_pace_only_with_no_calls_left() -> None:
    spent = {"x-ratelimit-remaining": "0"}
    found, _ = _asked(lambda _: httpx.Response(403, headers=spent))
    assert isinstance(found, Failure) and found.kind == "throttled"
    left = {"x-ratelimit-remaining": "12"}
    found, _ = _asked(lambda _: httpx.Response(403, headers=left))
    assert isinstance(found, Failure) and found.kind == "denied"


def test_a_network_that_fails_never_shows_the_request() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"no route with {TOKEN}", request=request)

    found, _ = _asked(broken)
    assert isinstance(found, Failure) and found.kind == "unavailable"
    assert TOKEN not in found.message


def test_no_token_asks_github_nothing() -> None:
    def never(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"{request.url} was asked")

    host = GitHubRepos(partial(signed_out, ""), httpx.MockTransport(never))
    assert asyncio.run(host.repos()) == NOT_CONNECTED
