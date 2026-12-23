"""The repositories on the fake service: a GitHub account with two of them."""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from lamplighter.ports.owner_records import Repo, RepoListParams, RepoListReturns

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler

REPOS = (
    Repo(name="made-up/shop", default_branch="main", private=False),
    Repo(name="made-up/notes", default_branch="trunk", private=True),
)


def repos_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of the list of repositories."""

    async def listed(params: RepoListParams) -> RepoListReturns:
        del params
        at_pos = len(service.world.changes)
        return RepoListReturns(connected=True, repos=REPOS, at_pos=at_pos)

    return {"repo.list": listed}
