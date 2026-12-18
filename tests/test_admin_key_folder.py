"""The anchor on the Mac takes a key only from where nobody but root can write.

Each test builds the anchor's folders in its own folder, owned by the
test's user, who stands in for root. Then it opens one way in for a
program running as you, and checks the anchor takes no key through it.
"""

import asyncio
import base64
import hashlib
import os
from pathlib import Path

from lamplighter.adapters import ADMIN_KEY_FOLDER, AdminKeyFolder
from lamplighter.ports import AnchoredKeys

KEY = base64.b64encode(b"\x04" + bytes(range(64))).decode("ascii")
KEY_ID = hashlib.sha256(base64.b64decode(KEY)).hexdigest()
YOU = frozenset({os.getuid()})


def _anchor(tmp_path: Path) -> tuple[AdminKeyFolder, Path]:
    # top/etc/lamplighter/keys/<id>, each folder 0755 and the file 0644.
    tmp_path.chmod(0o755)
    folder = tmp_path / "etc" / "lamplighter" / "keys"
    folder.mkdir(parents=True)
    for each in (folder, folder.parent, folder.parent.parent):
        each.chmod(0o755)
    key_file = folder / KEY_ID
    key_file.write_text(KEY + "\n")
    key_file.chmod(0o644)
    return AdminKeyFolder(folder, tmp_path, YOU), folder


def _read(anchor: AdminKeyFolder) -> AnchoredKeys:
    return asyncio.run(anchor.read())


def test_a_key_where_only_its_owner_can_write_is_taken(tmp_path: Path) -> None:
    anchor, _ = _anchor(tmp_path)
    assert _read(anchor) == AnchoredKeys((KEY,))


def test_a_folder_its_group_can_write_takes_no_key(tmp_path: Path) -> None:
    anchor, folder = _anchor(tmp_path)
    folder.chmod(0o775)
    found = _read(anchor)
    assert found.keys == ()
    assert found.problems == (f"{folder} can be written by others than root.",)
    # What such a folder holds is not known, so the read is not checked.
    assert not found.checked


def test_a_folder_above_that_others_can_write_takes_no_key(tmp_path: Path) -> None:
    anchor, folder = _anchor(tmp_path)
    folder.parent.parent.chmod(0o757)
    found = _read(anchor)
    assert (found.keys, found.checked) == ((), False)


def test_the_top_folder_is_checked_too(tmp_path: Path) -> None:
    anchor, _ = _anchor(tmp_path)
    tmp_path.chmod(0o777)
    assert _read(anchor).keys == ()


def test_a_folder_that_is_a_link_takes_no_key(tmp_path: Path) -> None:
    anchor, folder = _anchor(tmp_path)
    # A program could point the anchor's folder at a folder it owns.
    moved = tmp_path / "elsewhere"
    folder.rename(moved)
    folder.symlink_to(moved)
    found = _read(anchor)
    assert found.keys == ()
    assert found.problems == (f"{folder} is a symbolic link.",)
    assert not found.checked


def test_a_key_file_its_group_can_write_is_left_out(tmp_path: Path) -> None:
    anchor, folder = _anchor(tmp_path)
    (folder / KEY_ID).chmod(0o664)
    found = _read(anchor)
    assert found.keys == ()
    assert found.problems == (f"{folder / KEY_ID} can be written by others than root.",)
    # The folder is trusted, so the file is known to be no key of yours.
    assert found.checked


def test_a_key_file_that_is_a_link_is_left_out(tmp_path: Path) -> None:
    anchor, folder = _anchor(tmp_path)
    elsewhere = tmp_path / "key.txt"
    (folder / KEY_ID).rename(elsewhere)
    (folder / KEY_ID).symlink_to(elsewhere)
    found = _read(anchor)
    assert found.keys == ()
    assert len(found.problems) == 1
    # It cannot be opened, so what it is is not known.
    assert not found.checked


def test_a_folder_in_place_of_a_key_file_is_left_out(tmp_path: Path) -> None:
    anchor, folder = _anchor(tmp_path)
    (folder / KEY_ID).unlink()
    (folder / KEY_ID).mkdir(mode=0o755)
    found = _read(anchor)
    assert found.keys == ()
    assert found.problems == (
        f"{folder / KEY_ID} is not the kind of file it should be.",
    )


def test_a_folder_owned_by_someone_else_takes_no_key(tmp_path: Path) -> None:
    _, folder = _anchor(tmp_path)
    # The test's user stands in for you here, not for root.
    anchor = AdminKeyFolder(folder, tmp_path, frozenset({os.getuid() + 1}))
    found = _read(anchor)
    assert found.keys == ()
    assert found.problems == (f"{tmp_path} does not belong to root.",)
    assert not found.checked


def test_a_missing_folder_above_holds_no_key(tmp_path: Path) -> None:
    tmp_path.chmod(0o755)
    anchor = AdminKeyFolder(tmp_path / "etc" / "keys", tmp_path, YOU)
    assert _read(anchor) == AnchoredKeys(())


def test_the_service_reads_the_folder_the_mac_app_writes_to() -> None:
    # `/etc` is a link on the Mac, and a link is never taken, so the real
    # folder behind it is named. The app's commands name the same folder.
    assert Path("/private/etc/lamplighter/keys") == ADMIN_KEY_FOLDER
