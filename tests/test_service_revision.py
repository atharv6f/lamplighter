"""The file that names the code revision the service runs."""

from pathlib import Path

from lamplighter.app.service_revision import (
    SERVICE_REVISION_FILE,
    service_revision,
    write_service_revision,
)
from lamplighter.ports import Failure

REVISION = "a" * 40


def test_the_revision_saved_is_the_one_read(tmp_path: Path) -> None:
    assert service_revision(tmp_path) is None
    assert write_service_revision(tmp_path, REVISION) is None
    assert service_revision(tmp_path) == REVISION
    # A later start's revision takes its place whole.
    assert write_service_revision(tmp_path, "b" * 40 + "+") is None
    assert service_revision(tmp_path) == "b" * 40 + "+"


def test_a_file_that_holds_no_revision_is_a_failure(tmp_path: Path) -> None:
    path = tmp_path / SERVICE_REVISION_FILE
    for text in (b"", "é".encode()):
        path.write_bytes(text)
        found = service_revision(tmp_path)
        assert isinstance(found, Failure)
        assert found.message == f"{path} does not hold a code revision."


def test_a_file_that_cannot_be_read_is_a_failure(tmp_path: Path) -> None:
    path = tmp_path / SERVICE_REVISION_FILE
    path.mkdir()
    found = service_revision(tmp_path)
    assert isinstance(found, Failure)
    assert found.message.startswith(f"{path} could not be read: ")


def test_a_folder_that_cannot_hold_it_is_a_failure(tmp_path: Path) -> None:
    found = write_service_revision(tmp_path / "missing", REVISION)
    assert isinstance(found, Failure)
    assert found.message.startswith(f"{tmp_path / 'missing' / SERVICE_REVISION_FILE}")
