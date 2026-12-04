"""What a close could not remove is tried again, containers first, until it goes."""

import asyncio
from pathlib import Path

from lamplighter.adapters.browser.leftovers import Leftovers, removal
from tests.fake_docker import calls, fake_docker


def test_each_kind_is_removed_so_that_one_already_gone_counts_as_removed() -> None:
    assert removal("container", "lamp-b-made-up") == ["rm", "-f", "lamp-b-made-up"]
    assert removal("network", "lamp-r-made-up") == [
        "network",
        "rm",
        "-f",
        "lamp-r-made-up",
    ]


def test_a_retry_keeps_only_what_still_fails(tmp_path: Path) -> None:
    docker = fake_docker(tmp_path, [(["rm", "-f", "lamp-g-stuck"], 1, "")])
    leftovers = Leftovers()
    leftovers.add("network", "lamp-r-a")
    leftovers.add("container", "lamp-g-stuck")
    leftovers.add("container", "lamp-b-a")
    leftovers.add("container", "lamp-b-a")
    asyncio.run(leftovers.retry(docker))
    assert leftovers.held() == frozenset({("container", "lamp-g-stuck")})
    # The containers go first, because a network still holding one cannot
    # be removed.
    assert calls(tmp_path) == [
        ["rm", "-f", "lamp-b-a"],
        ["rm", "-f", "lamp-g-stuck"],
        ["network", "rm", "-f", "lamp-r-a"],
    ]


def test_a_retry_with_nothing_left_over_runs_nothing(tmp_path: Path) -> None:
    docker = fake_docker(tmp_path, [])
    leftovers = Leftovers()
    asyncio.run(leftovers.retry(docker))
    assert leftovers.held() == frozenset()
    assert calls(tmp_path) == []
