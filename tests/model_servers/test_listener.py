"""Tests of how the program on a port is read from what the Mac's tools print."""

import subprocess
from collections.abc import Mapping

import pytest

from lamplighter.adapters.model_servers import Listener, listener_on

PROGRAM = "/Applications/LM Studio.app/Contents/MacOS/LM Studio"


def tools(
    monkeypatch: pytest.MonkeyPatch,
    listening: str,
    talking: str,
    names: Mapping[str, str],
) -> None:
    """Make `lsof` print the two texts, and `ps` name each process."""

    def run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        if command[0] == "/bin/ps":
            printed = names.get(command[-1], "")
        else:
            printed = listening if "-sTCP:LISTEN" in command else talking
        return subprocess.CompletedProcess(command, 0, printed, "")

    monkeypatch.setattr(subprocess, "run", run)


def test_the_whole_path_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    tools(monkeypatch, "p7\nn127.0.0.1:1234\n", "", {"7": f"{PROGRAM}\n"})
    assert listener_on(1234, 1.0) == Listener(PROGRAM, calls_out=False)


def test_the_one_on_this_address_is_reached_before_the_one_on_every_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    both = "p7\nn*:1234\np8\nn127.0.0.1:1234\n"
    tools(monkeypatch, both, "", {"7": "/made/up/proxy", "8": PROGRAM})
    found = listener_on(1234, 1.0)
    assert found is not None and found.program == PROGRAM


def test_one_on_every_address_is_found(monkeypatch: pytest.MonkeyPatch) -> None:
    tools(monkeypatch, "p7\nf3\nn*:1234\n", "", {"7": PROGRAM})
    assert listener_on(1234, 1.0) is not None


@pytest.mark.parametrize("listening", ["", "p7\nn[::1]:1234\n"])
def test_nothing_on_this_address_is_none(
    monkeypatch: pytest.MonkeyPatch, listening: str
) -> None:
    tools(monkeypatch, listening, "", {"7": PROGRAM})
    assert listener_on(1234, 1.0) is None


def test_a_program_that_cannot_be_named_is_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tools(monkeypatch, "p7\nn127.0.0.1:1234\n", "", {})
    assert listener_on(1234, 1.0) is None


@pytest.mark.parametrize(
    ("line", "out"),
    [
        ("n192.168.1.5:50100->192.168.1.9:50052", True),
        ("n127.0.0.1:50100->127.0.0.1:50052", False),
        ("n[::1]:50100->[::1]:50052", False),
        # Another computer that asks this server, and not one it asks.
        ("n192.168.1.5:1234->192.168.1.9:60000", False),
    ],
)
def test_only_a_call_to_another_computer_is_calling_out(
    monkeypatch: pytest.MonkeyPatch, line: str, out: bool
) -> None:
    tools(monkeypatch, "p7\nn*:1234\n", f"p7\nf4\n{line}\n", {"7": PROGRAM})
    assert listener_on(1234, 1.0) == Listener(PROGRAM, calls_out=out)


def test_a_tool_that_hangs_finds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(command: list[str], **_: object) -> None:
        raise subprocess.TimeoutExpired(command, 1.0)

    monkeypatch.setattr(subprocess, "run", run)
    assert listener_on(1234, 1.0) is None


def test_connections_that_cannot_be_read_in_time_are_not_known(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        if "-sTCP:ESTABLISHED" in command:
            raise subprocess.TimeoutExpired(command, 1.0)
        printed = PROGRAM if command[0] == "/bin/ps" else "p7\nn127.0.0.1:1234\n"
        return subprocess.CompletedProcess(command, 0, printed, "")

    monkeypatch.setattr(subprocess, "run", run)
    assert listener_on(1234, 1.0) == Listener(PROGRAM, calls_out=None)
