"""The fake's repositories: what the app sees from a look, a save and a removal."""

import asyncio

from lamplighter.ports.owner_records import (
    RepoLookParams,
    RepoLookReturns,
    RepoRemoveParams,
    RepoSaveParams,
)
from tests.owner_link.fake import FakeService, Handler
from tests.repos_kit import repo


def answer(handler: Handler, params: object) -> object:
    """Give what the fake's handler answers to `params`."""

    async def asked() -> object:
        return await handler(params)

    return asyncio.run(asked())


def test_a_look_finds_a_repository_unless_the_folder_says_not() -> None:
    service = FakeService()
    look = service.handlers["repo.look"]
    found = answer(look, RepoLookParams(path="/Users/made-up/code/Shop"))
    assert isinstance(found, RepoLookReturns) and found.problem is None
    assert found.repo is not None and found.repo.name == "shop"
    missing = answer(look, RepoLookParams(path="/Users/made-up/not-code"))
    assert isinstance(missing, RepoLookReturns) and missing.repo is None
    assert missing.problem is not None and missing.problem.source == "harness"


def test_a_save_and_a_removal_each_move_the_position_once() -> None:
    service = FakeService()
    save, remove = service.handlers["repo.save"], service.handlers["repo.remove"]
    answer(save, RepoSaveParams(repo=repo(), rev="seen", request_id="r1"))
    answer(remove, RepoRemoveParams(name="shop", request_id="r2"))
    answer(remove, RepoRemoveParams(name="shop", request_id="r3"))
    assert service.world.changes == [{"repo_saved": "shop"}, {"repo_removed": "shop"}]
