"""Deleting all Lamplighter keeps on a Mac, in a made-up home folder."""

import dataclasses
import io
import json
import os
from pathlib import Path

import pytest

from lamplighter.adapters import KeychainSecrets
from lamplighter.app import main as command_line
from lamplighter.app.code_place import CODE, Build
from lamplighter.app.erase import FOLDERS, IN_A_CLONE, NOT_ASKED, Erasing, erase
from lamplighter.app.single_instance import lock_store
from lamplighter.ports import Failure

REPO_ROOT = Path(__file__).resolve().parents[1]
OURS = tuple(str(folder / "deep" / "thing") for folder in FOLDERS)
YOURS = (
    "lamplighter-work/report.txt",
    "lamplighter-code/repo/main.py",
    "Library/Caches/Another/thing",
    ".config/another/thing",
    "Documents/letter.txt",
)


class MadeUpKeychain(KeychainSecrets):
    """A Keychain that only notes that it was emptied."""

    def __init__(self, answer: Failure | None = None) -> None:
        super().__init__()
        self.emptied = 0
        self._answer = answer

    def remove_all(self) -> None | Failure:
        self.emptied += 1
        return self._answer


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    for name in (*OURS, *YOURS):
        (home / name).parent.mkdir(parents=True)
        (home / name).write_text("made up")
    monkeypatch.setenv("HOME", str(home))
    return home


def erased(
    home: Path,
    keychain: KeychainSecrets,
    settings: Path = REPO_ROOT / "lamplighter.toml",
) -> tuple[int, dict[str, object]]:
    out = io.StringIO()
    ended = erase(Erasing(home, keychain, settings), out, io.StringIO())
    return ended, json.loads(out.getvalue())


def files_in(home: Path) -> set[str]:
    return {str(p.relative_to(home)) for p in home.rglob("*") if p.is_file()}


def test_all_that_is_ours_goes_and_all_that_is_yours_stays(home: Path) -> None:
    keychain = MadeUpKeychain()
    assert erased(home, keychain) == (0, {"ok": True})
    assert keychain.emptied == 1
    assert files_in(home) == set(YOURS)
    assert not any((home / folder).exists() for folder in FOLDERS)
    # Made again after it was cut off, it ends well too.
    assert erased(home, keychain)[0] == 0


def test_a_running_service_keeps_everything(home: Path) -> None:
    held = lock_store(home / ".lamplighter")
    assert held is not None
    keychain = MadeUpKeychain()
    ended, said = erased(home, keychain)
    assert (ended, said["reason"]) == (1, "still_runs")
    assert keychain.emptied == 0
    assert files_in(home) >= {*OURS, *YOURS}


def test_a_locked_keychain_keeps_everything(home: Path) -> None:
    locked = Failure("needs_user", "none", "It is locked.", "SecretStore/keychain")
    ended, said = erased(home, MadeUpKeychain(locked))
    assert (ended, said["reason"], said["message"]) == (1, "keychain", "It is locked.")
    assert files_in(home) >= {*OURS, *YOURS}


def test_a_folder_that_will_not_go_is_named(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuses(folder: Path) -> None:
        raise OSError(1, "Not permitted", str(folder))

    monkeypatch.setattr("lamplighter.app.erase.shutil.rmtree", refuses)
    ended, said = erased(home, MadeUpKeychain())
    assert (ended, said["reason"]) == (1, "not_deleted")
    assert said["message"] == (
        "~/Library/Caches/Lamplighter could not be deleted: Not permitted."
    )


def test_a_link_goes_and_what_it_points_to_stays(home: Path, tmp_path: Path) -> None:
    shared = tmp_path / "shared-models"
    (home / "lamplighter-models").rename(shared)
    (home / "lamplighter-models").symlink_to(shared)
    assert erased(home, MadeUpKeychain())[0] == 0
    assert not (home / "lamplighter-models").is_symlink()
    assert (shared / "deep" / "thing").is_file()


@pytest.fixture
def moved(home: Path) -> Path:
    """A store that the settings put somewhere else."""
    store = home / "Elsewhere"
    store.mkdir()
    ours = (REPO_ROOT / "lamplighter.toml").read_text()
    settings = home / ".config" / "lamplighter" / "settings.toml"
    settings.write_text(ours.replace('dir = "~/.lamplighter"', f'dir = "{store}"'))
    return store


def test_a_service_on_a_store_you_moved_keeps_everything(
    home: Path, moved: Path
) -> None:
    held = lock_store(moved)
    assert held is not None
    settings = home / ".config" / "lamplighter" / "settings.toml"
    ended, said = erased(home, MadeUpKeychain(), settings)
    os.close(held)
    assert (ended, said["reason"]) == (1, "still_runs")
    assert files_in(home) >= set(OURS)


def test_a_store_you_moved_is_named_and_stays(home: Path, moved: Path) -> None:
    settings = home / ".config" / "lamplighter" / "settings.toml"
    ended, said = erased(home, MadeUpKeychain(), settings)
    assert (ended, said["reason"]) == (1, "moved_folders")
    assert said["message"] == (
        "The rest is deleted. What you moved stays, since it may hold things of"
        f" yours: {moved}. Delete it in Finder, then uninstall again to remove"
        " the app."
    )
    assert files_in(home) == {*YOURS, "Elsewhere/lock"}


def test_settings_that_do_not_load_stop_nothing(home: Path, tmp_path: Path) -> None:
    settings = tmp_path / "settings.toml"
    settings.write_text("[")
    assert erased(home, MadeUpKeychain(), settings)[0] == 0
    assert files_in(home) == set(YOURS)


def test_a_clone_never_erases_what_it_shares_with_an_app(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert command_line.main(["erase", "--delete-everything"]) == 1
    assert capsys.readouterr().err == f"{IN_A_CLONE}\n"
    assert files_in(home) >= {*OURS, *YOURS}


def test_the_command_has_to_be_told_twice(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    place = dataclasses.replace(CODE, build=Build("1.5", 12, "a" * 40))
    monkeypatch.setattr(command_line, "CODE", place)
    monkeypatch.setattr(command_line, "KeychainSecrets", MadeUpKeychain)
    assert command_line.main(["erase"]) == 1
    assert capsys.readouterr().err == f"{NOT_ASKED}\n"
    assert files_in(home) >= {*OURS, *YOURS}
    settings = ["--config", str(REPO_ROOT / "lamplighter.toml")]
    assert command_line.main([*settings, "erase", "--delete-everything"]) == 0
    assert files_in(home) == set(YOURS)
