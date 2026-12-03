"""A chat offers each server that passed its checks, and names the rest."""

from pathlib import Path

from lamplighter.app.connector_approval import held_back_line, read_connector
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.connector_servers import ready_servers
from tests.test_connector_approval import copy_text, place
from tests.test_connector_file import HTTP_FILE, limits


def test_a_reviewed_server_is_ready(tmp_path: Path) -> None:
    own, store = place(tmp_path, HTTP_FILE, copy_text())
    found = ready_servers(own, store, limits(tmp_path))
    assert found.servers == (read_connector(own, store, "notes", limits(tmp_path)),)
    assert found.left_out == ()


def test_each_server_left_out_is_named_with_why(tmp_path: Path) -> None:
    own, store = place(tmp_path, HTTP_FILE, None)
    folder = mapping_path(own, "notes").parent
    (folder / "broken.toml").write_text("v = 2\n")
    (folder / "Not-A-Name.toml").write_text(HTTP_FILE)
    # A path that cannot be read as a file, as root reads any file.
    (folder / "gone.toml").mkdir()
    found = ready_servers(own, store, limits(tmp_path))
    assert found.servers == ()
    assert found.left_out == (
        "Not-A-Name: not a server's name, so never read",
        "connectors/broken.toml: v: must be 1.",
        "gone: its file or its copy could not be read: Is a directory",
        held_back_line("notes"),
    )


def test_no_folder_gives_no_servers(tmp_path: Path) -> None:
    found = ready_servers(str(tmp_path / "own"), str(tmp_path), limits(tmp_path))
    assert (found.servers, found.left_out) == ((), ())
