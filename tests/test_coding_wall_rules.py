"""The script that checks a coding session's wall on a Mac, run on CI's Mac.

Its parts that are not the wall's tests run here, so the script is known
to work before it runs on the Mac it is for.
"""

import pytest

from scripts.measure.coding_wall_rules import (
    Folders,
    hard_link_outcome,
    large_profile_cost,
)

pytestmark = pytest.mark.sandbox

OUTCOMES = {
    "the hard link could not be made",
    "the hard link was made, and a write through it changed the frozen file",
    "the hard link was made, and a write through it went somewhere else",
    "the hard link was made, and a write through it was refused",
}


def test_the_hard_link_outcome_is_one_the_script_can_name() -> None:
    folders = Folders("wall-rules-test")
    try:
        outcome = hard_link_outcome(folders)
    finally:
        folders.remove()
    assert outcome in OUTCOMES


def test_a_profile_of_twenty_thousand_frozen_files_starts_a_command() -> None:
    folders = Folders("wall-rules-test")
    try:
        plain, large = large_profile_cost(folders)
    finally:
        folders.remove()
    assert plain > 0
    assert large > 0
