"""The promises of the repository remote port, on every adapter."""

import asyncio
from collections.abc import Mapping
from pathlib import Path

import pytest

from lamplighter.ports import Failure, PullHeads, RepoRemote
from tests.contract.remotes import FORK, KINDS, OWN, RemoteMaker

ONE, TWO = "w" + "1" * 16, "w" + "2" * 16


@pytest.fixture(params=list(KINDS.values()), ids=list(KINDS))
def remote_of(request: pytest.FixtureRequest, tmp_path: Path) -> RemoteMaker:
    return request.param(tmp_path)


def tips(remote: RepoRemote) -> Mapping[str, str]:
    found = asyncio.run(remote.branches("shop"))
    assert not isinstance(found, Failure), found
    return found


def pulled(remote: RepoRemote, number: int) -> PullHeads:
    heads = asyncio.run(remote.fetch_pull("shop", number, "main", ONE))
    assert isinstance(heads, PullHeads), heads
    return heads


def failure_kind(outcome: object) -> str:
    assert isinstance(outcome, Failure), outcome
    return outcome.kind


def test_a_pull_from_a_branch_of_its_own_is_the_repository_s(
    remote_of: RemoteMaker,
) -> None:
    remote = remote_of(True)
    heads = pulled(remote, OWN)
    branches = tips(remote)
    assert heads.head == branches["discount"]
    assert (heads.base_branch, heads.base) == ("main", branches["main"])
    # The pull's branch was made at main's tip, so they parted there.
    assert heads.merge_base == heads.base
    assert heads.head_is_own


def test_a_pull_is_fetched_against_the_base_branch_asked_for(
    remote_of: RemoteMaker,
) -> None:
    remote = remote_of(True)
    heads = asyncio.run(remote.fetch_pull("shop", FORK, "discount", ONE))
    assert isinstance(heads, PullHeads), heads
    assert (heads.base_branch, heads.base) == ("discount", tips(remote)["discount"])


def test_a_fork_s_pull_is_not_the_repository_s(remote_of: RemoteMaker) -> None:
    remote = remote_of(True)
    heads = pulled(remote, FORK)
    assert not heads.head_is_own
    assert heads.head not in tips(remote).values()


def test_a_public_repository_is_fetched_with_no_sign_in(
    remote_of: RemoteMaker,
) -> None:
    assert pulled(remote_of(False), OWN).head_is_own


def test_a_pull_request_or_branch_not_there_is_invalid_input(
    remote_of: RemoteMaker,
) -> None:
    remote = remote_of(True)
    assert failure_kind(asyncio.run(remote.fetch_pull("shop", 99, "main", ONE))) == (
        "invalid_input"
    )
    missing = asyncio.run(remote.fetch_pull("shop", OWN, "release", ONE))
    assert failure_kind(missing) == "invalid_input"


def test_a_base_branch_that_is_no_branch_name_is_invalid_input(
    remote_of: RemoteMaker,
) -> None:
    remote = remote_of(True)
    before = tips(remote)
    # Each would be a refspec of its own making if it reached a fetch.
    for name in ("main:refs/heads/taken", "*", ""):
        outcome = asyncio.run(remote.fetch_pull("shop", OWN, name, ONE))
        assert failure_kind(outcome) == "invalid_input", name
    assert tips(remote) == before


def test_a_repository_not_there_is_invalid_input(remote_of: RemoteMaker) -> None:
    remote = remote_of(True)
    commit = pulled(remote, OWN).head
    outcomes = [
        asyncio.run(remote.fetch_pull("attic", OWN, "main", ONE)),
        asyncio.run(remote.fetch_branches("attic")),
        asyncio.run(remote.branches("attic")),
        asyncio.run(remote.push("attic", commit, ONE)),
    ]
    assert [failure_kind(outcome) for outcome in outcomes] == ["invalid_input"] * 4


def test_the_branches_fetched_into_the_cache_are_the_remote_s(
    remote_of: RemoteMaker,
) -> None:
    remote = remote_of(True)
    assert asyncio.run(remote.fetch_branches("shop")) == tips(remote)


def test_a_push_sets_the_workspace_s_branch_to_that_commit_alone(
    remote_of: RemoteMaker,
) -> None:
    remote = remote_of(True)
    before = tips(remote)
    commit = pulled(remote, OWN).head
    assert asyncio.run(remote.push("shop", commit, ONE)) == commit
    assert tips(remote) == {**before, f"lamplighter/{ONE}": commit}


def test_a_second_push_replaces_the_branch(remote_of: RemoteMaker) -> None:
    remote = remote_of(True)
    first, second = pulled(remote, OWN).head, pulled(remote, FORK).head
    asyncio.run(remote.push("shop", first, ONE))
    asyncio.run(remote.push("shop", first, TWO))
    assert asyncio.run(remote.push("shop", second, ONE)) == second
    branches = tips(remote)
    assert branches[f"lamplighter/{ONE}"] == second
    assert branches[f"lamplighter/{TWO}"] == first


def test_a_push_of_a_commit_the_stage_lacks_is_invalid_and_pushes_nothing(
    remote_of: RemoteMaker,
) -> None:
    remote = remote_of(True)
    head = pulled(remote, OWN).head
    before = tips(remote)
    # Not a commit at all, a branch's name, a commit id nothing has, and
    # two names the stage would know: a short id and the fetched ref.
    names = ("", "main", "f" * 40, head[:12], f"refs/lamplighter/pulls/{ONE}")
    for commit in names:
        outcome = asyncio.run(remote.push("shop", commit, ONE))
        assert failure_kind(outcome) == "invalid_input", commit
    assert tips(remote) == before


def test_a_push_with_no_sign_in_needs_you_and_pushes_nothing(
    remote_of: RemoteMaker,
) -> None:
    remote = remote_of(False)
    before = tips(remote)
    commit = pulled(remote, OWN).head
    assert failure_kind(asyncio.run(remote.push("shop", commit, ONE))) == "needs_user"
    assert tips(remote) == before
