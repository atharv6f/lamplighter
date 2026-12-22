"""The fake's repositories: what the app sees from a list of them."""

import asyncio

from lamplighter.ports.owner_records import RepoListParams, RepoListReturns
from tests.owner_link.fake import FakeService, Handler
from tests.owner_link.fake_repos import REPOS


def answer(handler: Handler, params: object) -> object:
    """Give what the fake's handler answers to `params`."""

    async def asked() -> object:
        return await handler(params)

    return asyncio.run(asked())


def test_the_fake_lists_the_repositories_of_a_connected_account() -> None:
    listed = answer(FakeService().handlers["repo.list"], RepoListParams())
    assert isinstance(listed, RepoListReturns)
    assert listed.connected and listed.repos == REPOS and listed.problem is None
