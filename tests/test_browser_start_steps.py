"""A start says when Docker or an image is missing, before it makes anything."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters.browser.leftovers import Leftovers
from lamplighter.adapters.browser.reader_start import (
    NO_DOCKER,
    NO_IMAGE,
    StartPlan,
    start,
)
from lamplighter.adapters.browser.run_lines import Fixture, Live, labels, names_for
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.ports import Failure
from tests.fake_docker import calls, fake_docker
from tests.test_browser_run_lines import SETTINGS


def plan() -> StartPlan:
    return StartPlan(
        settings=SETTINGS,
        mode=Fixture(Path("/made-up/pages")),
        names=names_for("0123456789ab"),
        tied_to=tuple(labels(4242, "cdef01234567")),
        guard_path=Path("/made-up/egress_guard.py"),
        seccomp_path=Path("/made-up/seccomp.json"),
        client_version="0",
    )


def test_a_docker_that_cannot_reach_docker_is_said_and_nothing_is_made(
    tmp_path: Path,
) -> None:
    docker = fake_docker(tmp_path, [(["version"], 1, "")])
    leftovers = Leftovers()
    leftovers.add("network", "lamp-r-old")
    failed = asyncio.run(start(plan(), docker, leftovers, SystemClock()))
    assert failed == Failure(
        kind="unavailable", effect="none", message=NO_DOCKER, source="browser"
    )
    # The leftovers are tried first, and nothing is made after the check.
    assert calls(tmp_path) == [
        ["network", "rm", "-f", "lamp-r-old"],
        ["version", "--format", "{{.Server.Version}}"],
    ]


def test_a_missing_image_is_said_before_anything_is_made(tmp_path: Path) -> None:
    docker = fake_docker(
        tmp_path, [(["version"], 0, "29.0.0\n"), (["image", "inspect"], 1, "")]
    )
    failed = asyncio.run(start(plan(), docker, Leftovers(), SystemClock()))
    assert isinstance(failed, Failure) and failed.message == NO_IMAGE
    assert calls(tmp_path)[-1] == [
        "image",
        "inspect",
        "--format",
        "{{.Id}}",
        SETTINGS.guard_image,
        SETTINGS.image,
    ]


def test_a_docker_that_answers_with_no_server_version_is_not_running(
    tmp_path: Path,
) -> None:
    docker = fake_docker(tmp_path, [(["version"], 0, "\n")])
    failed = asyncio.run(start(plan(), docker, Leftovers(), SystemClock()))
    assert isinstance(failed, Failure) and failed.message == NO_DOCKER


def test_a_live_start_makes_the_outside_network_once_and_closes_what_it_made(
    tmp_path: Path,
) -> None:
    # The made-up Docker never finds the outside network, so the start
    # fails there, with the reader's network made.
    docker = fake_docker(
        tmp_path,
        [
            (["version"], 0, "29.0.0\n"),
            (["network", "inspect", "lamp-egress"], 1, ""),
            (["network", "create", "--label"], 0, "made\n"),
        ],
    )
    live = dataclasses.replace(plan(), mode=Live(hosts=None, refused_networks=()))
    failed = asyncio.run(start(live, docker, Leftovers(), SystemClock()))
    assert isinstance(failed, Failure)
    assert failed.message == "The browser's outside network could not be made."
    made = [words for words in calls(tmp_path) if words[0] in ("network", "rm")]
    assert made == [
        [
            "network",
            "create",
            "--internal",
            "--ipv6=false",
            "-o",
            "com.docker.network.bridge.inhibit_ipv4=true",
            "--label",
            "lamplighter.browser.owner=4242",
            "--label",
            "lamplighter.browser.run=cdef01234567",
            "lamp-r-0123456789ab",
        ],
        ["network", "inspect", "lamp-egress"],
        ["network", "create", "--label", "lamplighter.browser=shared", "lamp-egress"],
        ["network", "inspect", "lamp-egress"],
        ["network", "rm", "-f", "lamp-r-0123456789ab"],
    ]


def test_a_guard_that_says_nothing_fails_the_start_and_is_removed(
    tmp_path: Path,
) -> None:
    docker = fake_docker(tmp_path, [(["version"], 0, "29.0.0\n")])
    failed = asyncio.run(start(plan(), docker, Leftovers(), SystemClock()))
    assert isinstance(failed, Failure)
    assert failed.message == "The browser's guard did not start."
    assert calls(tmp_path)[-2:] == [
        ["rm", "-f", "lamp-g-0123456789ab"],
        ["network", "rm", "-f", "lamp-r-0123456789ab"],
    ]


def test_a_network_whose_create_failed_is_removed_all_the_same(
    tmp_path: Path,
) -> None:
    # A create killed by its time limit may still be carried out by the
    # daemon, so the close removes the network whatever the create said.
    docker = fake_docker(
        tmp_path, [(["version"], 0, "29.0.0\n"), (["network", "create"], 1, "")]
    )
    failed = asyncio.run(start(plan(), docker, Leftovers(), SystemClock()))
    assert isinstance(failed, Failure)
    assert failed.message == "The reader's network could not be made."
    assert calls(tmp_path)[-1] == ["network", "rm", "-f", "lamp-r-0123456789ab"]
