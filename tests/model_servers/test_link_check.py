"""Tests of what LM Studio's command says of where its models run."""

import json
import time
from pathlib import Path

import pytest

from lamplighter.adapters.model_servers import linked_models


def lms(home: Path, script: str) -> Path:
    """Put a made-up `lms` in `home`, and give `home`."""
    command = home / ".lmstudio" / "bin" / "lms"
    command.parent.mkdir(parents=True)
    command.write_text(f"#!/bin/sh\n{script}\n", "utf-8")
    command.chmod(0o755)
    return home


def printing(home: Path, listed: object) -> Path:
    """Put a made-up `lms` in `home` that prints `listed`."""
    (home / "listed.json").write_text(json.dumps(listed), "utf-8")
    asked = 'test "$1 $2" = "ls --json" || exit 2'
    return lms(home, f"{asked}\ncat '{home}/listed.json'")


def test_each_model_is_here_or_linked(tmp_path: Path) -> None:
    listed = [
        {"modelKey": "here", "deviceIdentifier": None},
        {"modelKey": "there", "deviceIdentifier": "made-up-mac"},
        {"modelKey": "old"},
        "odd",
    ]
    found = linked_models(printing(tmp_path, listed), 5.0)
    assert found == {"here": False, "there": True}


@pytest.mark.parametrize("devices", [(None, "other"), ("other", None)])
def test_a_model_on_both_counts_as_linked(
    tmp_path: Path, devices: tuple[str | None, str | None]
) -> None:
    listed = [{"modelKey": "both", "deviceIdentifier": each} for each in devices]
    assert linked_models(printing(tmp_path, listed), 5.0) == {"both": True}


@pytest.mark.parametrize("script", ["echo '[]'; exit 1", "echo no", "echo '{}'"])
def test_an_answer_it_cannot_use_is_none(tmp_path: Path, script: str) -> None:
    assert linked_models(lms(tmp_path, script), 5.0) is None


def test_no_command_is_none(tmp_path: Path) -> None:
    assert linked_models(tmp_path, 5.0) is None


def test_a_command_that_hangs_is_given_up(tmp_path: Path) -> None:
    home = lms(tmp_path, "exec sleep 5")
    start = time.monotonic()
    assert linked_models(home, 0.2) is None
    assert time.monotonic() - start < 4
