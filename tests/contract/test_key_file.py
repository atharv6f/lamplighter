"""The promises of KeyFile, against the file and the one in memory."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.adapters import JsonKeyFile
from lamplighter.adapters.in_memory import InMemoryKeyFile
from lamplighter.adapters.json_key_file import KEY_FILE
from lamplighter.ports import EnrolledKey, Failure, KeyFile
from tests.made_up_keys import KEY, OTHER_KEY, key_id

# Made-up keys in the anchor's form, each under its own id.
FIRST = EnrolledKey(
    id=key_id(KEY),
    public_key=KEY,
    anchor="admin_file",
    enrolled_at="2026-12-18T10:00:00.000Z",
)
SECOND = EnrolledKey(
    id=key_id(OTHER_KEY),
    public_key=OTHER_KEY,
    anchor="store",
    enrolled_at="2026-12-18T11:00:00.000Z",
    last_used_at="2026-12-18T12:00:00.000Z",
    uses=3,
)


@pytest.fixture(params=["json", "in_memory"])
def key_file(request: pytest.FixtureRequest, tmp_path: Path) -> KeyFile:
    return JsonKeyFile(tmp_path) if request.param == "json" else InMemoryKeyFile()


def test_before_any_write_there_is_no_key(key_file: KeyFile) -> None:
    assert asyncio.run(key_file.read()) == ()


def test_a_read_gives_what_the_last_write_gave_in_order(key_file: KeyFile) -> None:
    async def written() -> object:
        assert await key_file.write((SECOND, FIRST)) is None
        return await key_file.read()

    assert asyncio.run(written()) == (SECOND, FIRST)


def test_a_write_replaces_every_key(key_file: KeyFile) -> None:
    async def written() -> object:
        await key_file.write((FIRST, SECOND))
        await key_file.write((SECOND,))
        return await key_file.read()

    assert asyncio.run(written()) == (SECOND,)


def test_no_keys_can_be_written(key_file: KeyFile) -> None:
    async def written() -> object:
        await key_file.write((FIRST,))
        await key_file.write(())
        return await key_file.read()

    assert asyncio.run(written()) == ()


SHAPES = {
    "not JSON": b"{",
    "no version": b'{"keys": []}',
    "a key with no anchor": (
        b'{"v": 1, "keys": [{"id": "a", "public_key": "k", "enrolled_at": "t",'
        b' "last_used_at": null, "uses": 0}]}'
    ),
    "a key under another key's id": (
        b'{"v": 1, "keys": [{"id": "a", "public_key": "k", "anchor": "store",'
        b' "enrolled_at": "t", "last_used_at": null, "uses": 0}]}'
    ),
    "a count that is not a count": (
        b'{"v": 1, "keys": [{"id": "a", "public_key": "k", "anchor": "store",'
        b' "enrolled_at": "t", "last_used_at": null, "uses": true}]}'
    ),
}


@pytest.mark.parametrize("data", SHAPES.values(), ids=SHAPES.keys())
def test_a_file_this_code_did_not_write_is_a_failure(
    tmp_path: Path, data: bytes
) -> None:
    (tmp_path / KEY_FILE).write_bytes(data)
    found = asyncio.run(JsonKeyFile(tmp_path).read())
    assert isinstance(found, Failure)
    assert found.kind == "unavailable"


def test_a_copy_a_kill_left_beside_the_file_is_not_read(tmp_path: Path) -> None:
    keys = JsonKeyFile(tmp_path)
    asyncio.run(keys.write((FIRST,)))
    (tmp_path / f"{KEY_FILE}.new").write_bytes(b"half a file")
    assert asyncio.run(keys.read()) == (FIRST,)
    asyncio.run(keys.write((SECOND,)))
    assert asyncio.run(keys.read()) == (SECOND,)


def test_the_file_is_yours_alone(tmp_path: Path) -> None:
    asyncio.run(JsonKeyFile(tmp_path).write((FIRST,)))
    assert (tmp_path / KEY_FILE).stat().st_mode & 0o777 == 0o600
