"""The fake workspace's own cases, which the git workspace cannot make yet."""

from dataclasses import replace
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.ports import Failure
from tests.workspace_kit import (
    NOW,
    REPOS,
    REVIEW_RULES,
    SHOP_DISCOUNT,
    SHOP_MAIN,
    code_request,
    made,
    run,
)


def test_base_entries_of_a_review_are_the_base_s_and_not_the_head_s(
    tmp_path: Path,
) -> None:
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": REVIEW_RULES})
    review = replace(code_request(), mode="review", head="discount", pull=7)
    made(run(workspace.create("w1", review, NOW)))
    entries = run(workspace.base_entries("w1"))
    assert not isinstance(entries, Failure), entries
    assert sorted(entry.path for entry in entries) == sorted(SHOP_MAIN)
    assert set(SHOP_DISCOUNT) - set(SHOP_MAIN) == {"shop/discount.py"}
