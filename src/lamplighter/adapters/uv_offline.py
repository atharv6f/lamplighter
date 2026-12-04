"""A Python environment synced offline, behind a wall, from a clone of a uv cache.

A repository's uv cache is filled with the network, outside every wall,
from the base's lock. Each copy, and each run of the tests, takes a
clone of it and syncs from that clone offline behind its own wall, so
nothing the agent or a pull request writes runs with the network.
"""

import sys
from collections.abc import Mapping

from lamplighter.adapters.own_process import run_own
from lamplighter.ports import Command, Failure

# The longest a copy of the cache or a sync may take, and the most of a
# sync's output kept.
UV_SECONDS = 600
_CAPTURE = 65_536


def cache_lock(cache: str) -> str:
    """Give the file whose lock is held while the cache is filled or copied."""
    return f"{cache}.lock"


async def clone(cache: str, into: str, source: str) -> Failure | None:
    """Copy the cache to `into`, as a clone of its blocks on a Mac's disk.

    The caller holds the cache's lock, so no fill changes it meanwhile.
    """
    # `-c` asks APFS for a clone, so a cache of gigabytes copies at once.
    flags = ("-c", "-R") if sys.platform == "darwin" else ("-R",)
    what = "The copy of the uv cache"
    argv = ("/bin/cp", *flags, cache, into)
    ran = await run_own(argv, {}, UV_SECONDS, what, source=source)
    if isinstance(ran, Failure) or ran.code == 0:
        return ran if isinstance(ran, Failure) else None
    return Failure(
        kind="unavailable",
        effect="none",
        message=f"{what} failed: {ran.error_line()}",
        source=source,
    )


def sync_command(uv: str, cwd: str, cache: str, env: Mapping[str, str]) -> Command:
    """Give the offline sync of a venv from the cache clone at `cache`.

    `env` is the environment of the commands behind the wall, which names
    the venv and keeps uv offline. The sync is the only one of them that
    has a cache.
    """
    synced = {k: v for k, v in env.items() if k != "UV_NO_CACHE"}
    return Command(
        argv=(uv, "sync", "--frozen", "--offline"),
        cwd=cwd,
        env={**synced, "UV_CACHE_DIR": cache},
        profile="workspace_write",
        wall_ms=UV_SECONDS * 1000,
        capture_bytes=_CAPTURE,
    )
