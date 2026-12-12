"""How much a yes each change of a repository takes."""

import pytest

from lamplighter.core.link import Difference, level_of
from lamplighter.core.link.levels_repos import REPO_LEVELS
from lamplighter.ports.json_value import JsonValue

ROW = REPO_LEVELS["repo.save"]
REMOTE = "https://git.example.org/shop.git"


@pytest.mark.parametrize(
    ("field", "before", "after"),
    [
        ("repo", None, "shop"),
        ("path", "~/code/shop", "~/code/other"),
        ("default_branch", "main", "trunk"),
        ("github", None, "made-up/shop"),
        ("github", "made-up/shop", "made-up/other"),
        ("github", "made-up/shop", None),
        ("test_command", ["make", "check"], ["make", "test"]),
        ("remote", None, REMOTE),
        ("remote", REMOTE, "https://git.example.org/other.git"),
        ("test_seconds", 600, 900),
        ("test_seconds", 600, 600.5),
    ],
)
def test_a_change_that_adds_power_or_moves_it_is_strong(
    field: str, before: JsonValue, after: JsonValue
) -> None:
    found = level_of(ROW, (Difference(field, before, after),), {})
    assert found.level == "strong"


@pytest.mark.parametrize(
    ("field", "before", "after"),
    [("remote", REMOTE, None), ("test_seconds", 900, 600)],
)
def test_a_change_that_only_takes_power_away_is_done_at_once(
    field: str, before: JsonValue, after: JsonValue
) -> None:
    found = level_of(ROW, (Difference(field, before, after),), {})
    assert found.level == "none"


def test_one_strong_change_makes_the_whole_save_strong() -> None:
    differences = (
        Difference("test_seconds", 900, 600),
        Difference("default_branch", "main", "trunk"),
    )
    assert level_of(ROW, differences, {}).level == "strong"


def test_a_field_with_no_rule_is_strong() -> None:
    found = level_of(ROW, (Difference("made_up", 1, 2),), {})
    assert found.level == "strong"
