"""A look at a folder you chose: what a repository there would be, read with git."""

import os
import subprocess
from pathlib import Path

import pytest

from lamplighter.app.repo_look import Looked, look_at
from lamplighter.ports.owner_records import Repo
from tests.repos_kit import GIT, git_repository, run_git


def test_a_repository_with_a_github_remote_is_read_whole(tmp_path: Path) -> None:
    folder = git_repository(tmp_path / "Shop")
    run_git(folder, "remote", "add", "origin", "https://github.com/made-up/shop.git")
    run_git(folder, "update-ref", "refs/remotes/origin/develop", _commit(folder))
    run_git(
        folder,
        "symbolic-ref",
        "refs/remotes/origin/HEAD",
        "refs/remotes/origin/develop",
    )
    looked = look_at(GIT, folder)
    assert looked.problem is None
    assert looked.repo == Repo(
        name="shop",
        path=str(folder),
        default_branch="develop",
        remote="https://github.com/made-up/shop.git",
        github="made-up/shop",
        test_command=(),
        test_seconds=900,
    )


def test_with_no_remote_the_branch_is_the_one_checked_out(tmp_path: Path) -> None:
    looked = look_at(GIT, git_repository(tmp_path / "notes", branch="trunk"))
    assert looked.repo is not None
    assert (looked.repo.default_branch, looked.repo.remote) == ("trunk", None)
    assert looked.problem is not None and "no remote named origin" in looked.problem


@pytest.mark.parametrize(
    "remote",
    [
        "git@github.com:made-up/shop.git",
        "https://someone@github.com/made-up/shop.git",
        "http://github.com/made-up/shop.git",
    ],
)
def test_a_remote_a_push_may_not_go_to_is_left_out_and_said(
    tmp_path: Path, remote: str
) -> None:
    folder = git_repository(tmp_path / "shop")
    run_git(folder, "remote", "add", "origin", remote)
    looked = look_at(GIT, folder)
    assert looked.repo is not None
    assert (looked.repo.remote, looked.repo.github) == (None, None)
    assert looked.problem is not None and "not an https address" in looked.problem


def test_a_remote_off_github_has_no_name_there(tmp_path: Path) -> None:
    folder = git_repository(tmp_path / "shop")
    remote = "https://git.example.org/made-up/shop.git"
    run_git(folder, "remote", "add", "origin", remote)
    looked = look_at(GIT, folder)
    assert looked.repo is not None and looked.problem is None
    assert looked.repo.remote == remote
    assert looked.repo.github is None


@pytest.mark.parametrize(
    ("folder", "name"),
    [("My Notes.App_2", "my-notes-app-2"), ("(Shop)", "shop"), ("a" * 50, "a" * 40)],
)
def test_the_name_is_the_folder_s_written_as_the_settings_take_one(
    tmp_path: Path, folder: str, name: str
) -> None:
    looked = look_at(GIT, git_repository(tmp_path / folder))
    assert looked.repo is not None and looked.repo.name == name


def test_a_folder_inside_a_repository_names_the_top(tmp_path: Path) -> None:
    top = git_repository(tmp_path / "shop")
    (top / "src").mkdir()
    looked = look_at(GIT, top / "src")
    assert looked == Looked(
        None, f"{top / 'src'} is inside the repository at {top}. Choose that folder."
    )


@pytest.mark.parametrize(
    ("made", "says"),
    [("file", "is not a folder"), ("plain", "is not a git repository")],
)
def test_a_folder_that_is_not_a_repository_is_said(
    tmp_path: Path, made: str, says: str
) -> None:
    folder = tmp_path / "chosen"
    if made == "file":
        folder.write_text("made-up\n")
    else:
        folder.mkdir()
    looked = look_at(GIT, folder)
    assert looked.repo is None and looked.problem is not None
    assert says in looked.problem


@pytest.mark.parametrize("git", ["git", "/nowhere/git"])
def test_a_git_that_is_not_where_the_settings_say_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, git: str
) -> None:
    # A program named `git` here would run if a name with no folder were taken.
    (tmp_path / "git").symlink_to(GIT)
    monkeypatch.chdir(tmp_path)
    looked = look_at(git, git_repository(tmp_path / "shop"))
    assert looked.repo is None
    assert looked.problem == f"git is not at {git}, where the settings say it is."


def test_git_s_own_variables_do_not_point_the_look_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = git_repository(tmp_path / "other", branch="elsewhere")
    shop = git_repository(tmp_path / "shop", branch="trunk")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    looked = look_at(GIT, shop)
    assert looked.repo is not None and looked.repo.default_branch == "trunk"


def test_a_look_changes_nothing_in_the_folder(tmp_path: Path) -> None:
    folder = git_repository(tmp_path / "shop")
    before = _files(folder)
    look_at(GIT, folder)
    assert _files(folder) == before


def _commit(folder: Path) -> str:
    # A commit with no parent and an empty tree, made without a work tree.
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Made Up",
        "GIT_AUTHOR_EMAIL": "made-up@example.com",
        "GIT_COMMITTER_NAME": "Made Up",
        "GIT_COMMITTER_EMAIL": "made-up@example.com",
    }
    tree = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
    done = subprocess.run(
        [GIT, "-C", str(folder), "commit-tree", tree, "-m", "made-up"],
        env=env,
        capture_output=True,
        check=True,
    )
    return done.stdout.decode().strip()


def _files(folder: Path) -> dict[str, tuple[int, int]]:
    return {
        str(path): (path.stat().st_mtime_ns, path.stat().st_size)
        for path in folder.rglob("*")
    }
