"""Tests that the code knows whether it runs from a clone or from the app."""

import importlib.metadata
import json
from pathlib import Path

import pytest

from lamplighter.app.code_place import Build, code_place
from lamplighter.app.code_revision import REPO_ROOT, code_revision

NOTE = {"version": "1.5", "number": 12, "commit": "a" * 40}


def app_with(tmp_path: Path, note: str) -> Path:
    """Lay out the folders of an app, and give where its `code_place.py` is."""
    service = tmp_path / "Lamplighter.app" / "Contents" / "Resources" / "service"
    package = service / "python" / "lib" / "python3.13" / "site-packages"
    code = package / "lamplighter" / "app" / "code_place.py"
    code.parent.mkdir(parents=True)
    code.write_text("")
    (service / "build.json").write_text(note)
    return code


def test_this_code_runs_from_its_clone() -> None:
    place = code_place(Path(__file__).parent.parent / "src/lamplighter/app/x.py")
    assert (place.root, place.files, place.build) == (REPO_ROOT, REPO_ROOT, None)
    assert place.settings_to_read() == Path("lamplighter.toml")
    assert place.protected_root() == REPO_ROOT.resolve()
    assert place.revision() == code_revision(REPO_ROOT)
    assert place.version == importlib.metadata.version("lamplighter")


def test_an_installed_app_is_whole_and_says_its_version(tmp_path: Path) -> None:
    place = code_place(app_with(tmp_path, json.dumps(NOTE)))
    assert place.build == Build("1.5", 12, "a" * 40)
    assert place.root.name == "Lamplighter.app"
    assert place.protected_root() == place.root
    assert place.revision() == "a" * 40
    assert place.version == "1.5"
    assert place.our_settings == place.files / "lamplighter.toml"
    assert place.settings_to_read() == Path.home() / ".config/lamplighter/settings.toml"


@pytest.mark.parametrize(
    "note", ["", "[]", "{}", json.dumps({**NOTE, "number": "12"}), '{"version": 1}']
)
def test_an_app_whose_note_does_not_read_runs_nothing(
    tmp_path: Path, note: str
) -> None:
    with pytest.raises(ValueError, match="build.json"):
        code_place(app_with(tmp_path, note))


def test_only_the_code_s_place_asks_which_packages_are_installed() -> None:
    # In the app our own package has no record of being installed, so a look for
    # its version anywhere else would end the service as it starts.
    code = REPO_ROOT / "src" / "lamplighter"
    asking = [
        path.name
        for path in code.rglob("*.py")
        if "importlib.metadata" in path.read_text(encoding="utf-8")
    ]
    assert asking == ["code_place.py"]
