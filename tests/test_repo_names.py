"""One name for several repositories, and each one's folder in their copy."""

import pytest

from lamplighter.ports import folders_of, is_github_name, joined_name, repos_in


def test_the_joined_name_is_the_same_in_any_order_and_splits_again() -> None:
    joined = joined_name(("made-up/site", "made-up/catalogue", "made-up/site"))
    assert joined == joined_name(("made-up/catalogue", "made-up/site"))
    assert repos_in(joined) == ("made-up/catalogue", "made-up/site")
    assert joined_name(["shop"]) == "shop" and repos_in("shop") == ("shop",)


def test_each_repository_s_folder_is_its_name_less_its_owner() -> None:
    joined = joined_name(("made-up/site", "example/catalogue"))
    assert folders_of(joined) == {
        "made-up/site": "site",
        "example/catalogue": "catalogue",
    }


def test_two_that_would_share_a_folder_are_told_apart_by_their_owners() -> None:
    # A Mac's disk takes `Site` and `site` for one folder.
    joined = joined_name(("made-up/Site", "example/site", "example/catalogue"))
    assert folders_of(joined) == {
        "made-up/Site": "made-up@Site",
        "example/site": "example@site",
        "example/catalogue": "catalogue",
    }


@pytest.mark.parametrize(
    "name", ["made-up/site+made-up/catalogue", "made-up/a+b", "made-up@site", "shop"]
)
def test_no_repository_on_github_is_named_as_joined_ones_are(name: str) -> None:
    assert not is_github_name(name)


@pytest.mark.parametrize("name", ["made-up/site", "sam_example/.notes", "m/a_b.c"])
def test_a_repository_s_name_on_github_is_taken(name: str) -> None:
    assert is_github_name(name)


@pytest.mark.parametrize("name", ["-made-up/site", "made-up/..", "made-up/a/b"])
def test_a_name_git_or_a_path_could_misread_is_not(name: str) -> None:
    assert not is_github_name(name)
