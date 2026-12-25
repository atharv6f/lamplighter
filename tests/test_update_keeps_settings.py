"""`service update` on a clone whose settings file holds your own lines."""

import io
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.app.launchd import Ran
from lamplighter.app.service_commands import MAIN_SETTINGS, Mac
from lamplighter.app.service_update import update
from tests.update_clones import SETTINGS, Clones, commit, git, idle, made_clones


@pytest.fixture
def clones(tmp_path: Path) -> Clones:
    return made_clones(tmp_path)


def test_an_update_keeps_your_lines_and_takes_the_new_version_s(
    clones: Clones,
) -> None:
    yours = SETTINGS.replace('"made-up-model"', '"your-own-model"')
    (clones.clone / MAIN_SETTINGS).write_text(yours)
    new = SETTINGS.replace("ask_first = true", "ask_first = true\nask_twice = false")
    commit(clones.upstream, {MAIN_SETTINGS: new, "made_up.py": "x = 2\n"})
    assert update(clones.mac(), idle) == 0
    assert git(clones.clone, "rev-parse", "HEAD") == git(
        clones.upstream, "rev-parse", "HEAD"
    )
    assert (clones.clone / "made_up.py").read_text() == "x = 2\n"
    assert clones.settings() == new.replace('"made-up-model"', '"your-own-model"')
    # Your lines are again a change of your own, and the only one.
    assert git(clones.clone, "status", "--porcelain") == f" M {MAIN_SETTINGS}\n"
    kept = clones.clone / ".git" / "lamplighter-settings-join" / "yours.toml"
    assert kept.read_text() == yours
    assert clones.programs()[-4:] == [
        "uv sync",
        "uv run",
        "launchctl print",
        "launchctl kickstart",
    ]


def test_settings_the_new_code_does_not_load_put_the_clone_back(
    clones: Clones,
) -> None:
    yours = SETTINGS.replace('"made-up-model"', '"your-own-model"')
    (clones.clone / MAIN_SETTINGS).write_text(yours)
    commit(clones.upstream, {"made_up.py": "x = 6\n"})
    before = git(clones.clone, "rev-parse", "HEAD")
    clones.check = Ran(1, "ValueError: made-up.\n")
    mac = clones.mac()
    assert update(mac, idle) == 1
    assert [reason for reason, _ in mac.failures] == ["settings_do_not_load"]
    assert git(clones.clone, "rev-parse", "HEAD") == before
    assert (clones.clone / "made_up.py").read_text() == "x = 1\n"
    assert clones.settings() == yours
    assert clones.programs()[-2:] == ["git reset", "uv sync"]
    assert "is back on the version it had" in clones.out.getvalue()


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
    assert update(mac, idle) == 1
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
    assert update(mac, idle) == 1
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
    assert update(mac, idle) == 1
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
    yours = SETTINGS.replace('"made-up-backup"', '"your-own-backup"')
    (clones.clone / MAIN_SETTINGS).write_text(yours)
    commit(clones.upstream, {MAIN_SETTINGS: SETTINGS + "[jobs]\n"})
    before = clones.head()

    def no_merge(line: Sequence[str], folder: Path | None, seconds: float) -> Ran:
        if list(line[:2]) == ["git", "merge"]:
            return Ran(1, "Made-up: the disk is full.\n")
        return clones.run(line, folder, seconds)

    mac = Mac(clones.home, clones.clone, 501, no_merge, lambda _: None, *_io())
    assert update(mac, idle) == 1
    assert [reason for reason, _ in mac.failures] == ["program_failed"]
    assert "git merge --ff-only" in mac.failures[0][1]
    assert clones.head() == before
    assert clones.settings() == yours
    assert "launchctl kickstart" not in clones.programs()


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
    assert update(mac, idle) == 1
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


@pytest.mark.parametrize("cut_off_at", ["checkout", "merge", "reset"])
def test_lines_that_were_out_when_an_update_was_killed_come_back(
    clones: Clones, cut_off_at: str
) -> None:
    yours = SETTINGS.replace('"made-up-model"', '"your-own-model"')
    (clones.clone / MAIN_SETTINGS).write_text(yours)
    new = SETTINGS.replace("ask_first = true", "ask_first = true\nask_twice = false")
    commit(clones.upstream, {MAIN_SETTINGS: new, "made_up.py": "x = 2\n"})
    if cut_off_at == "reset":
        # Settings the new code does not load are what makes a clone go back.
        clones.check = Ran(1, "ValueError: made-up.\n")

    def killed(line: Sequence[str], folder: Path | None, seconds: float) -> Ran:
        ran = clones.run(line, folder, seconds)
        if list(line[:2]) == ["git", cut_off_at]:
            raise KeyboardInterrupt
        return ran

    mac = Mac(clones.home, clones.clone, 501, killed, lambda _: None, *_io())
    with pytest.raises(KeyboardInterrupt):
        update(mac, idle)
    assert "your-own-model" not in clones.settings()
    clones.check = Ran(0, "")
    assert update(clones.mac(), idle) == 0
    assert clones.settings() == new.replace('"made-up-model"', '"your-own-model"')


def test_lines_you_take_out_yourself_do_not_come_back(clones: Clones) -> None:
    yours = SETTINGS.replace('"made-up-model"', '"your-own-model"')
    (clones.clone / MAIN_SETTINGS).write_text(yours)
    commit(clones.upstream, {"made_up.py": "x = 2\n"})
    assert update(clones.mac(), idle) == 0
    (clones.clone / MAIN_SETTINGS).write_text(SETTINGS)
    commit(clones.upstream, {"made_up.py": "x = 3\n"})
    assert update(clones.mac(), idle) == 0
    assert clones.settings() == SETTINGS
