"""The sweep removes what an ended process left, and nothing a live one holds."""

import asyncio
import os
import shutil
from pathlib import Path

import pytest

from lamplighter.adapters.browser.docker_runner import DockerRunner
from lamplighter.adapters.browser.run_lines import labels
from lamplighter.adapters.browser.sweep import (
    Row,
    Swept,
    is_alive,
    sweep_browsers,
    to_remove,
)
from lamplighter.adapters.system_clock import SystemClock
from tests.fake_docker import calls, fake_docker

OWN_PID = 4242
OWN_TOKEN = "cdef01234567"
LIVE = {OWN_PID, 77}
# No process has this id: it is far above any system's largest.
DEAD_PID = 2**31 - 2


def alive(pid: int) -> bool:
    return pid in LIVE


def row(owner: str, token: str = "0123456789ab", name: str = "lamp-b-x") -> Row:
    return Row("container", name, owner, token)


def test_a_dead_owners_things_are_removed_and_a_live_ones_kept() -> None:
    dead = row("99")
    live = row("77")
    assert to_remove([dead, live], OWN_PID, OWN_TOKEN, alive) == [dead]


def test_this_process_keeps_its_own_and_removes_an_earlier_one_of_its_id() -> None:
    # An earlier process with the same id, as after a restart of the Mac,
    # left the second.
    own = row(str(OWN_PID), OWN_TOKEN)
    earlier = row(str(OWN_PID), "0000aaaa1111")
    assert to_remove([own, earlier], OWN_PID, OWN_TOKEN, alive) == [earlier]


@pytest.mark.parametrize(
    "owner",
    ["", "x", "-1", "0", "07", "4242 ", "+4242", "١٢", "2147483648", "99999999999"],
)
def test_an_owner_that_is_not_a_process_id_is_skipped(owner: str) -> None:
    assert to_remove([row(owner)], OWN_PID, OWN_TOKEN, alive) == []


def test_the_largest_process_id_is_one() -> None:
    assert to_remove([row("2147483647")], OWN_PID, OWN_TOKEN, alive) != []


def test_the_shared_outside_network_is_never_removed() -> None:
    shared = Row("network", "lamp-egress", "99", "")
    assert to_remove([shared], OWN_PID, OWN_TOKEN, alive) == []


def test_alive_is_true_for_a_live_process_and_false_for_none() -> None:
    assert is_alive(os.getpid())
    assert not is_alive(DEAD_PID)


def test_a_process_of_another_user_is_alive(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(pid: int, sent: int) -> None:
        raise PermissionError(pid, sent)

    monkeypatch.setattr(os, "kill", refused)
    assert is_alive(1)


def test_the_sweep_removes_containers_then_networks(tmp_path: Path) -> None:
    own = os.getpid()
    containers = (
        f"lamp-b-old\t{DEAD_PID}\taaaa\n"
        f"lamp-g-mine\t{own}\tmine\n"
        f"lamp-g-again\t{own}\tearlier\n"
        "made-up\tnot-a-pid\tx\n"
        f"lamp-b-tabbed\t{DEAD_PID}\taaaa\tone too many\n"
        f"lamp-b-short\t{DEAD_PID}\n"
    )
    networks = f"lamp-r-old\t{DEAD_PID}\taaaa\nlamp-r-mine\t{own}\tmine\n"
    docker = fake_docker(
        tmp_path,
        [
            (["ps"], 0, containers),
            (["network", "ls"], 0, networks),
            (["rm", "-f", "lamp-g-again"], 1, ""),
        ],
    )
    swept = asyncio.run(sweep_browsers(docker, own, "mine"))
    assert swept == Swept(
        removed=("lamp-b-old", "lamp-r-old"), failed=("lamp-g-again",)
    )
    shown = (
        '\t{{.Label "lamplighter.browser.owner"}}\t{{.Label "lamplighter.browser.run"}}'
    )
    assert calls(tmp_path) == [
        [
            "ps",
            "-a",
            "--format",
            "{{.Names}}" + shown,
            "--filter",
            "label=lamplighter.browser.owner",
        ],
        ["rm", "-f", "lamp-b-old"],
        ["rm", "-f", "lamp-g-again"],
        [
            "network",
            "ls",
            "--format",
            "{{.Name}}" + shown,
            "--filter",
            "label=lamplighter.browser.owner",
        ],
        ["network", "rm", "-f", "lamp-r-old"],
    ]


def test_a_sweep_that_cannot_reach_docker_removes_nothing_and_says_nothing(
    tmp_path: Path,
) -> None:
    # Whatever a failed listing printed is not read as rows.
    dead = f"lamp-b-old\t{DEAD_PID}\taaaa\n"
    docker = fake_docker(tmp_path, [(["ps"], 1, dead), (["network"], 1, dead)])
    assert asyncio.run(sweep_browsers(docker, os.getpid(), "mine")) == Swept((), ())
    assert [words[0:2] for words in calls(tmp_path)] == [
        ["ps", "-a"],
        ["network", "ls"],
    ]


@pytest.mark.container
def test_the_sweep_reads_and_removes_what_docker_really_lists(tmp_path: Path) -> None:
    # With the real `docker`: one network of a dead owner, one of this
    # process. The listing's format is Docker's own, so this checks it.
    docker = DockerRunner(
        shutil.which("docker") or "docker", str(tmp_path), SystemClock(), 20
    )
    own = os.getpid()
    made = {"lamp-r-sweep-dead": DEAD_PID, "lamp-r-sweep-mine": own}

    async def run() -> tuple[Swept, str]:
        for name, owner in made.items():
            created = await docker.run(
                ["network", "create", "--internal", *labels(owner, "mine"), name]
            )
            assert created.ok, created.error
        try:
            swept = await sweep_browsers(docker, own, "mine")
            listed = await docker.run(["network", "ls", "--format", "{{.Name}}"])
        finally:
            for name in made:
                await docker.run(["network", "rm", "-f", name])
        return swept, listed.output

    swept, listed = asyncio.run(run())
    assert "lamp-r-sweep-dead" in swept.removed
    assert "lamp-r-sweep-mine" not in swept.removed
    assert "lamp-r-sweep-dead" not in listed.split("\n")
    assert "lamp-r-sweep-mine" in listed.split("\n")
