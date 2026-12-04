"""A review's copy in the git workspace: the fetched head, on the remote's base."""

import sys
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.git_remote import GitRemote
from lamplighter.ports import PullHeads
from tests.contract.made_up_git import GIT, MADE_UP
from tests.contract.remotes import FORK, OWN, made_up_remote, remote_with_a_pull
from tests.test_git_workspace import Shop
from tests.workspace_kit import (
    CODE_RULES,
    LATER,
    NOW,
    code_request,
    failed,
    made,
    review_request,
    run,
    saved,
)

ONE = "w" + "1" * 16
TWO = "w" + "2" * 16


@pytest.fixture
def shop(tmp_path: Path) -> Shop:
    return Shop(tmp_path)


def fetch(shop: Shop, tmp_path: Path, workspace_id: str, number: int) -> PullHeads:
    """Fetch the made-up shop remote's pull request `number`."""
    origin = tmp_path / "remote.git"
    if not origin.exists():
        made_up_remote(tmp_path / "remote-work", origin)
    return fetch_from(shop, origin, workspace_id, number)


def fetch_from(shop: Shop, origin: Path, workspace_id: str, number: int) -> PullHeads:
    """Fetch pull request `number` of the bare remote at `origin`."""
    remote = GitRemote(
        str(shop.root),
        {"shop": origin.as_uri()},
        GIT,
        MADE_UP["PATH"],
        sys.executable,
        FakeSecrets({}),
        lambda _: None,
    )
    heads = run(remote.fetch_pull("shop", number, "main", workspace_id))
    assert isinstance(heads, PullHeads), heads
    return heads


def test_a_review_s_base_from_your_repository_not_the_remote_is_refused(
    shop: Shop, tmp_path: Path
) -> None:
    heads = fetch(shop, tmp_path, ONE, OWN)
    yours = made(run(shop.workspace.create(TWO, code_request(), NOW))).base
    # Your main and the remote's main hold the same files as two commits:
    # a review's base is the remote's.
    assert yours != heads.merge_base
    request = replace(review_request(heads, OWN), base=yours)
    outcome = failed(run(shop.workspace.create(ONE, request, NOW)))
    assert (outcome.kind, "base" in outcome.message) == ("invalid_input", True)


def test_a_file_the_head_holds_that_a_gitignore_names_is_in_the_snapshot(
    shop: Shop, tmp_path: Path
) -> None:
    main = {".gitignore": b"*.log\n", "shop/prices.py": b"PRICE = 1\n"}
    head = {**main, "shop/kept.log": b"kept by the pull request\n"}
    origin = remote_with_a_pull(tmp_path, main, head)
    heads = fetch_from(shop, origin, ONE, 4)
    handle = made(run(shop.workspace.create(ONE, review_request(heads, 4), NOW)))
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    assert [(f.path, f.status) for f in snapshot.files] == [("shop/kept.log", "added")]
    # An edit of it is saved too, as of any file the head has.
    Path(handle.folder, "shop/kept.log").write_bytes(b"changed\n")
    snapshot = saved(run(shop.workspace.diff(ONE, LATER)))
    assert [(f.path, f.added) for f in snapshot.files] == [("shop/kept.log", 1)]


def test_only_a_review_of_your_own_branch_gets_an_environment(
    shop: Shop, tmp_path: Path
) -> None:
    # Under uv rules a create reads the base's uv.lock, which the made-up
    # shop has none of: so a refusal shows the environment was begun.
    with_uv = shop.reopened(replace(CODE_RULES, env="uv"))
    own = fetch(shop, tmp_path, ONE, OWN)
    fork = fetch(shop, tmp_path, TWO, FORK)
    outcome = failed(run(with_uv.create(ONE, review_request(own, OWN), NOW)))
    assert "uv.lock" in outcome.message
    handle = made(run(with_uv.create(TWO, review_request(fork, FORK), NOW)))
    assert not Path(handle.scratch, "venv").exists()
