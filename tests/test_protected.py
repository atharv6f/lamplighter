"""The protected paths: how they are found, and the tool folders kept out of them."""

from pathlib import Path

import pytest

from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import load_config, read_place
from lamplighter.app.config_record import config_from_record, config_record
from lamplighter.app.protected import ENV_NOTICE, checked_checkout, env_notice
from tests.settings_text import GOOD


def write(folder: Path, text: str) -> Path:
    path = folder / "settings.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def with_folders(work: str, scratch: str = "~/made-up-scratch") -> str:
    return GOOD.replace('work_dir = "~/made-up-work"', f'work_dir = "{work}"').replace(
        'scratch_dir = "~/made-up-scratch"', f'scratch_dir = "{scratch}"'
    )


def test_the_protected_paths_are_the_seven_folders_of_the_settings_and_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    config = load_config(write(tmp_path / "link", GOOD))
    assert config.protected == (
        str(tmp_path / "real"),
        str(REPO_ROOT.resolve()),
        str(tmp_path / "home" / ".lamplighter"),
        str(tmp_path / "home" / "Library" / "Application Support" / "Lamplighter"),
        str(tmp_path / "home" / "lamplighter-models" / "screen"),
        str(tmp_path / "home" / "made-up-own"),
        # As the checkout's bench settings name it.
        str(tmp_path / "home" / "lamplighter-bench"),
    )
    # A config read from a stored one keeps both, from where it runs.
    stored = config_from_record(
        config_record(config), read_place(tmp_path / "link" / "settings.toml")
    )
    assert stored.protected == config.protected


def test_the_checkout_is_this_projects_own() -> None:
    assert checked_checkout(REPO_ROOT) == REPO_ROOT.resolve()


@pytest.mark.parametrize(
    "pyproject",
    [None, '[project]\nname = "someone-else"\n', "[project]\n", "project = 1\n", "[["],
)
def test_a_checkout_that_is_not_this_project_is_refused(
    tmp_path: Path, pyproject: str | None
) -> None:
    # As when the package was installed as a copy into a virtual environment.
    if pyproject is not None:
        (tmp_path / "pyproject.toml").write_text(pyproject)
    with pytest.raises(ValueError, match="holds no pyproject.toml of lamplighter"):
        checked_checkout(tmp_path)


def test_a_env_file_in_the_checkout_is_named_and_never_opened(tmp_path: Path) -> None:
    assert env_notice(tmp_path) is None
    secret = tmp_path / ".env"
    secret.write_text("MADE_UP=1\n")
    secret.chmod(0)
    try:
        assert env_notice(tmp_path) == ENV_NOTICE
    finally:
        secret.chmod(0o600)
    secret.unlink()
    # A link that leads nowhere is found by its name too.
    secret.symlink_to(tmp_path / "missing")
    assert env_notice(tmp_path) == ENV_NOTICE
    assert ENV_NOTICE == (
        "A .env file is in the checkout. Once the key is in the Keychain, delete it."
    )


@pytest.mark.parametrize(
    ("work", "scratch", "refused"),
    [
        ("{settings}/work", "~/s", "tools.work_dir is the settings file's folder"),
        ("{settings}", "~/s", "tools.work_dir is the settings file's folder"),
        ("{root}", "~/s", "the settings file's folder is inside tools.work_dir"),
        ("~/w", "{checkout}/scratch", "tools.scratch_dir is the checkout"),
        ("~/w", "{above}", "the checkout is inside tools.scratch_dir"),
        ("~/lamplighter-bench/w", "~/s", "tools.work_dir is the bench's folder"),
    ],
)
def test_no_tool_folder_may_be_hold_or_lie_in_a_protected_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    work: str,
    scratch: str,
    refused: str,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    settings = tmp_path / "outer" / "settings"
    names = {
        "settings": str(settings),
        "root": str(tmp_path / "outer"),
        "checkout": str(REPO_ROOT),
        "above": str(REPO_ROOT.parent),
    }
    text = with_folders(work.format(**names), scratch.format(**names))
    with pytest.raises(ValueError, match=f"^{refused}"):
        load_config(write(settings, text))


def test_the_check_compares_names_without_case_as_the_mac_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # On a disk that tells case apart the two are other folders, and the
    # check still refuses: on the Mac's they are one.
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    settings = tmp_path / "Settings"
    text = with_folders(f"{tmp_path}/SETTINGS/work")
    with pytest.raises(ValueError, match="^tools.work_dir is the settings file's"):
        load_config(write(settings, text))
