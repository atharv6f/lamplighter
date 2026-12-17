"""The capability `repos` on the fake service: a look, a save and a removal.

The fake holds the repositories in memory. A look at a folder whose name
starts with `not-` finds no repository, so the app can show both answers.
The fake sends no challenge, so a save or a removal is done at once.
"""

from collections.abc import Mapping
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from lamplighter.core.link import marked
from lamplighter.ports.owner_records import (
    Repo,
    RepoLookParams,
    RepoLookReturns,
    RepoRemoveParams,
    RepoRemoveReturns,
    RepoSaveParams,
    RepoSaveReturns,
)

if TYPE_CHECKING:
    from tests.owner_link.fake import FakeService, Handler


def repos_calls(service: "FakeService") -> Mapping[str, "Handler"]:
    """Give the fake's handler of each call of `repos`."""
    held: dict[str, Repo] = {}

    async def look(params: RepoLookParams) -> RepoLookReturns:
        at_pos = len(service.world.changes)
        name = PurePosixPath(params.path).name
        if name.startswith("not-"):
            problem = marked(f"{params.path} is not a git repository.", "harness")
            return RepoLookReturns(repo=None, problem=problem, at_pos=at_pos)
        found = Repo(
            name=name.lower(),
            path=params.path,
            default_branch="main",
            remote=f"https://github.com/made-up/{name.lower()}.git",
            github=f"made-up/{name.lower()}",
            test_command=(),
            test_seconds=900,
        )
        return RepoLookReturns(repo=found, problem=None, at_pos=at_pos)

    async def save(params: RepoSaveParams) -> RepoSaveReturns:
        held[params.repo.name] = params.repo
        service.world.changes.append({"repo_saved": params.repo.name})
        return RepoSaveReturns(at_pos=len(service.world.changes))

    async def remove(params: RepoRemoveParams) -> RepoRemoveReturns:
        if held.pop(params.name, None) is not None:
            service.world.changes.append({"repo_removed": params.name})
        return RepoRemoveReturns(at_pos=len(service.world.changes))

    return {"repo.look": look, "repo.save": save, "repo.remove": remove}
