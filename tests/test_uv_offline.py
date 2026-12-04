"""The clone of a uv cache, and the offline sync's command."""

import asyncio
from pathlib import Path

from lamplighter.adapters.uv_offline import cache_lock, clone, sync_command
from lamplighter.ports import Failure


def test_a_clone_copies_the_whole_cache(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    (cache / "wheels").mkdir(parents=True)
    (cache / "wheels" / "shop.whl").write_bytes(b"made up")
    into = tmp_path / "scratch" / "uv-cache"
    into.parent.mkdir()
    assert asyncio.run(clone(str(cache), str(into), "TestRunner")) is None
    assert (into / "wheels" / "shop.whl").read_bytes() == b"made up"


def test_a_clone_that_fails_says_so_and_names_its_source(tmp_path: Path) -> None:
    into = tmp_path / "uv-cache"
    failed = asyncio.run(clone(str(tmp_path / "missing"), str(into), "TestRunner"))
    assert isinstance(failed, Failure)
    assert (failed.kind, failed.effect, failed.source) == (
        "unavailable",
        "none",
        "TestRunner",
    )
    assert failed.message.startswith("The copy of the uv cache failed: ")
    assert "missing" in failed.message


def test_the_sync_alone_has_a_cache_and_stays_offline() -> None:
    env = {"UV_OFFLINE": "1", "UV_NO_CACHE": "1", "HOME": "/made/up/home"}
    command = sync_command("/made/up/uv", "/made/up/tree", "/made/up/clone", env)
    assert command.argv == ("/made/up/uv", "sync", "--frozen", "--offline")
    assert command.cwd == "/made/up/tree"
    assert dict(command.env) == {
        "UV_OFFLINE": "1",
        "HOME": "/made/up/home",
        "UV_CACHE_DIR": "/made/up/clone",
    }


def test_the_cache_lock_is_a_file_beside_the_cache() -> None:
    assert cache_lock("/made/up/cache/shop") == "/made/up/cache/shop.lock"
