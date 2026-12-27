"""Your GitHub accounts together: what they list, and which one reaches a repository."""

import asyncio
from collections.abc import Sequence

from lamplighter.adapters.in_memory import InMemoryRepoHost
from lamplighter.app.github_accounts import GitHubAccounts
from lamplighter.ports import Failure, HostedRepo, RepoHost, Secret

LANTERN = HostedRepo("sam-example/lantern", "main", True, "2026-12-01T00:00:00Z")
WICK = HostedRepo("halyard/wick", "main", True, "2026-12-03T00:00:00Z")
SHARED = HostedRepo("halyard/shared", "main", True, "2026-12-02T00:00:00Z")
DOWN = Failure("unavailable", "none", "GitHub did not answer.", "test")


def accounts(
    reach: dict[str, tuple[HostedRepo, ...] | Failure],
    asked: list[str] | None = None,
) -> GitHubAccounts:
    def host(account: str) -> RepoHost:
        if asked is not None:
            asked.append(account)
        return InMemoryRepoHost(reach[account])

    async def token(account: str) -> Secret | Failure:
        return Secret("github", f"made-up-token-of-{account}")

    return GitHubAccounts(lambda: tuple(reach), host, token)


def repos(found: GitHubAccounts) -> Sequence[HostedRepo]:
    listed = asyncio.run(found.repos())
    assert not isinstance(listed, Failure), listed
    return listed


def token(found: GitHubAccounts, account: str | None) -> str:
    given = asyncio.run(found.token_for(account))
    return given.message if isinstance(given, Failure) else given.reveal()


def test_the_repositories_of_every_account_are_one_list_newest_first() -> None:
    both = accounts({"github": (SHARED, LANTERN), "github2": (WICK, SHARED)})
    assert repos(both) == (WICK, SHARED, LANTERN)


def test_an_account_that_cannot_be_read_leaves_out_only_its_own() -> None:
    assert repos(accounts({"github": DOWN, "github2": (WICK,)})) == (WICK,)
    none = accounts({"github": DOWN, "github2": DOWN})
    assert asyncio.run(none.repos()) == DOWN


def test_with_no_account_you_are_told_to_connect_one() -> None:
    found = asyncio.run(accounts({}).repos())
    assert isinstance(found, Failure) and found.kind == "needs_user"
    assert token(accounts({}), None) == "Connect GitHub on the Connections page first."
    assert asyncio.run(accounts({}).accounts_for("halyard/wick")) == {}


def test_each_repository_of_a_copy_has_the_first_account_that_reaches_it() -> None:
    both = accounts({"github": (SHARED, LANTERN), "github2": (WICK, SHARED)})
    name = "halyard/shared+halyard/wick+someone/public"
    assert asyncio.run(both.accounts_for(name)) == {
        "halyard/shared": "github",
        "halyard/wick": "github2",
        # In no list: it may be public, so the main one tries it.
        "someone/public": "github",
    }
    # One that can't list says nothing of what it reaches.
    half = accounts({"github": DOWN, "github2": (WICK,)})
    assert asyncio.run(half.accounts_for("halyard/wick")) == {"halyard/wick": "github2"}
    # It may be the one that reaches this, so no other is tried.
    unknown = asyncio.run(half.accounts_for("halyard/wick+sam-example/lantern"))
    assert isinstance(unknown, Failure) and unknown.kind == "unavailable"
    assert unknown.message == (
        "Which GitHub account reaches sam-example/lantern isn't known."
        " GitHub did not answer."
    )


def test_with_one_account_github_is_not_asked() -> None:
    asked: list[str] = []
    alone = accounts({"github": (LANTERN,)}, asked)
    assert asyncio.run(alone.accounts_for("halyard/wick")) == {"halyard/wick": "github"}
    assert asked == []


def test_no_other_account_stands_in_for_one_that_is_gone() -> None:
    left = accounts({"github": (LANTERN,)})
    assert token(left, "github") == "made-up-token-of-github"
    assert token(left, None) == "made-up-token-of-github"
    assert token(left, "github2") == (
        "The GitHub account this repository came from is no longer connected."
    )
