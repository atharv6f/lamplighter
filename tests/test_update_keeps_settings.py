"""`service update` on a clone whose settings file holds your own lines.

Git is real: a made-up "upstream" repository takes the new version's
commits, and the clone the service runs from fetches them. launchctl and
uv are written down only, so no test touches launchd or installs packages.
"""

import io
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from lamplighter.app.launchd import Ran, run_program
from lamplighter.app.service_commands import MAIN_SETTINGS, Mac
from lamplighter.app.service_update import update

SETTINGS = """\
[models.main]
name = "made-up-model"

[models.backup]
name = "made-up-backup"

[service]
log_level = "info"

[rules]
ask_first = true
"""


def git(folder: Path, *args: str) -> str:
    """Run git in a folder as a made-up author, and give what it printed."""
    line = ["git", "-c", "user.name=Made Up", "-c", "user.email=made@up.invalid"]
    done = subprocess.run(
        [*line, *args], cwd=folder, capture_output=True, text=True, check=True
    )
    return done.stdout


def commit(folder: Path, files: dict[str, str]) -> None:
    """Write files in a repository and commit them."""
    for name, text in files.items():
        (folder / name).write_text(text)
    git(folder, "add", *files)
    git(folder, "commit", "-q", "-m", "made-up change")


@dataclass
class Clones:
    """The upstream repository, the clone, and every line the update ran."""

    upstream: Path
    clone: Path
    home: Path
    lines: list[list[str]] = field(default_factory=lambda: list[list[str]]())
    out: io.StringIO = field(default_factory=io.StringIO)
    err: io.StringIO = field(default_factory=io.StringIO)
    # How the new code's check of the settings ends.
    check: Ran = Ran(0, "")

    def run(self, line: Sequence[str], folder: Path | None, seconds: float) -> Ran:
        self.lines.append(list(line))
        if line[0] == "git":
            return run_program(line, folder, seconds)
        return self.check if line[:2] == ["uv", "run"] else Ran(0, "")

    def mac(self) -> Mac:
        return Mac(
            self.home, self.clone, 501, self.run, lambda _: None, self.out, self.err
        )

    def programs(self) -> list[str]:
        return [" ".join(line[:2]) for line in self.lines]

    def settings(self) -> str:
        return (self.clone / MAIN_SETTINGS).read_text()


@pytest.fixture
def clones(tmp_path: Path) -> Clones:
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    git(upstream, "init", "-q", "-b", "main")
    commit(upstream, {MAIN_SETTINGS: SETTINGS, "made_up.py": "x = 1\n"})
    git(tmp_path, "clone", "-q", str(upstream), "clone")
    home = tmp_path / "home"
    home.mkdir()
    return Clones(upstream, tmp_path / "clone", home)


def test_an_update_keeps_your_lines_and_takes_the_new_version_s(
    clones: Clones,
) -> None:
    yours = SETTINGS.replace('"made-up-model"', '"your-own-model"')
    (clones.clone / MAIN_SETTINGS).write_text(yours)
    new = SETTINGS.replace("ask_first = true", "ask_first = true\nask_twice = false")
    commit(clones.upstream, {MAIN_SETTINGS: new, "made_up.py": "x = 2\n"})
    assert update(clones.mac()) == 0
    assert git(clones.clone, "rev-parse", "HEAD") == git(
        clones.upstream, "rev-parse", "HEAD"
    )
    assert (clones.clone / "made_up.py").read_text() == "x = 2\n"
    assert clones.settings() == new.replace('"made-up-model"', '"your-own-model"')
    # Your lines are again a change of your own, and the only one.
    assert git(clones.clone, "status", "--porcelain") == f" M {MAIN_SETTINGS}\n"
    kept = clones.clone / ".git" / "lamplighter-settings-join" / "yours.toml"
    assert kept.read_text() == yours
    assert clones.programs()[-3:] == ["uv sync", "uv run", "launchctl kickstart"]


def test_settings_the_new_code_does_not_load_put_the_clone_back(
    clones: Clones,
) -> None:
    yours = SETTINGS.replace('"made-up-model"', '"your-own-model"')
    (clones.clone / MAIN_SETTINGS).write_text(yours)
    commit(clones.upstream, {"made_up.py": "x = 6\n"})
    before = git(clones.clone, "rev-parse", "HEAD")
    clones.check = Ran(1, "ValueError: made-up.\n")
    mac = clones.mac()
    assert update(mac) == 1
    assert [reason for reason, _ in mac.failures] == ["settings_do_not_load"]
    assert git(clones.clone, "rev-parse", "HEAD") == before
    assert (clones.clone / "made_up.py").read_text() == "x = 1\n"
    assert clones.settings() == yours
    assert clones.programs()[-2:] == ["git reset", "uv sync"]
    assert "is back on the version your service runs" in clones.out.getvalue()


