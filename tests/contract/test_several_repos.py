"""A copy of several repositories, and what of it goes to each one's remote."""

import asyncio
import dataclasses
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from lamplighter.adapters.git_remote import GitRemote, script_helper
from lamplighter.ports import (
    Failure,
    PartSave,
    WorkspaceHandle,
    WorkspaceRequest,
    joined_name,
)
from tests.contract.made_up_git import GIT, MADE_UP
from tests.contract.several import BOTH, CATALOGUE, SEVERAL_KINDS, SITE, Several
from tests.github_sign_in import signed_in
from tests.workspace_kit import NOW, code_request

ONE, TWO = "w" + "1" * 16, "w" + "2" * 16
AUTHOR = "A Made-up Coder <coder@example.com>"


@pytest.fixture(params=list(SEVERAL_KINDS.values()), ids=list(SEVERAL_KINDS))
def several(request: pytest.FixtureRequest, tmp_path: Path) -> Several:
    return request.param(tmp_path)


def asked() -> WorkspaceRequest:
    return dataclasses.replace(code_request(), repo=BOTH)


def copied(several: Several, workspace_id: str = ONE) -> WorkspaceHandle:
    made = asyncio.run(several.workspace.create(workspace_id, asked(), NOW))
    assert isinstance(made, WorkspaceHandle), made
    # The commit it is made at is the one this gives, however often it is asked.
    assert asyncio.run(several.remote.fetch_for_copy(BOTH)) == made.base
    return made


def saved(several: Several, handle: WorkspaceHandle, **files: str) -> str:
    """Write each file, `folder__name` for `folder/name`, and give the save's commit."""
    for path, text in files.items():
        place = Path(handle.folder, *path.split("__")).with_suffix(".py")
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(text)
    save = asyncio.run(several.workspace.diff(handle.workspace_id, NOW))
    assert not isinstance(save, Failure) and save.commit is not None, save
    return save.commit


def part(several: Several, handle: WorkspaceHandle, repo: str, commit: str) -> PartSave:
    held = asyncio.run(several.remote.part_save(BOTH, repo, handle.base, commit))
    assert isinstance(held, PartSave), held
    return held


def test_the_copy_has_each_repository_in_a_folder_of_its_own(several: Several) -> None:
    folder = Path(copied(several).folder)

    assert (folder / "site" / "README.md").read_text() == "A site.\n"
    assert (folder / "site" / "a" / "page.py").read_text() == "A = 1\n"
    assert (folder / "catalogue" / "README.md").read_text() == "A catalogue.\n"
    names = {path.name for path in folder.iterdir()} - {".git", ".lamplighter"}
    assert names == {"site", "catalogue"}


def test_a_second_copy_of_the_same_repositories_starts_at_the_same_commit(
    several: Several,
) -> None:
    assert copied(several, ONE).base == copied(several, TWO).base


def test_each_change_is_pushed_to_its_own_repository_alone(several: Several) -> None:
    handle = copied(several)
    commit = saved(several, handle, site__new="B = 2\n")

    async def push() -> str | Failure:
        held = await several.remote.part_save(BOTH, SITE, handle.base, commit)
        assert isinstance(held, PartSave), held
        made = await several.remote.commit_for_push(
            SITE, ONE, held.commit, "Add B", AUTHOR
        )
        assert isinstance(made, str), made
        return await several.remote.push(SITE, made, ONE)

    pushed = asyncio.run(push())
    site = asyncio.run(several.remote.branches(SITE))
    catalogue = asyncio.run(several.remote.branches(CATALOGUE))
    assert not isinstance(site, Failure) and not isinstance(catalogue, Failure)
    assert site[f"lamplighter/{ONE}"] == pushed
    assert set(catalogue) == {"main"}


def test_what_a_save_holds_starts_from_the_repository_s_own_branch(
    several: Several,
) -> None:
    handle = copied(several)
    commit = saved(several, handle, site__new="B = 2\n", catalogue__new="C = 3\n")
    site = asyncio.run(several.remote.branches(SITE))
    assert not isinstance(site, Failure)

    held = part(several, handle, SITE, commit)
    assert held.base == site["trunk"]
    assert held == part(several, handle, SITE, commit)
    # A change of the other one is no change of this one.
    later = saved(several, handle, catalogue__new="C = 4\n")
    assert part(several, handle, CATALOGUE, later) != part(
        several, handle, CATALOGUE, commit
    )


def test_a_repository_with_no_change_holds_nothing_to_push(several: Several) -> None:
    handle = copied(several)
    # A file beside the folders belongs to neither repository.
    commit = saved(several, handle, site__new="B = 2\n", beside="D = 4\n")
    held = asyncio.run(several.remote.part_save(BOTH, CATALOGUE, handle.base, commit))
    assert held is None


def test_a_repository_whose_folder_is_gone_holds_the_change(several: Several) -> None:
    handle = copied(several)
    shutil.rmtree(Path(handle.folder, "catalogue"))
    commit = saved(several, handle)
    assert part(several, handle, CATALOGUE, commit).commit != commit


def test_a_repository_or_a_save_that_is_not_there_is_invalid(several: Several) -> None:
    handle = copied(several)
    commit = saved(several, handle, site__new="B = 2\n")
    for name, repo, snapshot in (
        (BOTH, "made-up/garden", commit),
        (BOTH, SITE, "f" * 40),
        (SITE, CATALOGUE, commit),
    ):
        held = asyncio.run(several.remote.part_save(name, repo, handle.base, snapshot))
        assert isinstance(held, Failure) and held.kind == "invalid_input", held


def test_a_repository_that_cannot_be_fetched_stops_the_copy(several: Several) -> None:
    fetched = asyncio.run(several.remote.fetch_for_copy(f"{SITE}+made-up/garden"))
    assert isinstance(fetched, Failure) and fetched.kind == "invalid_input"


def test_two_repositories_at_one_commit_are_still_two(tmp_path: Path) -> None:
    # A fork just made is at the very commit of the one it was forked from.
    several = SEVERAL_KINDS["git"](tmp_path)
    fork, both = "example/site", joined_name((SITE, "example/site"))
    origin = (tmp_path / "origins" / SITE).as_uri()
    remote = GitRemote(
        str(tmp_path / "code"),
        {SITE: origin, fork: origin},
        GIT,
        MADE_UP["PATH"],
        script_helper(sys.executable),
        signed_in("made-up-token"),
    )
    base = asyncio.run(remote.fetch_for_copy(both))
    alone = asyncio.run(several.remote.fetch_for_copy(SITE))
    assert isinstance(base, str) and base != alone
    for repo in (SITE, fork):
        assert asyncio.run(remote.part_save(both, repo, base, base)) is None


def test_a_copy_keeps_the_account_each_repository_was_fetched_with(
    tmp_path: Path,
) -> None:
    several = SEVERAL_KINDS["git"](tmp_path)
    parts = vars(several.workspace)
    fetch = parts["_fetch"]
    first = {SITE: "github2", CATALOGUE: "github"}

    async def fetched(repo: str) -> Mapping[str, str] | Failure:
        failed = await fetch(repo)
        return failed if isinstance(failed, Failure) else first

    parts["_fetch"] = fetched
    assert copied(several).accounts == first
    parts["_fetch"] = fetch
    # Asked again, it is the copy there is, read from its file.
    assert copied(several).accounts == first
