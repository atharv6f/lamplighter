"""The promises of Anchor, against both anchors.

The anchor on the Mac is a folder only root can write. A test cannot make
root's folders, so it reads a folder of its own, checked from the test's
own folder, with the test's user taken as the owner.
"""

import asyncio
import base64
import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters import AdminKeyFolder, StoreKeyFolder
from lamplighter.adapters.store_key_folder import STORE_KEY_FOLDER
from lamplighter.ports import Anchor, AnchoredKeys

# Made-up keys in the anchor's form: the form byte, then 64 made-up bytes.
KEY = base64.b64encode(b"\x04" + bytes(range(64))).decode("ascii")
OTHER_KEY = base64.b64encode(b"\x04" + bytes(range(1, 65))).decode("ascii")


def key_id(key: str) -> str:
    return hashlib.sha256(base64.b64decode(key)).hexdigest()


@dataclass(frozen=True)
class AnchorUnderTest:
    """An anchor, and a way to put a file in its folder as an administrator would."""

    anchor: Anchor
    put: Callable[[str, bytes], None]


def _putter(folder: Path) -> Callable[[str, bytes], None]:
    def put(name: str, data: bytes) -> None:
        folder.mkdir(mode=0o755, parents=True, exist_ok=True)
        path = folder / name
        path.write_bytes(data)
        path.chmod(0o644)

    return put


@pytest.fixture(params=["admin_file", "store"])
def under_test(request: pytest.FixtureRequest, tmp_path: Path) -> AnchorUnderTest:
    tmp_path.chmod(0o755)
    if request.param == "admin_file":
        folder = tmp_path / "etc" / "keys"
        anchor = AdminKeyFolder(folder, tmp_path, frozenset({os.getuid()}))
        return AnchorUnderTest(anchor, _putter(folder))
    return AnchorUnderTest(
        StoreKeyFolder(tmp_path), _putter(tmp_path / STORE_KEY_FOLDER)
    )


def read(anchor: Anchor) -> AnchoredKeys:
    return asyncio.run(anchor.read())


def test_an_anchor_with_no_folder_holds_no_key_and_has_no_problem(
    under_test: AnchorUnderTest,
) -> None:
    assert read(under_test.anchor) == AnchoredKeys(())


def test_a_key_put_in_is_read_with_or_without_a_newline(
    under_test: AnchorUnderTest,
) -> None:
    under_test.put(key_id(KEY), KEY.encode() + b"\n")
    under_test.put(key_id(OTHER_KEY), OTHER_KEY.encode())
    found = read(under_test.anchor)
    assert found.problems == ()
    assert set(found.keys) == {KEY, OTHER_KEY}


def test_keys_come_in_the_order_of_their_ids(under_test: AnchorUnderTest) -> None:
    for key in (KEY, OTHER_KEY):
        under_test.put(key_id(key), key.encode())
    ordered = tuple(sorted((KEY, OTHER_KEY), key=key_id))
    assert read(under_test.anchor).keys == ordered


BAD_FILES = {
    "a key under another key's id": (key_id(OTHER_KEY), KEY.encode()),
    "a name that is no key's id": ("owner.pub", KEY.encode()),
    "a key's id in capitals": (key_id(KEY).upper(), KEY.encode()),
    "text that is no key": (key_id(KEY), b"not a key"),
    "a key with a space before it": (key_id(KEY), b" " + KEY.encode()),
    "a key in another form": (key_id(KEY[4:]), KEY[4:].encode()),
    "a file far larger than a key": (key_id(KEY), KEY.encode() + b"\n" * 2000),
}


@pytest.mark.parametrize("name, data", BAD_FILES.values(), ids=BAD_FILES.keys())
def test_a_file_that_is_not_a_key_s_is_left_out_and_named(
    under_test: AnchorUnderTest, name: str, data: bytes
) -> None:
    under_test.put(name, data)
    found = read(under_test.anchor)
    assert found.keys == ()
    assert len(found.problems) == 1


def test_a_bad_file_leaves_the_good_keys_beside_it(under_test: AnchorUnderTest) -> None:
    under_test.put(key_id(KEY), KEY.encode())
    under_test.put("notes.txt", b"made-up notes")
    assert read(under_test.anchor).keys == (KEY,)


def test_each_anchor_names_itself(under_test: AnchorUnderTest) -> None:
    expected = (
        "store" if isinstance(under_test.anchor, StoreKeyFolder) else "admin_file"
    )
    assert under_test.anchor.kind == expected


def test_a_key_s_file_the_store_s_anchor_cannot_read_leaves_the_read_unchecked(
    tmp_path: Path,
) -> None:
    # A file that may hold a key and cannot be read must never look like a
    # key taken out.
    _putter(tmp_path / STORE_KEY_FOLDER)(key_id(KEY), KEY.encode())
    (tmp_path / STORE_KEY_FOLDER / key_id(OTHER_KEY)).mkdir()
    found = read(StoreKeyFolder(tmp_path))
    assert (found.keys, found.checked, len(found.problems)) == ((KEY,), False, 1)


def test_a_store_s_anchor_that_cannot_be_listed_is_unchecked(tmp_path: Path) -> None:
    (tmp_path / STORE_KEY_FOLDER).write_text("not a folder")
    found = read(StoreKeyFolder(tmp_path))
    assert (found.keys, found.checked) == ((), False)
