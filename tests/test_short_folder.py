"""The short folder the tests make for a store or a server with a socket."""

import os
import tempfile
from pathlib import Path

import pytest

from tests import short_folder as short_folder_module
from tests.short_folder import short_folder


def test_the_folder_is_made_in_tmp_first_by_its_real_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # /tmp itself may be closed, as in the tests wall, so the made-up one
    # stands in for it: what counts is that /tmp is asked for first.
    asked: list[str | None] = []
    made = tempfile.mkdtemp
    stand_in = tmp_path / "tmp-link"
    stand_in.symlink_to(tmp_path)

    def noted(prefix: str, dir: str | None = None) -> str:
        asked.append(dir)
        return made(prefix=prefix, dir=str(stand_in) if dir == "/tmp" else dir)

    monkeypatch.setattr(short_folder_module.tempfile, "mkdtemp", noted)
    folder = short_folder()
    assert asked == ["/tmp"]
    assert folder.parent == Path(os.path.realpath(tmp_path))
    assert folder.is_dir()


def test_where_tmp_is_closed_the_folder_is_made_in_the_temp_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # As in the tests wall, which closes /tmp and gives a short temp folder.
    made = tempfile.mkdtemp

    def closed_tmp(prefix: str, dir: str | None = None) -> str:
        if dir == "/tmp":
            raise PermissionError(1, "Operation not permitted")
        return made(prefix=prefix, dir=dir)

    monkeypatch.setattr(short_folder_module.tempfile, "mkdtemp", closed_tmp)
    monkeypatch.setattr(short_folder_module.tempfile, "tempdir", str(tmp_path))
    folder = short_folder()
    assert folder.parent == Path(os.path.realpath(tmp_path))
    assert folder.is_dir()
