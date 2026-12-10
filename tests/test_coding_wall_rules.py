"""The script that checks a coding session's wall on a Mac, run on CI's Mac.

Its parts that are not the wall's tests run here, so the script is known
to work before it runs on the Mac it is for.
"""

import pytest

from scripts.measure.coding_wall_rules import (
    hard_link_outcome,
    large_profile_cost,
    made_folders,
)

pytestmark = pytest.mark.sandbox


def test_the_hard_link_gets_an_answer() -> None:
    with made_folders("wall-rules-test") as folders:
        outcome, answered = hard_link_outcome(folders)
    assert answered, outcome


def test_a_profile_of_as_many_frozen_paths_as_a_copy_may_have_starts_a_command() -> (
    None
):
    with made_folders("wall-rules-test") as folders:
        saw, started = large_profile_cost(folders)
    assert started, saw


def test_the_folders_are_removed_after() -> None:
    with made_folders("wall-rules-test") as folders:
        (folders.work / "made-up.txt").write_text("made-up")
    assert not folders.root.exists()