def test_a_sync_that_fails_puts_the_clone_back(clones: Clones) -> None:
    yours = SETTINGS.replace('"made-up-model"', '"your-own-model"')
    (clones.clone / MAIN_SETTINGS).write_text(yours)
    commit(clones.upstream, {"made_up.py": "x = 7\n"})
    before = git(clones.clone, "rev-parse", "HEAD")
    syncs: list[Ran] = [Ran(1, "Made-up: no such package.\n"), Ran(0, "")]

    def failing_sync(line: Sequence[str], folder: Path | None, seconds: float) -> Ran:
        ran = clones.run(line, folder, seconds)
        return syncs.pop(0) if list(line[:2]) == ["uv", "sync"] else ran

    mac = Mac(clones.home, clones.clone, 501, failing_sync, lambda _: None, *_io())
    assert update(mac) == 1
    assert [reason for reason, _ in mac.failures] == ["program_failed"]
    assert git(clones.clone, "rev-parse", "HEAD") == before
    assert clones.settings() == yours
    # Synced again on the old commit, and never checked or restarted.
    assert clones.programs()[-2:] == ["git reset", "uv sync"]
    assert "uv run" not in clones.programs()


def test_a_clash_with_your_lines_changes_nothing(clones: Clones) -> None:
    yours = SETTINGS.replace('"info"', '"debug"')
    (clones.clone / MAIN_SETTINGS).write_text(yours)
    commit(clones.upstream, {MAIN_SETTINGS: SETTINGS.replace('"info"', '"warning"')})
    before = git(clones.clone, "rev-parse", "HEAD")
    mac = clones.mac()
    assert update(mac) == 1
    new = clones.clone / ".git" / "lamplighter-settings-join" / "new.toml"
    assert [reason for reason, _ in mac.failures] == ["settings_clash"]
    assert f"kept at {new}," in mac.failures[0][1]
    assert 'log_level = "warning"' in new.read_text()
    assert git(clones.clone, "rev-parse", "HEAD") == before
    assert clones.settings() == yours
    assert "uv sync" not in clones.programs()
    assert "launchctl kickstart" not in clones.programs()


def test_another_changed_file_stops_the_update_before_it_fetches(
    clones: Clones,
) -> None:
    (clones.clone / MAIN_SETTINGS).write_text(SETTINGS + "# your own note\n")
    (clones.clone / "made_up.py").write_text("x = 3\n")
    mac = clones.mac()
    assert update(mac) == 1
    assert clones.programs() == ["git status"]
    assert mac.failures == [
        (
            "clone_changed",
            f"The clone at {clones.clone} has changed files besides your settings,"
            " so it was not updated: made_up.py. Commit them or put them aside,"
            " then update again.",
        )
    ]


def test_a_clone_that_cannot_move_gets_your_own_file_back(clones: Clones) -> None:
    # A commit of the clone's own means the new version is no fast-forward.
    commit(clones.clone, {"made_up.py": "x = 4\n"})
    yours = SETTINGS.replace('"made-up-backup"', '"your-own-backup"')
    (clones.clone / MAIN_SETTINGS).write_text(yours)
    commit(clones.upstream, {MAIN_SETTINGS: SETTINGS + "[jobs]\n"})
    before = git(clones.clone, "rev-parse", "HEAD")
    mac = clones.mac()
    assert update(mac) == 1
    assert [reason for reason, _ in mac.failures] == ["program_failed"]
    assert "git merge --ff-only" in mac.failures[0][1]
    assert git(clones.clone, "rev-parse", "HEAD") == before
    assert clones.settings() == yours
    assert "uv sync" not in clones.programs()


def test_a_joined_file_that_cannot_be_written_says_where_yours_is(
    clones: Clones,
) -> None:
    yours = SETTINGS.replace('"made-up-model"', '"your-own-model"')
    (clones.clone / MAIN_SETTINGS).write_text(yours)
    commit(clones.upstream, {"made_up.py": "x = 5\n"})
    settings = clones.clone / MAIN_SETTINGS

    def blocked(line: Sequence[str], folder: Path | None, seconds: float) -> Ran:
        ran = clones.run(line, folder, seconds)
        # A folder in the file's place makes its write fail, even for root.
        if list(line[:2]) == ["git", "merge"]:
            settings.unlink()
            settings.mkdir()
        return ran

    mac = Mac(clones.home, clones.clone, 501, blocked, lambda _: None, *_io())
    assert update(mac) == 1
    reason, words = mac.failures[0]
    kept = clones.clone / ".git" / "lamplighter-settings-join" / "yours.toml"
    assert (reason, words.endswith(f"Your own file is kept at {kept}.")) == (
        "write_failed",
        True,
    )
    assert kept.read_text() == yours
    assert "launchctl kickstart" not in clones.programs()


def _io() -> tuple[io.StringIO, io.StringIO]:
    return io.StringIO(), io.StringIO()
