"""Saving and removing a repository through the act runner, and a look at a folder."""

import dataclasses
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.app.code_settings import CodeSettings
from lamplighter.app.link.repos import repo_look
from lamplighter.app.link.wire_repos import RepoParts
from lamplighter.ports.owner_records import (
    Confirm,
    Repo,
    RepoLookParams,
    RepoLookReturns,
    RepoRemoveParams,
    RepoSaveParams,
)
from tests.fake_clock import FakeClock
from tests.link.act_kit import Linked, asked, linked, present, refused, run
from tests.repos_kit import GIT, Home, git_repository, repo


@dataclass
class Bench:
    """The settings file in a made-up home, and the runner with the link's acts."""

    home: Home
    parts: RepoParts
    before: CodeSettings
    link: Linked
    asked: list[int]

    def rev(self) -> str:
        return self.link.mark("repos")

    def save(
        self, asked: Repo, confirm: Confirm | None = None, rev: str | None = None
    ) -> object:
        """Ask to save `asked`, as you saw the repositories at `rev`."""
        params = RepoSaveParams(
            repo=asked,
            rev=self.rev() if rev is None else rev,
            request_id=self._request(confirm),
            confirm=confirm,
        )
        return self.link.act("repo.save", params)

    def remove(self, name: str, confirm: Confirm | None = None) -> object:
        params = RepoRemoveParams(
            name=name, request_id=self._request(confirm), confirm=confirm
        )
        return self.link.act("repo.remove", params)

    def names(self) -> list[str]:
        code = self.parts.held.get()
        return [] if code is None else [each.name for each in code.repos]

    def _request(self, confirm: Confirm | None) -> str:
        # A confirmation is sent again under the request it answers.
        if confirm is None:
            self.asked[0] += 1
        return f"req-{self.asked[0]}"


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Bench:
    home = Home(tmp_path, monkeypatch)
    parts = home.parts()
    link = linked(tmp_path, FakeClock(), parts)
    before = parts.held.get()
    assert before is not None
    return Bench(home, parts, before, link, [0])


def test_a_new_repository_asks_for_presence_then_is_written_and_held(
    bench: Bench,
) -> None:
    shop = repo("shop", path=str(bench.home.shop))
    confirm, lines = asked(bench.save(shop), "strong")
    assert lines[:2] == [
        ("Add a repository coding sessions may copy:", "harness"),
        ("shop", "you"),
    ]
    assert bench.names() == ["notes-app"]
    refused(bench.save(shop, confirm), "proof_refused")
    assert bench.save(shop, present(confirm)) == {"at_pos": 0}
    assert bench.names() == ["notes-app", "shop"]
    assert "shop" in bench.home.settings.read_text()


def test_a_shorter_test_time_is_done_at_once(bench: Bench) -> None:
    shorter = repo("notes-app", test_command=("make", "test"), test_seconds=300)
    assert bench.save(shorter) == {"at_pos": 0}
    code = bench.parts.held.get()
    assert code is not None and code.repos[0].test_seconds == 300


def test_a_change_from_repositories_you_did_not_see_is_refused(bench: Bench) -> None:
    old = bench.rev()
    bench.home.settings.write_text(
        bench.home.settings.read_text().replace('"make", "test"', '"make", "all"')
    )
    shorter = repo("notes-app", test_command=("make", "all"), test_seconds=300)
    refused(bench.save(shorter, rev=old), "changed_since_shown")
    assert bench.parts.held.get() == bench.before


def test_a_repository_the_settings_refuse_is_bad_repo(bench: Bench) -> None:
    nowhere = repo("shop", path="~/code/nowhere")
    confirm, _ = asked(bench.save(nowhere), "strong")
    found = refused(bench.save(nowhere, present(confirm)), "bad_repo")
    assert "holds no .git" in found.message.text
    assert bench.names() == ["notes-app"]


def test_a_removal_is_done_at_once_then_written_and_held(bench: Bench) -> None:
    # It takes power away: the request is the press.
    assert bench.remove("notes-app") == {"at_pos": 0}
    assert bench.names() == []
    assert "notes-app" not in bench.home.settings.read_text()


def test_the_mark_moves_with_the_repositories(bench: Bench) -> None:
    before = bench.rev()
    shorter = repo("notes-app", test_command=("make", "test"), test_seconds=60)
    bench.save(shorter)
    assert bench.rev() != before


def test_a_look_says_what_a_repository_at_a_folder_would_be(
    bench: Bench, tmp_path: Path
) -> None:
    folder = git_repository(tmp_path / "shop", branch="trunk")
    bench.parts.held.put(dataclasses.replace(bench.before, git=GIT))
    found = run(repo_look(bench.link.context, RepoLookParams(path=str(folder))))
    assert isinstance(found, RepoLookReturns)
    assert found.repo is not None and found.repo.default_branch == "trunk"
    assert found.problem is not None and found.problem.source == "harness"
