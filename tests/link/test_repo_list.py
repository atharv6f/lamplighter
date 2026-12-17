"""You list the repositories coding sessions read, on the link."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.code_settings import CodeSettings
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.coding import repo_list
from lamplighter.app.link.link_coding import LinkCoding
from lamplighter.app.link.repos import repos_mark, save_plan
from lamplighter.app.link.wire_repos import RepoParts
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records
from tests.link.copies_kit import FIRST, copies_bench
from tests.link.test_notices import context_of
from tests.link.test_repos import saving, written
from tests.repos_kit import Home, held_code, repo


@dataclasses.dataclass
class ListBench:
    """The settings file in a made-up home, and the link that lists its repositories."""

    home: Home
    parts: RepoParts
    log: InMemoryEventLog
    coding_on: bool = True

    def context(self) -> LinkContext:
        coding = LinkCoding(
            copies=lambda: None, holders=lambda: None, settings=self._settings
        )
        own = OwnParts([coding, self.parts])
        return dataclasses.replace(context_of(self.log), own=own)

    def listed(self) -> records.RepoListReturns:
        found = asyncio.run(repo_list(self.context(), records.RepoListParams()))
        assert isinstance(found, records.RepoListReturns), found
        return found

    def _settings(self) -> CodeSettings | None:
        return held_code(self.parts) if self.coding_on else None


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListBench:
    home = Home(tmp_path, monkeypatch)
    # A session that worked in a copy, so the log's head is past its start.
    copies = copies_bench(tmp_path / "work")
    copies.worked_in("s" + "1" * 16, FIRST)
    return ListBench(home, home.parts(), copies.log)


def test_the_repositories_are_the_ones_coding_sessions_read(
    bench: ListBench,
) -> None:
    listed = bench.listed()

    assert listed.repos == (
        records.Repo(
            name="notes-app",
            # The settings name it under `~`, which they read as your home.
            path=str(bench.home.notes),
            default_branch="main",
            remote=None,
            github=None,
            test_command=("make", "test"),
            test_seconds=900,
        ),
    )
    assert listed.rev == repos_mark(bench.home.settings.read_text())
    head = asyncio.run(bench.log.head())
    assert not isinstance(head, Failure) and head > 0
    assert listed.at_pos == head


def test_a_repository_saved_through_the_link_shows_at_once(bench: ListBench) -> None:
    before = bench.listed()
    shop = repo("shop", path=str(bench.home.shop))

    written(save_plan(bench.parts, saving(shop)))

    after = bench.listed()
    assert [each.name for each in after.repos] == ["notes-app", "shop"]
    assert after.rev == repos_mark(bench.home.settings.read_text()) != before.rev


def test_with_coding_sessions_off_there_is_none(bench: ListBench) -> None:
    bench.coding_on = False

    listed = bench.listed()

    assert listed.repos == ()
    # The mark is still the file's, which a save checks.
    assert listed.rev == repos_mark(bench.home.settings.read_text())
