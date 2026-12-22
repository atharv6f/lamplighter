"""You list the repositories of your GitHub account, on the link."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryRepoHost
from lamplighter.app.link.coding import repo_list
from lamplighter.core import NoCoding
from lamplighter.core.link import marked
from lamplighter.ports import Failure, FailureKind, HostedRepo
from lamplighter.ports import owner_records as records
from tests.link.copies_kit import FIRST, CopiesBench, copies_bench

SHOP = HostedRepo("made-up/shop", "main", private=False)
NOTES = HostedRepo("made-up/notes", "trunk", private=True)


@pytest.fixture
def bench(tmp_path: Path) -> CopiesBench:
    made = copies_bench(tmp_path)
    # A session that worked in a copy, so the log's head is past its start.
    made.worked_in("s" + "1" * 16, FIRST)
    return made


def _listed(bench: CopiesBench) -> records.RepoListReturns:
    found = asyncio.run(repo_list(bench.context(), records.RepoListParams()))
    assert isinstance(found, records.RepoListReturns), found
    return found


def test_the_repositories_are_the_account_s_in_the_order_github_gives(
    bench: CopiesBench,
) -> None:
    bench.host = InMemoryRepoHost((NOTES, SHOP))

    listed = _listed(bench)

    assert listed.connected and listed.problem is None
    assert listed.repos == (
        records.Repo(name="made-up/notes", default_branch="trunk", private=True),
        records.Repo(name="made-up/shop", default_branch="main", private=False),
    )
    head = asyncio.run(bench.log.head())
    assert not isinstance(head, Failure) and head > 0
    assert listed.at_pos == head


def test_an_account_not_connected_is_no_problem(bench: CopiesBench) -> None:
    bench.host = InMemoryRepoHost(Failure("needs_user", "none", "Made up.", "test"))

    listed = _listed(bench)

    assert (listed.connected, listed.repos, listed.problem) == (False, (), None)


@pytest.mark.parametrize("kind", ["denied", "unavailable", "throttled"])
def test_a_list_that_cannot_be_read_says_why(
    bench: CopiesBench, kind: FailureKind
) -> None:
    bench.host = InMemoryRepoHost(Failure(kind, "none", "Made up.", "test"))

    listed = _listed(bench)

    assert listed.connected and listed.repos == ()
    assert listed.problem == marked("Made up.", "harness")


def test_with_coding_off_the_list_says_why(bench: CopiesBench) -> None:
    bench.host = NoCoding("No made-up git is here.")

    listed = _listed(bench)

    assert not listed.connected and listed.repos == ()
    assert listed.problem == marked("No made-up git is here.", "harness")
