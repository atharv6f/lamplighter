"""The harness's checks before a screen server starts: its port, base and adapter."""

import json
from pathlib import Path

import pytest

from lamplighter.app.server_check import check_server
from lamplighter.app.weights_hash import weights_hash


def hashed_folder(parent: Path, files: dict[str, str]) -> str:
    """Write a made-up folder, and move it under its own hash as its name."""
    making = parent / "making"
    for name, text in files.items():
        (making / name).parent.mkdir(parents=True, exist_ok=True)
        (making / name).write_text(text)
    found = weights_hash(making)
    assert isinstance(found, str)
    making.rename(parent / found)
    return found


def made_up_home(tmp_path: Path) -> tuple[Path, str, str]:
    home = tmp_path / "screen"
    (home / "bases").mkdir(parents=True)
    base = hashed_folder(home / "bases", {"config.json": "{}", "model.bin": "made"})
    (home / "adapters").mkdir()
    making = home / "adapters" / "making"
    adapter = hashed_folder(making, {"adapters.safetensors": "made-up"})
    (making / adapter).rename(making / "adapter")
    (making / "manifest.json").write_text(json.dumps({"base": base}))
    making.rename(home / "adapters" / adapter)
    return home, base, adapter


def test_a_base_and_its_own_adapter_may_start(tmp_path: Path) -> None:
    home, base, adapter = made_up_home(tmp_path)
    assert check_server(home, "9941", base, adapter, "4") is None
    assert check_server(home, "9945", base, "none", "1") is None


@pytest.mark.parametrize(
    ("port", "concurrency", "message"),
    [
        ("1023", "4", "not a whole number from 1024 to 65535"),
        ("65536", "4", "not a whole number from 1024 to 65535"),
        ("99a1", "4", "not a whole number from 1024 to 65535"),
        ("٩٩٤١", "4", "not a whole number from 1024 to 65535"),
        ("9941", "0", "not from 1 to 8"),
        ("9941", "9", "not from 1 to 8"),
    ],
)
def test_a_port_or_concurrency_out_of_range_is_refused(
    tmp_path: Path, port: str, concurrency: str, message: str
) -> None:
    home, base, adapter = made_up_home(tmp_path)
    failure = check_server(home, port, base, adapter, concurrency)
    assert failure is not None
    assert message in failure.message


def test_a_base_whose_files_changed_is_refused(tmp_path: Path) -> None:
    home, base, adapter = made_up_home(tmp_path)
    (home / "bases" / base / "model.bin").write_text("changed")
    failure = check_server(home, "9941", base, adapter, "4")
    assert failure is not None
    assert "hashes to" in failure.message


def test_an_adapter_whose_files_changed_is_refused(tmp_path: Path) -> None:
    home, base, adapter = made_up_home(tmp_path)
    (home / "adapters" / adapter / "adapter" / "adapters.safetensors").write_text("x")
    failure = check_server(home, "9941", base, adapter, "4")
    assert failure is not None
    assert "hashes to" in failure.message


def test_an_adapter_trained_on_another_base_is_refused(tmp_path: Path) -> None:
    home, base, adapter = made_up_home(tmp_path)
    other = hashed_folder(home / "bases", {"config.json": "{}", "model.bin": "other"})
    failure = check_server(home, "9941", other, adapter, "4")
    assert failure is not None
    assert f"was not trained on the base {other}" in failure.message
    assert check_server(home, "9941", base, adapter, "4") is None


@pytest.mark.parametrize("manifest", [None, "not json", "[]", '{"base": 7}'])
def test_an_adapter_with_no_readable_manifest_is_refused(
    tmp_path: Path, manifest: str | None
) -> None:
    home, base, adapter = made_up_home(tmp_path)
    path = home / "adapters" / adapter / "manifest.json"
    if manifest is None:
        path.unlink()
    else:
        path.write_text(manifest)
    failure = check_server(home, "9941", base, adapter, "4")
    assert failure is not None
    assert "was not trained on the base" in failure.message


@pytest.mark.parametrize("name", ["BASE", "1" * 63, "../" + "1" * 61])
def test_a_name_that_is_not_a_hash_is_refused(tmp_path: Path, name: str) -> None:
    home, base, adapter = made_up_home(tmp_path)
    for weights, trained in ((name, adapter), (base, name)):
        failure = check_server(home, "9941", weights, trained, "4")
        assert failure is not None
        assert "is not a SHA-256" in failure.message


def test_a_missing_base_is_refused(tmp_path: Path) -> None:
    home, _, _ = made_up_home(tmp_path)
    failure = check_server(home, "9941", "4" * 64, "none", "4")
    assert failure is not None
    assert "There is no file or folder" in failure.message


def test_a_stale_adapter_is_refused(tmp_path: Path) -> None:
    home, base, adapter = made_up_home(tmp_path)
    why = "The session kitchen is no longer in your store."
    stale = {"base": base, "stale": True, "stale_why": why}
    (home / "adapters" / adapter / "manifest.json").write_text(json.dumps(stale))
    failure = check_server(home, "9941", base, adapter, "4")
    assert failure is not None
    assert failure.message == f"The adapter {adapter} is stale: {why}"
