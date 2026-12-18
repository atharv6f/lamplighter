"""The settings file's repositories, changed one entry at a time and checked first."""

from pathlib import Path

import pytest

from lamplighter.app.repo_entries import repo_entries, with_repo, without_repo
from lamplighter.ports import Failure
from tests.repos_kit import Home, repo


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Home:
    return Home(tmp_path, monkeypatch)


def test_a_new_repository_is_added_after_the_last_and_the_rest_is_kept(
    home: Home,
) -> None:
    text = home.settings.read_text()
    changed = with_repo(text, repo("shop", test_seconds=600))
    assert isinstance(changed, str)
    assert changed.startswith(text.rstrip("\n"))
    entries = repo_entries(changed)
    assert not isinstance(entries, Failure)
    assert [entry["name"] for entry in entries] == ["notes-app", "shop"]
    assert entries[1] == {
        "name": "shop",
        "path": "~/code/shop",
        "default_branch": "main",
        "test_command": ["make", "check"],
        "test_seconds": 600,
    }


def test_a_changed_repository_keeps_the_keys_the_form_does_not_hold(
    home: Home,
) -> None:
    text = home.settings.read_text()
    asked = repo("notes-app", path=str(home.notes), test_command=("make", "test"))
    changed = with_repo(text, asked)
    assert isinstance(changed, str)
    # The folder is the one the file names, so its `~/` stays.
    assert '"~/code/notes-app"' in changed
    assert "# The repository the notes are written in." in changed
    entries = repo_entries(changed)
    assert not isinstance(entries, Failure)
    assert entries == [
        {
            "name": "notes-app",
            "path": "~/code/notes-app",
            "test_command": ["make", "test"],
            "protected": ["tests"],
            "default_branch": "main",
            "test_seconds": 900,
        }
    ]


def test_a_remote_taken_away_is_no_longer_written(home: Home) -> None:
    pushes = repo("shop", remote="https://git.example.org/shop.git", github="made/shop")
    added = with_repo(home.settings.read_text(), pushes)
    assert isinstance(added, str) and "git.example.org" in added
    taken = with_repo(added, repo("shop"))
    assert isinstance(taken, str)
    assert "git.example.org" not in taken and "made/shop" not in taken


def test_a_repository_is_removed_by_name_and_one_not_named_is_none(
    home: Home,
) -> None:
    text = home.settings.read_text()
    removed = without_repo(text, "notes-app")
    assert isinstance(removed, str)
    assert repo_entries(removed) == []
    assert without_repo(text, "shop") is None


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("[code\n", "is not TOML that can be read"),
        ('[code]\nrepos = "notes-app"\n', "code.repos is not a list of tables"),
        ("code = 3\n", "code.repos is not a list of tables"),
        ("[code]\nrepos = [1]\n", "code.repos is not a list of tables"),
    ],
)
def test_a_file_whose_repositories_cannot_be_found_for_sure_is_refused(
    text: str, says: str
) -> None:
    for answer in (
        repo_entries(text),
        with_repo(text, repo()),
        without_repo(text, "shop"),
    ):
        assert isinstance(answer, Failure), answer
        assert answer.kind == "invalid_input" and says in answer.message


def test_a_file_with_no_code_table_has_no_repositories() -> None:
    assert repo_entries('[store]\ndir = "~/made-up"\n') == []
