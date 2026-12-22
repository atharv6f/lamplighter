"""The repository host for tests: made-up repositories in memory."""

from lamplighter.ports import Failure, HostedRepo


class InMemoryRepoHost:
    """Made-up repositories, or the failure of a host. Satisfies RepoHost."""

    def __init__(self, repos: tuple[HostedRepo, ...] | Failure) -> None:
        """Give `repos` at each call, in the order they are given here."""
        self.answer = repos

    async def repos(self) -> tuple[HostedRepo, ...] | Failure:
        """Give the made-up repositories, or the failure."""
        return self.answer
